#!/usr/bin/env python3
"""Lookout: Discord bot for the Klipper printer. No AI chat model involved.

- Watches Moonraker; posts print start/pause/resume/finish/error to #printer.
- While printing: a feed snapshot every few minutes (auto-deleted after N hours),
  and a failure check every 10 s with Obico's model + algorithm (detector.py).
- Alerts @mention + DM Evan with Pause / False alarm / Mute buttons. Auto-pause exists but is OFF
  until /autopause on.
- Slash commands (Evan only): /printer status|snapshot|pause|resume|cancel|autopause|settings
- Images are kept in memory only. Scores (numbers only) go to scores.csv for threshold tuning.
"""
import asyncio
import csv
import io
import json
import os
import time
from pathlib import Path

import aiohttp
import discord
from discord import app_commands
from PIL import Image

from detector import Detector, Prediction, annotate, PARAMS

CODE = Path(__file__).resolve().parent                       # code + settings.json (deployed from git, root-owned)
DATA = Path(os.environ.get("LOOKOUT_HOME", str(CODE)))      # .env, model.onnx, state, scores (owned by lookout)
SETTINGS = json.loads((CODE / "settings.json").read_text())
STATE_FILE = DATA / "state.json"
SCORES = DATA / "scores.csv"
MR = SETTINGS["moonraker"].rstrip("/")
OWNER = int(SETTINGS["owner_id"])
GUILD = discord.Object(id=int(SETTINGS["guild_id"]))
CHANNEL_ID = int(SETTINGS["channel_id"])


def load_env():
    for ln in (DATA / ".env").read_text().splitlines():
        if "=" in ln and not ln.strip().startswith("#"):
            k, v = ln.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip())


def log(*a):
    print(time.strftime("%Y-%m-%d %H:%M:%S"), *a, flush=True)


def fmt_dur(s):
    s = int(max(0, s or 0))
    h, m = divmod(s // 60, 60)
    return f"{h}h{m:02d}m" if h else f"{m}m"


class State:
    def __init__(self):
        d = json.loads(STATE_FILE.read_text()) if STATE_FILE.exists() else {}
        self.pred = Prediction(**d.get("prediction", {}))
        self.feed = d.get("feed", [])                       # [[cid, mid, ts]] or old [[mid, ts]]
        self.thread_id = d.get("thread_id")                 # thread for current print, if any
        self.auto_pause = d.get("auto_pause", bool(SETTINGS.get("auto_pause", False)))
        self.sensitivity = float(d.get("sensitivity", SETTINGS.get("sensitivity", 1.0)))
        self.cooldown_heaters_on_since = d.get("cooldown_heaters_on_since")  # timestamp when heaters first > 0
        # Renamed from cooldown_after_min; read old key once for compatibility
        self.cooldown_after_s = d.get("cooldown_after_s") or d.get("cooldown_after_min")  # per-macro override, in seconds

    def save(self):
        tmp = STATE_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps({"prediction": self.pred.to_dict(), "feed": self.feed,
                                   "thread_id": self.thread_id, "auto_pause": self.auto_pause,
                                   "sensitivity": self.sensitivity,
                                   "cooldown_heaters_on_since": self.cooldown_heaters_on_since,
                                   "cooldown_after_s": self.cooldown_after_s}))
        os.replace(tmp, STATE_FILE)


class Lookout(discord.Client):
    def __init__(self):
        super().__init__(intents=discord.Intents.default())
        self.tree = app_commands.CommandTree(self)
        self.st = State()
        self.det = Detector(str(DATA / "model.onnx"))
        self.http_s = None
        self.ps = {}                 # last printer status dict
        self.last_state = None
        self.mr_fail = 0
        self.cam_fail = 0
        self.cam_warned = False
        self.last_feed = 0.0
        self.last_alert = 0.0
        self.muted_until = 0.0
        self.max_adj = 0.0           # highest adjusted score this print
        self.paused_by_lookout = False

    # ---------- plumbing ----------
    async def setup_hook(self):
        self.http_s = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=8))
        register_commands(self)
        self.tree.copy_global_to(guild=GUILD)
        await self.tree.sync(guild=GUILD)
        self._tasks = [asyncio.create_task(self.watch()), asyncio.create_task(self.cleanup()),
                       asyncio.create_task(self.auto_cooldown_loop())]

    async def chan(self):
        return self.get_channel(CHANNEL_ID) or await self.fetch_channel(CHANNEL_ID)

    async def post(self, text, image=None, view=None, mention=False, dm=False, dm_view=None, thread=False):
        files = (lambda: [discord.File(io.BytesIO(image), "printer.jpg")]) if image else (lambda: [])
        content = (f"<@{OWNER}> " if mention else "") + text
        channel = await self.chan()
        # Pick destination, falling back to main channel on any error
        dest = channel
        if thread and self.st.thread_id:
            try:
                _dest = self.get_channel(self.st.thread_id) or await self.fetch_channel(self.st.thread_id)
                if _dest and isinstance(_dest, discord.abc.Messageable):
                    dest = _dest
            except Exception:
                pass  # fall back to main channel
        msg = await dest.send(content, files=files(), view=view or discord.utils.MISSING,
                              allowed_mentions=discord.AllowedMentions(users=True))
        if dm:
            try:
                user = self.get_user(OWNER) or await self.fetch_user(OWNER)
                await user.send(text, files=files(), view=dm_view or discord.utils.MISSING)
            except discord.HTTPException as e:
                log("DM failed:", e)
        return msg

    async def query(self):
        url = (f"{MR}/printer/objects/query?print_stats=state,filename,print_duration,message"
               "&display_status=progress&extruder=temperature,target&heater_bed=temperature,target")
        async with self.http_s.get(url) as r:
            r.raise_for_status()
            return (await r.json())["result"]["status"]

    async def action(self, what):          # what in pause|resume|cancel  (fixed menu, no raw G-code)
        assert what in ("pause", "resume", "cancel")
        async with self.http_s.post(f"{MR}/printer/print/{what}") as r:
            r.raise_for_status()

    async def run_macro(self, macro_name, allowed_states, cooldown_after_s=None):
        """Run a Klipper macro via Moonraker. Called from MacroConfirm view.
        
        Posts a message to #printer with the result, since the confirmation is ephemeral.
        If cooldown_after_s is set, store it for the next idle period (set before macro runs).
        """
        channel = await self.chan()
        # Re-check state before running
        try:
            ps = await self.query()
            state = ps.get("print_stats", {}).get("state", "")
            if state not in allowed_states:
                await channel.send(
                    f"❌ `{macro_name}` aborted: printer is `{state}`, which isn't in the allowed states: {allowed_states}.")
                return
        except Exception as e:
            await channel.send(f"❌ `{macro_name}` aborted: can't reach the printer: {e}.")
            return
        
        # Set cooldown_after_s BEFORE running the macro (so timeout doesn't lose the grace period)
        if cooldown_after_s is not None:
            self.st.cooldown_after_s = cooldown_after_s
            self.st.save()
        
        # Post "Running" message
        result_msg = await channel.send(f"▶️ Running `{macro_name}`...")
        try:
            async with self.http_s.post(f"{MR}/printer/gcode/script?script={macro_name}",
                                        timeout=aiohttp.ClientTimeout(total=300)) as r:
                r.raise_for_status()
            await result_msg.edit(content=f"✅ `{macro_name}` done.")
        except asyncio.TimeoutError:
            # Macro still running - don't count as failure
            await result_msg.edit(content=f"⏳ `{macro_name}` is still running on the printer; check /printer status.")
        except Exception as e:
            # HTTP or other errors count as failure; reset grace period since macro never ran
            self.st.cooldown_after_s = None
            self.st.save()
            await result_msg.edit(content=f"❌ `{macro_name}` failed: {e}")

    async def cooldown_action(self):
        """Turn off heaters. Called from /printer cooldown or auto-cooldown."""
        try:
            async with self.http_s.post(f"{MR}/printer/gcode/script?script=TURN_OFF_HEATERS",
                                        timeout=aiohttp.ClientTimeout(total=60)) as r:
                r.raise_for_status()
            return True
        except Exception as e:
            log("cooldown_action failed:", e)
            return False

    async def snapshot(self):
        """Rotated PIL image, or None. Kept in memory only."""
        try:
            async with self.http_s.get(SETTINGS["snapshot_url"]) as r:
                r.raise_for_status()
                data = await r.read()
            img = Image.open(io.BytesIO(data))
            img.load()
            rot = int(SETTINGS.get("rotate", 0))
            return img.rotate(rot, expand=True) if rot else img
        except Exception as e:
            log("snapshot failed:", type(e).__name__, e)
            return None

    async def start_thread(self, fname):
        """Create a new thread for this print job from the print-start message."""
        channel = await self.chan()
        try:
            # Post to main channel first
            msg = await channel.send(f"▶️ Print started: `{fname}`")
            # Create thread from that message
            thread_name = (f"print-{fname}")[:100]
            thread = await msg.create_thread(name=thread_name, auto_archive_duration=10080)
            self.st.thread_id = thread.id
            self.st.save()
            return thread.id
        except Exception as e:
            log("failed to create thread:", e)
            return None

    @staticmethod
    def jpeg(img):
        buf = io.BytesIO()
        img.convert("RGB").save(buf, "JPEG", quality=80)
        return buf.getvalue()

    def summary(self):
        p = self.ps.get("print_stats", {})
        prog = self.ps.get("display_status", {}).get("progress", 0) or 0
        dur = p.get("print_duration", 0) or 0
        eta = (dur / prog - dur) if prog > 0.01 else None
        e, b = self.ps.get("extruder", {}), self.ps.get("heater_bed", {})
        line = f"**{p.get('state', '?')}**"
        if p.get("filename"):
            line += f" · `{p['filename']}` · {prog * 100:.0f}% · {fmt_dur(dur)} elapsed"
            if eta is not None and p.get("state") == "printing":
                line += f" · ~{fmt_dur(eta)} left"
        line += (f"\nNozzle {e.get('temperature', 0):.0f}/{e.get('target', 0):.0f}°C · "
                 f"Bed {b.get('temperature', 0):.0f}/{b.get('target', 0):.0f}°C")
        return line

    def log_score(self, label=""):
        new = not SCORES.exists()
        if not new and SCORES.stat().st_size > 20_000_000:      # cap ~20 MB
            SCORES.rename(SCORES.with_suffix(".old.csv"))
            new = True
        with SCORES.open("a", newline="") as f:
            w = csv.writer(f)
            if new:
                w.writerow(["ts", "file", "frame", "p", "ewm", "adjusted", "failing", "pause_level", "label"])
            pr = self.st.pred
            w.writerow([int(time.time()), self.ps.get("print_stats", {}).get("filename", ""), pr.current_frame_num,
                        f"{pr.current_p:.4f}", f"{pr.ewm_mean:.4f}", f"{pr.adjusted(self.st.sensitivity):.4f}",
                        int(pr.is_failing(self.st.sensitivity)),
                        int(pr.is_failing(self.st.sensitivity, PARAMS['ESCALATING_FACTOR'])), label])

    # ---------- main loop ----------
    async def watch(self):
        await self.wait_until_ready()
        log("Lookout ready as", self.user)
        interval = int(SETTINGS.get("detect_interval_s", 10))
        while not self.is_closed():
            started = time.time()
            try:
                await self.tick()
            except Exception as e:
                log("tick error:", type(e).__name__, e)
            await asyncio.sleep(max(1, interval - (time.time() - started)))

    async def tick(self):
        try:
            self.ps = await self.query()
            if self.mr_fail >= 3:
                await self.post("✅ Printer reachable again.")
            self.mr_fail = 0
        except Exception as e:
            self.mr_fail += 1
            if self.mr_fail == 3:
                await self.post(f"⚠️ Can't reach the printer (Moonraker at `{MR}`): {type(e).__name__}.")
            return

        p = self.ps.get("print_stats", {})
        state, fname = p.get("state"), p.get("filename", "")
        prev, self.last_state = self.last_state, state
        if prev is not None and state != prev:
            await self.on_transition(prev, state, fname, p)
        if state != "printing":
            return

        img = await self.snapshot()
        if img is None:
            self.cam_fail += 1
            if self.cam_fail == 6 and not self.cam_warned:
                self.cam_warned = True
                await self.post("📷 Camera isn't responding, so failure detection and the feed are paused "
                                "until it's back. (The print itself is unaffected.)")
            return
        if self.cam_warned:
            await self.post("📷 Camera is back; failure detection resumed.")
        self.cam_fail, self.cam_warned = 0, False

        dets = await asyncio.to_thread(self.det.detect, img)
        pr = self.st.pred
        pr.update(dets)
        self.max_adj = max(self.max_adj, pr.adjusted(self.st.sensitivity))
        self.log_score()
        self.st.save()

        now = time.time()
        if pr.is_failing(self.st.sensitivity) and now >= self.muted_until and \
                now - self.last_alert > 60 * int(SETTINGS.get("alert_cooldown_min", 15)):
            self.last_alert = now
            pause_level = pr.is_failing(self.st.sensitivity, PARAMS["ESCALATING_FACTOR"])
            text = (f"🚨 **Possible print failure** on `{fname}` (score {pr.adjusted(self.st.sensitivity):.2f}; "
                    f"warn ≥ {PARAMS['THRESHOLD_LOW']}, {'pause level reached' if pause_level else 'below pause level'}).")
            if self.st.auto_pause and pause_level:
                try:
                    await self.action("pause")
                    self.paused_by_lookout = True
                    text += "\n⏸️ **Auto-paused.** Use /printer resume if it's fine."
                except Exception as e:
                    text += f"\n⚠️ Auto-pause failed: {e}"
            await self.post(text, image=annotate(img, dets), view=AlertView(self), mention=True,
                            dm=bool(SETTINGS.get("dm_alerts", True)), dm_view=AlertView(self), thread=True)

        if now - self.last_feed >= int(SETTINGS.get("feed_interval_s", 300)):
            self.last_feed = now
            msg = await self.post(f"🖨️ {self.summary()} · score {pr.adjusted(self.st.sensitivity):.2f}",
                                  image=self.jpeg(img), thread=True)
            # Store [channel_id, message_id, ts]; channel_id is thread_id if in thread, else CHANNEL_ID
            self.st.feed.append([msg.channel.id, msg.id, now])
            self.st.save()

    async def on_transition(self, prev, state, fname, p):
        log("state", prev, "->", state)
        if state == "printing" and prev != "paused":
            self.st.pred.new_print()
            self.max_adj, self.muted_until, self.last_alert, self.last_feed = 0.0, 0.0, 0.0, 0.0
            self.st.cooldown_after_s = None  # Reset macro-specific cooldown when printing starts
            self.st.save()
            # start_thread posts "Print started" to main channel and creates the thread
            await self.start_thread(fname)
        elif state == "printing" and prev == "paused":
            self.paused_by_lookout = False
            await self.post(f"▶️ Resumed: `{fname}`", thread=True)
        elif state == "paused":
            img = await self.snapshot()
            who = " by Lookout" if self.paused_by_lookout else ""
            await self.post(f"⏸️ Paused{who}: `{fname}`\n{self.summary()}", image=self.jpeg(img) if img else None, thread=True)
        elif state == "complete":
            img = await self.snapshot()
            frames = self.st.pred.current_frame_num
            det = (f"highest failure score {self.max_adj:.2f} over {frames} checks" if frames
                   else "no failure detection: the camera was down")
            await self.post(f"✅ Finished `{fname}` in {fmt_dur(p.get('print_duration'))} ({det}).",
                            image=self.jpeg(img) if img else None, thread=True, mention=True)
            self.st.thread_id = None
            self.st.cooldown_after_s = None  # Reset macro-specific cooldown after print ends
            self.st.save()
        elif state == "cancelled":
            await self.post(f"⏹️ Cancelled: `{fname}`", thread=True, mention=True)
            self.st.thread_id = None
            self.st.cooldown_after_s = None  # Reset macro-specific cooldown after print cancels
            self.st.save()
        elif state == "error":
            await self.post(f"⚠️ Printer error: {p.get('message') or 'unknown'}", mention=True, dm=True)
            self.st.thread_id = None
            self.st.cooldown_after_s = None  # Reset macro-specific cooldown after print error
            self.st.save()

    async def cleanup(self):
        """Delete feed snapshots older than the retention window."""
        await self.wait_until_ready()
        keep = 3600 * float(SETTINGS.get("feed_retention_h", 24))
        while not self.is_closed():
            try:
                now, left = time.time(), []
                for entry in self.st.feed:
                    # Handle old format [mid, ts] and new format [cid, mid, ts]
                    if len(entry) == 3:
                        cid, mid, ts = entry
                    else:
                        cid, mid, ts = CHANNEL_ID, entry[0], entry[1]
                    if now - ts > keep:
                        try:
                            dest = self.get_channel(cid) or await self.fetch_channel(cid)
                            await dest.get_partial_message(mid).delete()
                        except discord.NotFound:
                            pass
                        except discord.HTTPException as e:
                            log("delete failed:", e); left.append(entry)
                    else:
                        left.append(entry)
                if len(left) != len(self.st.feed):
                    self.st.feed = left
                    self.st.save()
            except Exception as e:
                log("cleanup error:", e)
            await asyncio.sleep(600)

    async def auto_cooldown_loop(self):
        """Auto-cooldown: turn off heaters if idle and above 0 for too long.
        
        Uses cooldown_after_s if set (from a macro that ran), otherwise auto_cooldown_min.
        """
        await self.wait_until_ready()
        default_min_s = int(SETTINGS.get("auto_cooldown_min", 10)) * 60
        while not self.is_closed():
            try:
                now = time.time()
                p = self.ps.get("print_stats", {})
                state = p.get("state")
                # Only check when NOT printing or paused
                if state not in ("printing", "paused"):
                    e, b = self.ps.get("extruder", {}), self.ps.get("heater_bed", {})
                    e_target = e.get("target", 0) or 0
                    b_target = b.get("target", 0) or 0
                    any_hot = e_target > 0 or b_target > 0
                    old_since = self.st.cooldown_heaters_on_since
                    # Get the cooldown timeout to use
                    cooldown_min_s = self.st.cooldown_after_s if self.st.cooldown_after_s else default_min_s
                    if any_hot:
                        # First time heaters are on in this idle period
                        if old_since is None:
                            self.st.cooldown_heaters_on_since = now
                            self.st.save()
                        elif now - self.st.cooldown_heaters_on_since >= cooldown_min_s:
                            # Time to turn off heaters
                            if await self.cooldown_action():
                                await self.post(
                                    f"🔥 Heaters were left on for {int((now - self.st.cooldown_heaters_on_since) // 60)} min "
                                    "with nothing printing; turned them off.")
                            self.st.cooldown_heaters_on_since = None
                            # Reset cooldown_after_s after use
                            self.st.cooldown_after_s = None
                            self.st.save()
                    else:
                        # Heaters are off, reset tracking only if changed
                        if self.st.cooldown_heaters_on_since is not None:
                            self.st.cooldown_heaters_on_since = None
                            self.st.save()
                else:
                    # Printing or paused, reset tracking
                    if self.st.cooldown_heaters_on_since is not None:
                        self.st.cooldown_heaters_on_since = None
                        self.st.save()
            except Exception as e:
                log("auto_cooldown_loop error:", e)
            await asyncio.sleep(30)  # Check every 30 seconds


# ---------- buttons ----------
def owner_only(inter: discord.Interaction) -> bool:
    return inter.user.id == OWNER


class AlertView(discord.ui.View):
    def __init__(self, bot):
        super().__init__(timeout=6 * 3600)
        self.bot = bot

    async def interaction_check(self, inter):
        if not owner_only(inter):
            await inter.response.send_message("Not allowed.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="Pause print", style=discord.ButtonStyle.danger, emoji="⏸️")
    async def pause(self, inter, _):
        try:
            await self.bot.action("pause"); await inter.response.send_message("⏸️ Pausing.")
        except Exception as e:
            await inter.response.send_message(f"Pause failed: {e}")

    @discord.ui.button(label="False alarm", style=discord.ButtonStyle.secondary, emoji="👍")
    async def false_alarm(self, inter, _):
        self.bot.log_score(label="false_alarm")
        self.bot.muted_until = time.time() + 30 * 60
        await inter.response.send_message("Noted as a false alarm (logged for tuning). Quiet for 30 minutes.")

    @discord.ui.button(label="Mute this print", style=discord.ButtonStyle.secondary, emoji="🔕")
    async def mute(self, inter, _):
        self.bot.muted_until = float("inf")
        await inter.response.send_message("No more alerts until the next print. Feed continues.")


class ConfirmCancel(discord.ui.View):
    def __init__(self, bot):
        super().__init__(timeout=30)
        self.bot = bot

    @discord.ui.button(label="Yes, cancel the print", style=discord.ButtonStyle.danger)
    async def yes(self, inter, _):
        if not owner_only(inter):
            return await inter.response.send_message("Not allowed.", ephemeral=True)
        try:
            await self.bot.action("cancel"); await inter.response.edit_message(content="⏹️ Cancelling.", view=None)
        except Exception as e:
            await inter.response.edit_message(content=f"Cancel failed: {e}", view=None)

    @discord.ui.button(label="Keep printing", style=discord.ButtonStyle.secondary)
    async def no(self, inter, _):
        await inter.response.edit_message(content="OK, not cancelled.", view=None)


class MacroConfirm(discord.ui.View):
    """Confirmation for running a Klipper macro. Evan-only, 30s timeout."""
    def __init__(self, bot, macro_name, confirm_text, allowed_states, cooldown_after_s):
        super().__init__(timeout=30)
        self.bot = bot
        self.macro_name = macro_name
        self.confirm_text = confirm_text
        self.allowed_states = allowed_states
        self.cooldown_after_s = cooldown_after_s

    @discord.ui.button(label="Yes, run it", style=discord.ButtonStyle.primary)
    async def yes(self, inter, _):
        if not owner_only(inter):
            return await inter.response.send_message("Not allowed.", ephemeral=True)
        # Start background task to run the macro with state re-check
        asyncio.create_task(self.bot.run_macro(self.macro_name, self.allowed_states, self.cooldown_after_s))
        await inter.response.edit_message(content=f"▶️ Running `{self.macro_name}`...", view=None)

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.secondary)
    async def no(self, inter, _):
        await inter.response.edit_message(content="Cancelled.", view=None)


# ---------- slash commands ----------
def register_commands(bot: Lookout):
    tree = app_commands.Group(name="printer", description="Lookout: printer status and control")
    bot.tree.add_command(tree)

    async def guard(inter):
        if not owner_only(inter):
            await inter.response.send_message("Not allowed.", ephemeral=True)
            return False
        return True

    @tree.command(description="Printer status with a snapshot")
    async def status(inter: discord.Interaction):
        if not await guard(inter): return
        await inter.response.defer()
        try:
            bot.ps = await bot.query()
        except Exception as e:
            return await inter.followup.send(f"Can't reach the printer: {e}")
        img = await bot.snapshot()
        await inter.followup.send(bot.summary() + ("" if img else "\n📷 (camera not responding)"),
                                  file=discord.File(io.BytesIO(bot.jpeg(img)), "printer.jpg") if img else discord.utils.MISSING)

    @tree.command(description="Take a camera snapshot")
    async def snapshot(inter: discord.Interaction):
        if not await guard(inter): return
        await inter.response.defer()
        img = await bot.snapshot()
        if img is None:
            return await inter.followup.send("📷 Camera isn't responding.")
        await inter.followup.send(file=discord.File(io.BytesIO(bot.jpeg(img)), "printer.jpg"))

    @tree.command(description="Pause the current print")
    async def pause(inter: discord.Interaction):
        if not await guard(inter): return
        try:
            await bot.action("pause"); await inter.response.send_message("⏸️ Pausing.")
        except Exception as e:
            await inter.response.send_message(f"Pause failed: {e}")

    @tree.command(description="Resume a paused print")
    async def resume(inter: discord.Interaction):
        if not await guard(inter): return
        try:
            await bot.action("resume"); await inter.response.send_message("▶️ Resuming.")
        except Exception as e:
            await inter.response.send_message(f"Resume failed: {e}")

    @tree.command(description="Cancel the current print (asks to confirm)")
    async def cancel(inter: discord.Interaction):
        if not await guard(inter): return
        await inter.response.send_message("Cancel the current print? This can't be undone.",
                                          view=ConfirmCancel(bot), ephemeral=True)

    @tree.command(description="Turn automatic pausing on failure on or off")
    @app_commands.choices(mode=[app_commands.Choice(name="on", value="on"), app_commands.Choice(name="off", value="off")])
    async def autopause(inter: discord.Interaction, mode: app_commands.Choice[str]):
        if not await guard(inter): return
        bot.st.auto_pause = mode.value == "on"
        bot.st.save()
        await inter.response.send_message(
            f"Auto-pause is now **{mode.value}**. It pauses when the smoothed score passes the pause level "
            f"(warning level × {PARAMS['ESCALATING_FACTOR']}), after the first {PARAMS['INIT_SAFE_FRAME_NUM']} frames of a print.")

    @tree.command(name="settings", description="Lookout settings and detection stats")
    async def settings_cmd(inter: discord.Interaction):
        if not await guard(inter): return
        pr = bot.st.pred
        await inter.response.send_message(
            f"Auto-pause: **{'on' if bot.st.auto_pause else 'off'}** · sensitivity {bot.st.sensitivity}\n"
            f"Feed every {int(SETTINGS.get('feed_interval_s', 300)) // 60} min, kept {SETTINGS.get('feed_retention_h', 24)} h · "
            f"check every {SETTINGS.get('detect_interval_s', 10)} s\n"
            f"This print: frame {pr.current_frame_num}, score now {pr.adjusted(bot.st.sensitivity):.2f}, "
            f"highest {bot.max_adj:.2f} (warn ≥ {PARAMS['THRESHOLD_LOW']}–{PARAMS['THRESHOLD_HIGH']})", ephemeral=True)

    @tree.command(name="macro", description="Run an allowlisted Klipper macro (Evan-only)")
    @app_commands.describe(macro="Select a macro to run")
    @app_commands.choices(macro=[
        app_commands.Choice(name=cfg["label"], value=key)
        for key, cfg in SETTINGS.get("macros", {}).items()
    ])
    async def macro(inter: discord.Interaction, macro: str):
        # Check owner first, then validate the selected macro
        if not await guard(inter): return
        # Get macro config and check current state
        name = macro
        cfg = SETTINGS["macros"].get(name)
        if not cfg:
            return await inter.response.send_message(f"Unknown macro: `{name}`.", ephemeral=True)
        
        # Check current print state
        try:
            ps = await bot.query()
            state = ps.get("print_stats", {}).get("state", "")
        except Exception as e:
            return await inter.response.send_message(f"Can't reach the printer: {e}.", ephemeral=True)
        
        allowed_states = cfg.get("states", [])
        if state not in allowed_states:
            return await inter.response.send_message(
                f"Cannot run `{name}`: printer is `{state}`, which isn't in the allowed states: {allowed_states}.",
                ephemeral=True)
        
        # Show confirmation button
        await inter.response.send_message(
            f"Run `{name}`? {cfg.get('confirm', '')}", view=MacroConfirm(bot, name, cfg.get('confirm', ''), allowed_states, cfg.get('cooldown_after_s')),
            ephemeral=True)

    @tree.command(name="cooldown", description="Turn off all heaters immediately (always allowed)")
    async def cooldown(inter: discord.Interaction):
        if not await guard(inter): return
        await inter.response.defer()
        try:
            if await bot.cooldown_action():
                await inter.followup.send("🔥 Heaters turned off.")
                # Clear the grace period and cooldown tracking only on success
                bot.st.cooldown_after_s = None
                bot.st.cooldown_heaters_on_since = None
                bot.st.save()
            else:
                await inter.followup.send("⚠️ Failed to turn off heaters.")
        except Exception as e:
            await inter.followup.send(f"Cooldown failed: {e}")


if __name__ == "__main__":
    load_env()
    Lookout().run(os.environ["DISCORD_BOT_TOKEN"], log_handler=None)
