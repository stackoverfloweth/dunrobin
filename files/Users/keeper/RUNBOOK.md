# Dunrobin — Architecture & Runbook

Living reference for Dunrobin, Evan's home AI server. It is written for two readers: Evan, and **Keeper**, the maintenance bot that takes over upkeep once the build is finished.

**This file contains no secrets.** Secrets are referenced by their file location only. Never paste a key or token into this document.

**Last updated: 2026-11-30** (repo branches, Lookout deploy process, sudo secure_path note added to §16) — **Network section updated**: Wi-Fi off, Ethernet fixed IP 192.168.1.140, `dunrobin.home` (UniFi DNS) replaces `dunrobin.local` for SSH/Desktop/SMB; remote access test pending.

---

## 1. Design principles (read these first)

1. **Enforce with infrastructure, not instructions.** Anything that must always hold — "never leaves the network," "never spends past $X," "can't reach the internet" — gets enforced by users, gateways, firewall rules or provider permissions. Bot instructions (SOUL.md) are a second layer only.
2. **One macOS user per trust tier.** Hermes profiles are *not* security boundaries: any bot can read files its OS user can read. Bots that must not see each other's data or keys run as different users.
3. **Real API keys live only in the `gateway` user.** Bots hold gateway keys, never provider keys.
4. **Local by default, frontier by permission.** Every bot starts on the local model. Escalation to OpenRouter models happens only when Evan approves, and the OpenRouter key has a hard monthly cap.
5. **Anything outbound on Evan's behalf needs Evan.** Sending email or changing calendars requires verification (planned: an authenticator code).
6. **Everything runs as a system service** (LaunchDaemon), so it starts at boot with no login and restarts if it crashes.

---

## 2. Hardware & network

| Item | Value |
|---|---|
| Machine | Mac Studio, M5 Ultra, 96 GB unified memory, ~926 GB SSD |
| macOS | 27.2.1 |
| Hostname | `dunrobin` |
| Wired (primary) | `en0`, fixed IP **192.168.1.140** (UniFi reservation; MAC `7c:d6:2c:0a:4d:aa`) |
| Wi-Fi | `en1`, **turned off** (`networksetup -setairportpower en1 off`) |
| Router | UniFi Cloud Gateway Max; Studio wired to a UniFi switch |
| Remote access | Discord needs no VPN. Hermes Desktop, SSH and SMB file share from outside need the UniFi VPN. **Remote test pending:** from a hotspot+VPN, verify `nslookup dunrobin.home`, SSH, Desktop and `smb://dunrobin.home/work`. If the name fails over VPN, set the VPN server's DNS to 192.168.1.1. |
| Location | Headless, in a server rack, no UPS |

### Power & boot behavior
- `pmset`: `sleep 0`, `disksleep 0`, `displaysleep 10`, `autorestart 1` (boots after power loss), `womp 1`.
- **FileVault: OFF** (deliberate, so the machine boots unattended). Revisit now that email access is planned.
- **Auto-login:** `evansutherland`, followed by an immediate screen lock:
  - LaunchAgent `~/Library/LaunchAgents/local.dunrobin.lock-at-login.plist` (sleeps the display 5 s after login).
  - Screen lock set to **Immediately** (System Settings → Lock Screen).
  - The auto-login password is stored on disk (obfuscated). The admin password must be unique to this machine.

### SSH
- `/etc/ssh/sshd_config.d/100-keys-only.conf`: `PasswordAuthentication no`, `KbdInteractiveAuthentication no`.
- Allowed SSH users (`com.apple.access_ssh` group): `evansutherland`, `bots`, `assistant`.
- Each allowed bot user has Evan's MacBook public key in `~/.ssh/authorized_keys` (needed for Hermes Desktop).
- macOS reads the config fresh on each connection, so **no sshd restart is needed**. Validate changes with `sudo /usr/sbin/sshd -t`.

---

## 3. Users

| User | Admin? | Purpose | Holds |
|---|---|---|---|
| `evansutherland` | yes | Evan's admin account; auto-login session | Apple Account |
| `bots` | no | Escalation-capable bots (Researcher; 3D modeler) + Ollama + Open WebUI | Full-gateway key (inside profile configs), Tavily key (researcher) |
| `gateway` | no | LiteLLM gateways, egress proxy | **All real provider keys** (OpenRouter), gateway master keys |
| `assistant` | no | Robin (personal assistant), firewalled | Safe-gateway key, Tavily key, Discord token; future email/calendar tokens |
| `connector` | no | Google/MCP connector for Robin | Google OAuth tokens (personal, spam), TOTP secret |
| `coders` | no | **Coding team:** four Hermes profiles (planner, coder, qa, reviewer) under `local.dunrobin.hermes-coders` gateway. GitHub CLI logged in as `stackoverfloweth`. | Safe-gateway key, GitHub CLI token (secret), Discord tokens |

**Planned users:** `chess` (work tier via Cursor key — pending employer approval), plus a separate assistant user if Evan's wife joins.

---

## 4. Services (all in `/Library/LaunchDaemons/`)

| Label | Runs as | What | Listens on |
|---|---|---|---|
| `local.dunrobin.ollama` | bots | Ollama (official build) | 127.0.0.1:11434 |
| `local.dunrobin.open-webui` | bots | Open WebUI (model playground) | **0.0.0.0:8080** (LAN) |
| `local.dunrobin.gpu-memory` | root | Sets `iogpu.wired_limit_mb=86016` at boot | — |
| `local.dunrobin.gateway-full` | gateway | LiteLLM "full" gateway (local + OpenRouter) | 127.0.0.1:4000 |
| `local.dunrobin.gateway-safe` | gateway | LiteLLM "safe" gateway (local only) | 127.0.0.1:4001 |
| `local.dunrobin.hermes-bots` | bots | Hermes gateway (hosts all `bots` profiles) | — |
| `local.dunrobin.hermes-assistant` | assistant | Hermes gateway for Robin (proxy env set) | — |
| `local.dunrobin.hermes-coders` | coders | Hermes gateway (hosts four coding team profiles) | — |
| `local.dunrobin.egress-proxy` | gateway | Squid allowlist proxy for `assistant` | 127.0.0.1:3128 |
| `local.dunrobin.connector` | connector | Google/MCP connector for Robin's email & calendar | 127.0.0.1:8765 |
| `local.dunrobin.firewall` | root | Reloads pf + Dunrobin anchor at boot and every 5 min | — |

### Common commands
```
sudo launchctl print system/<label> | grep -E "state|last exit"   # status
sudo launchctl kickstart -k system/<label>                         # restart
sudo launchctl bootout system /Library/LaunchDaemons/<label>.plist # stop/unload
sudo launchctl bootstrap system /Library/LaunchDaemons/<label>.plist # load/start
```
Environment-variable changes in a plist need **bootout + bootstrap** (kickstart alone doesn't reload the plist).

### Logs
| Service | Log |
|---|---|
| Ollama | `/Users/bots/Library/Logs/ollama.log` |
| Open WebUI | `/Users/bots/Library/Logs/open-webui.log` |
| LiteLLM | `/Users/gateway/Library/Logs/gateway-{full,safe}.log` |
| Hermes (bots) | `/Users/bots/Library/Logs/hermes-gateway.log`; per-profile `/Users/bots/.hermes/profiles/<p>/logs/{agent,errors}.log` |
| Hermes (Robin) | `/Users/assistant/Library/Logs/hermes-gateway.log`; `/Users/assistant/.hermes/logs/{agent,errors}.log` |
| Hermes (coders) | `/Users/coders/Library/Logs/hermes-gateway.log`; per-profile `/Users/coders/.hermes/profiles/<role>/logs/{agent,errors}.log` |
| Squid | `/Users/gateway/Library/Logs/squid-access.log`, `squid-cache.log` |
| Connector | `/Users/connector/Library/Logs/connector.log`, `audit.log` |
| pf drops | live: `sudo tcpdump -n -l -i pflog0` |

Your own admin account cannot read other users' folders without `sudo`. Shell globs (`*`) into those folders fail; wrap in `sudo sh -c '…'`.

---

## 5. Connector (Google/MCP for Robin)

Connector user runs `local.dunrobin.connector` (Python MCP server) from `/Users/connector/dunrobin-connector` at **127.0.0.1:8765**, bearer-token protected.

### Accounts
- **personal** (Google, main), **spam** (Google), **icloud** (iCloud via IMAP/SMTP + CalDAV, app-specific password) — all read/write
- Credentials live only in connector's `tokens/` folder; TOTP secret in Apple Passwords ("Dunrobin Connector")
- Google Cloud project lives in the **spam account**

### Architecture
- **User**: `connector` (separate from `assistant`/Robin)
- **Robin's access**: MCP server `connector` (toolset `mcp-connector`)
- **Protection**: Bearer token; Robin must present valid token to reach it

### Operations
- **Reads**: Work freely (email read, calendar read)
- **Writes**: Create pending actions, announced via webhook to `#approvals`
  - Execute only via `approve_action` with a valid single-use code
  - Security-related mail is hidden from Robin
  - iCloud events can't have attendees

### Adding a Google account
1. SSH with `-L 8085:localhost:8085` (forward connector's auth port)
2. As `connector`, run: `auth.py <name> <readonly|readwrite>`
3. **Read-only Google accounts**: Need `calendar.events.readonly` scope added to Google consent screen first

### Adding an iCloud account
- Run: `add_icloud.py <name> <access> <email>` as `connector`

### Restart behavior
- After restarting the connector, always restart `hermes-assistant` too (stale MCP sessions show as GET /mcp 404)

### Notes
- The `mcp` Python package must stay pinned **below 2.0**
- Robin's `config.yaml` and `SOUL.md` are root-owned; changes go through staged changes
- Your helper (`dunrobin-keeper`) now covers the connector service and log

---

## 6. Models

### Local (Ollama)
| Model | Engine | Footprint | Speed | Use |
|---|---|---|---|---|
| `qwen3.8:27b-q8_0` | llama.cpp | ~29 GB on disk, ~31 GB loaded at 64K | unmeasured | `local-main`: default for all bots (pulled 2026-12-02) |
| `gemma4:12b-mlx` | MLX | ~7.7 GB | ~100 tok/s | `local-small`: tests, quick tasks |
| `qwen3.5:122b-a10b` | llama.cpp (no MLX build in Ollama) | ~80 GB at 64K context | ~85 tok/s, ~16 s cold load | previous default; retained on disk, not loaded by default |

- Ollama settings (plist env): `OLLAMA_HOST=127.0.0.1:11434`, `OLLAMA_KEEP_ALIVE=30m`, `OLLAMA_MAX_LOADED_MODELS=2`, `OLLAMA_CONTEXT_LENGTH=65536`.
- GPU memory limit raised to **84 GB** (`iogpu.wired_limit_mb=86016`); leaves ~12 GB for macOS and services.
- The 27B leaves ~53 GB of GPU headroom, so other models can run alongside it (within `OLLAMA_MAX_LOADED_MODELS=2`). If the 122B is loaded instead, it uses nearly all of it: **nothing else fits** and loading another large model evicts it (expect ~16 s reload).
- **Official Ollama build:** `/Applications/Ollama.app` unzipped but **never opened** (opening it would start a second Ollama as Evan). CLI symlink: `/usr/local/bin/ollama`. **No auto-update**; update by re-downloading `https://ollama.com/download/Ollama-darwin.zip`, stopping the service, replacing the app, restarting.
- Watch list: Qwen 3.8 Flash Next (newer 125B MoE on MLX) — currently too large for 96 GB.

### Frontier (via OpenRouter, through the full gateway)
- Aliases in the researcher profile: `claude` → `openrouter/anthropic/claude-sonnet-5.5`, `opus` → `openrouter/anthropic/claude-opus-5.5`.
- The `openrouter/*` wildcard technically reaches the whole catalog; the **$20/month credit limit on the OpenRouter key** is the real boundary.
- Some OpenRouter entries are "decision" models that reject chat requests.

---

## 7. Model gateway (LiteLLM)

Two separate gateway instances instead of one with virtual keys (see §12, Known issues — LiteLLM/Prisma).

| | Full | Safe |
|---|---|---|
| Port | 4000 | 4001 |
| Config | `/Users/gateway/litellm/config-full.yaml` | `/Users/gateway/litellm/config-safe.yaml` |
| Secrets | `/Users/gateway/litellm/secrets.env` (master key, OpenRouter key, empty `ANTHROPIC_API_KEY`) | `/Users/gateway/litellm/safe.env` (own master key, **no provider keys**) |
| Launcher | `run-full.sh` | `run-safe.sh` |
| Models | `local-main`, `local-small`, `openrouter/*` | `local-main`, `local-small` |

- Folder `/Users/gateway/litellm` is mode 700; `.env` files 600.
- Installed with `uv tool install --python 3.12 'litellm[proxy,extra_proxy]'` as `gateway`.
- A safe key presented to the full gateway is rejected.
- Test (reads the key without printing it):
  ```
  FULL=$(sudo grep ^LITELLM_MASTER_KEY /Users/gateway/litellm/secrets.env | cut -d= -f2)
  curl -s -H "Authorization: Bearer $FULL" http://127.0.0.1:4000/v1/models
  ```

---

## 8. Robin's network jail (egress proxy + firewall)

Only the `assistant` user is firewalled. Other users are unaffected.

### Squid allowlist proxy
- Config: `/Users/gateway/squid/squid.conf` (listens 127.0.0.1:3128, HTTPS CONNECT only, no caching).
- Allowlist: `/Users/gateway/squid/allowlist.txt`. Current entries:
  ```
  .discord.com
  .discord.gg
  .discordapp.com
  .discordapp.net
  .tavily.com
  ```
- After editing: `sudo launchctl kickstart -k system/local.dunrobin.egress-proxy`. **Robin briefly disconnects from Discord whenever the proxy restarts.**
- Find what was blocked: `sudo grep DENIED /Users/gateway/Library/Logs/squid-access.log | tail`.
- Expected background denials (harmless): `hermes-agent.nousresearch.com`, `raw.githubusercontent.com`, `openrouter.ai`, `models.dev`, `mcp.exa.ai`, `api.keenable.ai`.

### pf firewall
- Anchor file `/etc/pf.anchors/dunrobin`, loaded into Apple's `com.apple/dunrobin` anchor slot (Apple's `/etc/pf.conf` is **not** edited, so macOS updates don't wipe it):
  ```
  pass out quick on lo0 all no state
  block drop out log quick proto { tcp, udp } all user assistant
  ```
- `no state` on the loopback rule is essential (see §10).
- Re-applied by `local.dunrobin.firewall` at boot and every 300 s.
- View: `sudo pfctl -a com.apple/dunrobin -s rules`. Temporarily disable for a test: `sudo pfctl -a com.apple/dunrobin -F rules` (auto-restores within 5 min).
- DNS is resolved by macOS's mDNSResponder (root), so it can't be blocked per-user; residual risk is low because Robin has no tool that resolves arbitrary hostnames.

### Proxy settings for Robin
- Service plist env: `HTTP_PROXY`, `HTTPS_PROXY`, lowercase variants, `DISCORD_PROXY`, `DDGS_PROXY` = `http://127.0.0.1:3128`; `NO_PROXY`/`no_proxy` = `127.0.0.1,localhost`.
- The same variables are exported in `/Users/assistant/.zshenv` so Hermes Desktop's SSH-started backend uses them too.

### Installing a Python package for Robin
Robin can't reach PyPI or GitHub. Temporarily add `.pypi.org`, `.pythonhosted.org`, `.github.com`, `.githubusercontent.com` to the allowlist, restart Squid, then:
```
sudo -u assistant -H sh -c 'cd /Users/assistant/.hermes/hermes-agent && HTTPS_PROXY=http://127.0.0.1:3128 HTTP_PROXY=http://127.0.0.1:3128 <hermes venv python> -c "import pm; pm.sync_venv([\"<pkg>\"], explicit=True)"'
```
Then **remove the four domains** and restart Squid. (`hermes pm install` only knows Hermes' own named tool packages.)

---

## 9. Hermes

- Version 0.23.4. Each OS user has its **own Hermes install** at `~/.hermes` (real launcher: `~/.hermes/hermes-agent/.hermes/bin/hermes`; wrapper: `~/.local/bin/hermes`).
- **One gateway per install** serves every profile under it (`gateway.multiplex_profiles: true`).
- Gateways run as our own LaunchDaemons with `hermes gateway run` (Hermes' own `gateway install` creates user-session services that never start for these users).
- `~/.zshenv` for each bot user puts `~/.local/bin` and `/opt/homebrew/bin` on PATH (needed by Desktop's SSH connection).

### `bots` install
- **Default profile** (`/Users/bots/.hermes/config.yaml`): defanged. Model `local-main` via the **safe** gateway, `context_length: 65536`, all platform toolsets = `[clarify]`, `adopt_external_logins: false`. Backup of the original: `config.yaml.orig`. It exists only to host the gateway; hidden in Desktop.
- **Researcher** (`/Users/bots/.hermes/profiles/researcher/`):
  - `config.yaml`: provider `dunrobin` → full gateway (key inline), `discover_models: false`, `session_affinity_header: x-litellm-session-id`, context lengths (local 65536, Claude 200000), aliases `claude`/`opus`, `agent.max_turns: 200`, toolsets `[web, file, memory, todo, clarify, delegation, vision]` (no terminal or code execution), `web.search_backend: ddgs`, `web.extract_backend: tavily`, `terminal.cwd: /Users/bots/work/researcher`, `discord.free_response_auto_thread: true`.
  - `.env`: `DISCORD_BOT_TOKEN`, `DISCORD_ALLOWED_USERS`, `DISCORD_HOME_CHANNEL`, `DISCORD_FREE_RESPONSE_CHANNELS`, `TAVILY_API_KEY` (key name `dunrobin-researcher`).
  - `SOUL.md`: plans first, cites sources, attaches full reports, pings Evan when done, must ask before using frontier models.
- Model switching: `/model claude --once` works in Discord (`--once` may not be honored; switch back with `/model local-main`). Desktop's model picker is easier.

### `assistant` install — Robin
- Default profile (`/Users/assistant/.hermes/`). Display name set in `profile.yaml` (`display_name: Robin`).
- `config.yaml` (targeted edits; original saved as `config.yaml.orig`): model `local-main` via **safe** gateway, `context_length: 65536`, toolsets `[search, memory, todo, clarify, cronjob, vision, file, session_search]` (search only, **no page fetching**, no terminal), `adopt_external_logins: false`, `cwd: /Users/assistant/work`, update `check: false`, `web.search_backend: tavily`.
- `.env`: `DISCORD_BOT_TOKEN`, `DISCORD_ALLOWED_USERS`, `DISCORD_HOME_CHANNEL`, `DISCORD_FREE_RESPONSE_CHANNELS`, `TAVILY_API_KEY` (key name `dunrobin-robin`).
- `SOUL.md`: warm and concise; external content is untrusted data; nothing outbound without explicit approval; local model only; ping Evan only when it matters.

---

## 10. Interfaces

### Discord
- Private server **Dunrobin**. Evan's Discord user ID: `411725416085323776` (every bot's allowlist).
- Each bot is its own Discord application: **Public Bot off**, **Message Content Intent on**, install link **None**.
- Invite URL pattern (permissions `309237763072` = View Channels, Send Messages, Embed Links, Attach Files, Read Message History, Create Public Threads, Send Messages in Threads):
  `https://discord.com/oauth2/authorize?client_id=<APP_ID>&scope=bot%20applications.commands&permissions=309237763072`

| Bot | App ID | Channel | Channel ID | Mode |
|---|---|---|---|---|
| Researcher | (see dev portal) | #researcher | `1575184979011309749` | mention-free, thread per message |
| Robin | `1575542248630649013` | #robin | `1575542898554839192` | mention-free, inline replies |

### Hermes Desktop (on Evan's MacBook)
- Saved connections (SSH): `dunrobin.home` → `bots@dunrobin.home` (primary); `Robin` → `assistant@dunrobin.home`. **Use `dunrobin.home` (UniFi DNS) instead of `dunrobin.local` (mDNS)** — `.local` doesn't work over the VPN, but `dunrobin.home` should once the VPN hands out the gateway as DNS. Hermes path `/Users/<user>/.local/bin/hermes`.
- Usage-stat sharing: declined.

### Open WebUI
- `http://dunrobin.home:8080` (or `http://192.168.1.140:8080` over VPN). New sign-ups disabled; Evan is admin.
- Its built-in tools make small models over-use tools; disable per model if annoying.

---

## 11. Known issues & hard-won fixes

| Symptom | Cause | Fix |
|---|---|---|
| `Gateway inaccessible: service_manager_unavailable` | Hermes bug: macOS service manager misread for users with no GUI session (`sudo -u`, LaunchDaemons) | Don't use `profile create`/`config set`/`gateway install` for bot users. Write config files by hand; run gateways via our LaunchDaemons with `gateway run`. |
| "Profile does not get a gateway of its own" | One gateway per install | Run the gateway from the default profile; it serves all profiles. |
| `/sethome` → "application did not respond" | Hermes Discord bug (`'NoneType' object has no attribute 'DMChannel'`) | Set `DISCORD_HOME_CHANNEL=<id>` in the profile's `.env`. |
| Bot ignores an @mention in a channel | Mentioned the bot's auto-created **role**, not the bot user | Pick the autocomplete entry with the avatar and APP tag. Mention-free channels avoid this. |
| LiteLLM won't start with a database (`No module named 'prisma.builder'`) | Prisma version mismatch outside LiteLLM's Docker image | Abandoned the database; two gateways (full/safe) instead. Postgres removed. |
| Homebrew Ollama: no structured output; llama.cpp models fail | Missing xgrammar / llama-server in the Homebrew build | Use the official build (§5). |
| Robin's Desktop connection spins | pf loopback rule with `flags S/SA keep state` dropped SYN-ACKs from listeners owned by `assistant` | Loopback rule must be `pass out quick on lo0 all no state`. |
| Robin's web search fails with proxy 403 | `ddgs` is a metasearch library that queries random engines; any blocked engine fails the whole search | Robin uses Tavily for search (single domain). |
| Hermes Desktop opens the wrong bot | Chat opened under the hidden default `bots` profile | Check the status bar workspace before trusting results. |
| Password prompt swallows the next pasted line | Multiple commands pasted together with a password prompt | Run any password-prompting command alone. |
| Postgres crash "postmaster became multithreaded" | launchd without a locale | `LC_ALL=en_US.UTF-8` in the plist (Postgres since removed). |
| Local model runaway (20K+ tokens) | `qwen3.5:122b-a10b` loops in single response, blocks all bots (Ollama serves one request) | `sudo launchctl kickstart -k system/local.dunrobin.ollama`, then restart affected gateway. Planned: LiteLLM output-token cap for local models. |
| Orphaned Ollama requests after gateway restart | Restarting gateway leaves LiteLLM→Ollama request running | If `n_gen` keeps climbing, restart Ollama too. |
| Vision timeouts on local model | 122B model times out on images; parallel requests queue on one slot; each vision call evicts main conversation | Use frontier models for vision when possible; increase `auxiliary.vision.timeout`. |
|| Squid logs `TCP_DENIED CONNECT openrouter.ai:443` from Robin's gateway at every restart and every ~20 min | **Expected** (jail working). Source: Hermes `models_reasoning_caps.py` fetching OpenRouter's public model list. Also expect "model catalog fetch failed" in Robin's logs (hermes_cli/model_catalog.py, nousresearch.com and raw.githubusercontent.com). Both fall back to bundled defaults and don't affect Robin (local models only). **No action.** | N/A |
|| Anything else denied in `/Users/gateway/Library/Logs/squid-access.log` | **Worth a look** — indicates unexpected egress attempts | N/A |

---

## 12. Coding team — operational

### Overview
Four Hermes profiles under user `coders` (uid 508): **planner**, **coder**, **qa**, **reviewer**. Gateway LaunchDaemon `local.dunrobin.hermes-coders` (`hermes gateway run`). Default profile is defanged (safe gateway, clarify only).

### User & service
| Item | Value |
|---|---|
| User | `coders` (uid 508, no admin) |
| Service | `local.dunrobin.hermes-coders` (LaunchDaemon) |
| Gateway | `hermes gateway run` from default profile |
| Home | `/Users/coders` |
| Logs | `/Users/coders/Library/Logs/hermes-gateway.log`; per-profile `/Users/coders/.hermes/profiles/<role>/logs/{agent,errors}.log` |

### Discord apps / channels (mention-free, free-response with auto-threads)
| Role | App ID | Channel | Channel ID |
|---|---|---|---|
| Planner | `1576779034300256276` | #coding-planner | `1576778731735883826` |
| Coder | `1576779306510717099` | #coding-coder | `1576778746738774117` |
| QA | `1576779544801574982` | #coding-qa | `1576778766750060725` |
| Reviewer | `1576779758753292372` | #coding-reviewer | `1576778786236661812` |

### GitHub
- **CLI logged in as:** `stackoverfloweth` (OAuth, scopes: `repo`, `read:org`, `gist`, `workflow`)
- **Token location:** `/Users/coders/.config/gh/hosts.yml` (secret, mode 600)
- **Git auth:** `gh auth setup-git` (automatic on each SSH session)
- **Git identity:** Copied from Forge (Evan's name and email)
- **Revoking "GitHub CLI" in GitHub settings also logs out Evan's laptop** (shared OAuth token)

### Workspace structure
- **Workspaces:** `/Users/coders/work/<owner>/<repo>`
- **Git worktrees:** `<repo>.worktrees/<branch>` (inside workspace)

### Models
- **Default:** `local-main` (qwen3.5:122b-a10b) for all profiles
- **Frontier:** `claude`/`opus` **only when Evan asks**, **never for work repos** (owners other than `stackoverfloweth` and `kitbag`)

### Guardrails (hard blocks in each profile `approvals.deny`)
The following are **blocked** for all coding team profiles:
- Posting reviews/comments on GitHub
- Editing/closing/merging PRs
- `gh api`, `gh auth`
- Accessing the token file `/Users/coders/.config/gh/hosts.yml`
- Force-push (`git push --force`)
- Pushing to `main`/`master`

**Permitted:**
- **Coder:** May push feature branches and open draft PRs
- **Reviewer:** Drafts reviews in Discord only (no GitHub actions)

### Tool restrictions
- `tools.tool_search.enabled: "off"` in each profile config (local-model tool-call reliability)

### Setup
- **Script:** `setup-coders.py` (re-runnable; keeps existing `.env` files)
- **Firewall:** Printer firewall rule includes `coders`
- **Backup:** Covered by the nightly backup (§18)

---

## 13. Roadmap / backlog

### In progress — Robin, Phase 1
1. ✅ Network allowlist (Squid + pf)
2. ⏳ **Verification step:** small TOTP verifier service running as `gateway` (secret unreadable by Robin) + a Hermes pre-tool-call hook that blocks sensitive tools (send email; create/edit/delete events) unless Evan has verified within the last few minutes. Authenticator: **Apple Passwords**.
3. Connect **Google Personal** (read/write) via the official Google MCP servers, run locally with Evan's own OAuth app.
4. Test: a send is blocked without a code and works with one.

### Robin's planned accounts
| Account | Access | Notes |
|---|---|---|
| Google: Personal | read/write | Phase 1 |
| Google: Personal (Spam) | read/write | Treat as high-value if it's a recovery address |
| iCloud: Personal | read/write | App-specific password can't be scoped; enforce via connector tool list |
| Google: Chess | read-only | Work account; **employer approval first** |
| Outlook: Work | read-only | Work account; **employer approval first** |

Rules for Robin and email: never reveal verification codes, reset links or security-alert contents in Discord. Recommended: move important accounts' 2FA off email.

### Other builds
- **Chess tier:** Cursor SDK plugin for Hermes (community; text-only), own `chess` user. Requires employer approval.
- **Second MacBook:** coding harness on the laptop using Dunrobin's gateway over LAN/VPN (needs a firewalled gateway endpoint and its own key).
- **Heartbeat:** external check (e.g., Healthchecks.io) for "box down" + boot-time alert for "rebooted."
- **Evan's wife:** her own assistant user if she wants one.

### Small follow-ups
- Test the VPN from the iPhone (cellular → `http://192.168.1.140:8080`).
- Researcher SOUL: use the current date in searches.
- Enable "Encrypt saved secrets with the OS keychain" in Hermes Desktop.
- Revisit FileVault and the auto-login decision once email access exists.
- Consider an HDMI dummy plug if headless Screen Sharing resolution is poor.

### Heartbeat — system health monitor
- **Script:** `/usr/local/sbin/dunrobin-heartbeat` (root-owned, no AI component).
- **Launcher:** `local.dunrobin.heartbeat` LaunchDaemon, runs every 5 minutes.
- **Log:** `/var/log/dunrobin-heartbeat.log`.
- **Checks:**
  - Ollama service running
  - LiteLLM full/safe gateways responding
  - Connector service healthy
  - Open WebUI accessible
  - Squid proxy running
  - Four Hermes gateways (bots, assistant, keeper, coders)
  - pf firewall enabled + Robin's jail anchor active
  - Runaway generation detection (`n_gen > 15000`)
  - Disk free space (`< 10%` triggers alert)
- **Alerts:** Posted to `<#1576663683080257618>` via webhook stored at `/usr/local/etc/dunrobin-heartbeat.webhook` (root-only, secret).
  - Fires on new failure, repeats every 2 hours while failing, posts on recovery, daily all-OK at 8 AM.
- **State:** `/var/db/dunrobin-heartbeat/` (one file per failing check).
- **Manual test:** `sudo /usr/local/sbin/dunrobin-heartbeat --test`.
- **Failure detection:** No daily message by ~8:05 AM means heartbeat is down. Check with `sudo launchctl print system/local.dunrobin.heartbeat`.
- **Keeper access:** Cannot read or modify heartbeat files. Changes go through Evan.

---

## 14. File sharing

### SMB shares
| Share | Path | Notes |
|---|---|---|
| `work` | `/Users/bots/work` | SMB only; guest off. Evan mounts at `/Volumes/work` (`smb://dunrobin.home/work` using UniFi DNS; `dunrobin.local` may fail over VPN). Read-only by permissions (folder owned by `bots`). |

### Default shares removed
- Per-user "Public Folder" shares removed (`sudo sharing -l` to check).
- Admin accounts see the whole disk and their home folder over SMB automatically (macOS behavior; normal file permissions apply).

---

## 15. Forge (3D modeler) — operational

### User, profile & gateway
| Item | Value |
|---|---|
| User | `bots` (not `keeper`, `gateway`, `assistant`) |
| Profile | `forge` under `/Users/bots/.hermes/profiles/forge/` |
| Gateway | `hermes-bots` gateway (same as Researcher) |
| Home mode | `profile` → terminal home is `/Users/bots/.hermes/profiles/forge/home` |

### Workspace & identity
| Item | Path |
|---|---|
| Repo | `/Users/bots/work/forge/models` (github.com/stackoverfloweth/models) |
| Renders | `/Users/bots/work/forge/renders` |
| Identity | Git identity, GitHub credentials (`.git-credentials`), Discord webhook (`.discord-webhook`) in `home/` |

**Never print the contents of credential files.**

### Discord
| Setting | Value |
|---|---|
| App ID | `1576326061338132652` |
| Home channel | #forge (`1576326527279440062`) |
| Mode | Free-response with auto-threads on |

### Models
| Use | Model |
|---|---|
| Default | `openrouter/anthropic/claude-sonnet-5.5` (switched from `local-main` 2026-11-28; poor local results) |
| Vision checks | Main model (`local-main`) |
| `auxiliary.vision.timeout` | 300s |

### Workflow
- OpenSCAD: `openscad@snapshot` at `/opt/homebrew/bin/openscad` (regular `openscad` cask disabled by Gatekeeper).
- Live renders: Forge posts each PNG and STL to #forge via `curl` using Discord webhook from `home/.discord-webhook` (Hermes has no mid-run send tool).
- Pushes to GitHub: straight to `main`, only when Evan approves, no AI attribution.
- Slicing and printing: Evan's responsibility (OrcaSlicer). Klipper at `klipper.local:7125` not connected (possible phase 2: upload/print with approval).

### Known limitation
- **PNG rendering fails in Hermes Desktop sessions:** `CGLChoosePixelFormat() failed: invalid CoreGraphics connection` — SSH logins have no graphics session. Design requests must go through Discord. STL export works anywhere.
- **Hermes terminal safety check:** prompts for inline scripts (heredocs). Forge is instructed to edit files with its file tools instead.

---

## 16. Keeper (maintenance bot) — operational

Keeper is now running as the `keeper` user, maintaining Dunrobin's health, managing models, and executing approved changes.

### User & service
| Item | Value |
|------|-------|
| User | `keeper` (separate from `bots`, `gateway`, `assistant`) |
| Service | `local.dunrobin.hermes-keeper` (LaunchDaemon) |
| Gateway | Runs via `/Library/LaunchDaemons/local.dunrobin.hermes-keeper.plist` |
| Home | `/Users/keeper` |
| Profile | Default profile in `/Users/keeper/.hermes/config.yaml` |
| SOUL.md | `/Users/keeper/.hermes/SOUL.md` |

### Discord integration
| Setting | Value |
|---------|-------|
| Home channel | `#keeper` (ID: `1576267356508790935`) |
| Allowed users | Evan only (`411725416085323776`) |
| Mode | Free-response (no mention required) |

### Privileged access (via `sudo dunrobin-keeper`)
**Note:** sudo's `secure_path` excludes `/usr/local/sbin`, so always use full paths for our helper scripts (e.g. `sudo -n /usr/local/sbin/dunrobin-keeper <command>`).
Helper script at `/usr/local/sbin/dunrobin-keeper` (root-owned, mode 755). Commands:
- `status` — state of every Dunrobin service (includes connector)
- `health` — uptime, disk, GPU memory, memory pressure
- `logs <name> [lines]` — tail logs (redacted; includes connector log)
- `denied [lines]` — recent proxy denials for Robin
- `config <name>` — show config (secrets redacted)
- `pf` — active firewall rules
- `restart <service>` — restart a service

### Staged changes workflow
Keeper proposes changes; Evan applies them:
1. Keeper creates `/Users/keeper/staging/<id>/` (e.g., `20261128-short-name`) containing:
   - `target` — absolute path of file to change
   - `new` — complete new contents (redacted-safe)
   - `note.md` — summary, rationale, rollback
   - `restart` — optional service name to restart
2. Evan reviews and runs `sudo dunrobin-apply <id>`

### Scheduled jobs
| Job ID | Name | Schedule | Purpose |
|--------|------|----------|---------|
| `8a8a3b22e2d1` | Weekly Model Scout | Mon 8:40 AM CST | Research new open-weight models fitting 84 GB GPU, compare against qwen3.5:122b-a10b, check Ollama/Hermes/LiteLLM releases. Posts to #keeper. Only pings Evan if recommendation ≠ "no change." |

### Capabilities
- **Model scouting** — Web research (no privileges), writes recommendations to #keeper
- **Model evaluation** — `ollama` commands (list, pull, rm, ps, run), gateway testing
- **System monitoring** — Service status, logs, health checks via helper script
- **Change proposal** — Stages exact diffs for Evan's approval

---

## 17. Lookout (printer bot) — planned

**Overview:** Plain Discord bot for 3D print monitoring. No AI chat model. Monitors Klipper/Moonraker prints via camera snapshots, detects failures with an ONNX model, posts status updates and alerts to Discord.

### User & service
| Item | Value |
|------|-------|
| User | `lookout` (uid 507, no login shell, hidden) |
| Code location | `/stackoverfloweth/dunrobin` repo → `services/lookout/` on `main` branch; installed root-owned to `/usr/local/dunrobin/lookout/` via `sudo /usr/local/sbin/dunrobin-deploy lookout` (shows commits/diff, asks to confirm, keeps previous version; `--rollback` restores it). Install locations are hard-coded in the deploy script; repo symlinks are dropped on install. Lookout's data stays in `/Users/lookout/lookout/` (.env, model.onnx, venv, state.json, scores.csv), passed in via `LOOKOUT_HOME` in the plist. |
| Code ownership | Ask the Coder for a PR against `stackoverfloweth/dunrobin` on `main`; Evan merges; Evan runs the deploy. Keeper doesn't edit Lookout directly. |
| Service | `local.dunrobin.lookout` (LaunchDaemon) |
| Home | `/Users/lookout` |
| Python | 3.13 venv from Homebrew `python@3.13` |
| Log | `/Users/lookout/Library/Logs/lookout.log` |

### Discord integration
| Setting | Value |
|---------|-------|
| App ID | `1576683123218059446` |
| Home channel | #lookout (`1576682042819878992`) |
| Mode | Commands + events, no mention required |
| Token | `/Users/lookout/lookout/.env` (secret) |

### Klipper / Moonraker integration
- **Moonraker API:** `http://klipper.home:7125` (trusts the Studio, no API key)
- **Camera snapshot:** `http://klipper.home/webcam/?action=snapshot`, rotated 180°
- **Print status:** Polls Moonraker for print state (start/pause/resume/finish/error)
- **Feed:** While printing, posts a snapshot every 5 minutes; auto-deleted after 24 hours
- **Images:** Never written to disk (streamed to Discord and discarded)

### Failure detection
- **Model:** Obico's open-source ONNX model (`model.onnx`, checksum in `model.sha256`)
- **Algorithm:** Obico's scoring algorithm, one frame every 10 seconds
- **Grace period:** First 30 frames of a print are ignored
- **Alert:** @mention + DM Evan with Pause / False alarm / Mute buttons
- **Scores logged:** `/Users/lookout/lookout/scores.csv` (threshold tuning)
- **Auto-pause:** OFF by default (Evan's choice). Enable with `/autopause on` in Discord
- **State persists:** `state.json`

### Slash commands (Evan only)
- `/status` — current print state, uptime, detection status
- `/snapshot` — force a camera snapshot
- `/pause` — pause the print (via Moonraker)
- `/resume` — resume the print
- `/cancel` — cancel the print (confirmation required)
- `/autopause` — toggle auto-pause (on/off)
- `/lookout` — bot health, last alert, scores count

**No raw G-code execution.**

### Failure modes
- **Camera down:** Says so once, pauses detection and feed. Print unaffected.
- **Moonraker unreachable:** Alerts, retries, posts incident when printing
- **Model load failure:** Falls back to no detection, logs error

### Maintenance
- **Heartbeat:** Covered by the heartbeat check (§13, Roadmap)
- **Backup:** Covered by nightly backup (this section)
- **Planned network hardening:** pf rule so only `lookout` and Evan can reach the printer
- **Planned cleanup:** Remove Obico (moonraker-obico service/plugin, port forwards, obico.com link) after pf rule is in place

---

## 18. Rebuild kit / backups

### Nightly backup job
- **Script:** `/usr/local/sbin/dunrobin-backup` (root-owned, no AI component).
- **Launcher:** `local.dunrobin.backup` LaunchDaemon, runs nightly at **3:17 AM**.
- **Log:** `/var/log/dunrobin-backup.log`.
- **Behavior:** Snapshots an allowlist of non-secret configs and scripts to the private repo `github.com/stackoverfloweth/dunrobin`. Commits only when something changed.
- **Repo branches:** `main` = source of truth for Dunrobin's custom service code (changes only via PR, the Coder bot can open them); `snapshot` = the nightly rebuild kit (written by dunrobin-backup, don't edit).

### Contents
**`files/`** mirrors absolute paths:
- LaunchDaemons (`local.dunrobin.*.plist`)
- pf anchor (`/etc/pf.anchors/dunrobin`)
- sshd config (`/etc/ssh/sshd_config.d/100-*.conf`)
- sudoers snippets (`/private/etc/sudoers.d/*`)
- Our sbin scripts (`/usr/local/sbin/dunrobin-*`)
- LiteLLM configs (`/Users/gateway/litellm/*.yaml`)
- Squid configs (`/Users/gateway/squid/*.conf`, `allowlist.txt`)
- Hermes configs (`/Users/bots/.hermes/profiles/*/config.yaml`, `SOUL.md`)
- SOULs and cron jobs
- Connector source (`/Users/connector/dunrobin-connector/`)
- RUNBOOK.md

**`inventory/`**:
- macOS settings (`pmset`, `spindump`, users)
- Homebrew packages (`brew list --versions`)
- Ollama models (`ollama list`)
- Hermes version

### What is NEVER included
- `.env` files
- `secrets.env`, `safe.env`
- Tokens, `accounts.json`, `client_secret.json`
- Webhook URLs
- Memories, sessions

Secret-looking values are replaced with `<REDACTED>` in the snapshot. A scan against the real secret values on the machine blocks any commit that would leak one, and alerts `<#1576663683080257618>`.

### Preview without pushing
`sudo dunrobin-backup --dry-run`

Output in `/var/db/dunrobin-backup/preview`. Shows what would be committed without pushing to GitHub.

### GitHub token
- **Location:** `/usr/local/etc/dunrobin-backup.token` (root-only, mode 600)
- **Permissions:** fine-grained, this repo only, Contents read/write
- **Expiration:** within a year
- **On failure:** push failure alerts `<#1576663683080257618>`; fix is to generate a new token and replace the file

### Full rebuild procedure
1. Clone the private repo: `git clone git@github.com:stackoverfloweth/dunrobin.git`
2. Restore configs from `files/` (absolute paths, preserve ownership/permissions)
3. Restore inventory data from `inventory/` (brew reinstall, Ollama model pulls)
4. Reinstall secrets from **Evan's Apple Passwords**
5. RUNBOOK.md is included in the repo and picked up automatically every night—keep it current

### Preview
`sudo dunrobin-backup --dry-run` (output in `/var/db/dunrobin-backup/preview`). The first output line must show files scanned "inside dot-folders" > 0.

### GitHub token
- **Location:** `/usr/local/etc/dunrobin-backup.token` (root-only, mode 600)
- **Permissions:** fine-grained, this repo only, Contents read/write
- **Expiration:** within a year
- **On failure:** push failure alerts `<#1576663683080257618>`; fix is to generate a new token and replace the file
- **On repo recreation:** the token's repository access must be re-selected

### Incident log, 2026-11-29: backup leaked local keys
- **What happened:** The first push included the LiteLLM safe and full gateway master keys and Robin's connector bearer token.
- **Cause:** Python `glob("**")` skips dot-folders, so every `.hermes` config skipped redaction and scanning. The repo was live for about a minute (private).
- **Response:** repo deleted, all three values rotated (`safe.env`, `secrets.env`, `bearer.token`, plus every Hermes config and config backup that held them), services restarted, script fixed (os.walk plus a dot-folder count in the output), and the repo recreated after verification.
- **Lesson:** verify a secret scanner against real file paths (dot-folders included), not just the files it reports.