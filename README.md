# Dunrobin

Source code for Dunrobin's custom services (the home AI server).

## Branches
- **`main`**: source of truth for custom code. Changes only via pull request; nobody pushes directly.
- **`snapshot`**: nightly rebuild kit written by `/usr/local/sbin/dunrobin-backup` (configs, SOULs, plists, inventory; secrets redacted). Don't edit it by hand.

## What's here
| Path | What | Runs as | Installed to | Deploy |
|---|---|---|---|---|
| `services/lookout/` | Lookout, the printer Discord bot (`local.dunrobin.lookout`) | `lookout` | `/usr/local/dunrobin/lookout/` | `sudo /usr/local/sbin/dunrobin-deploy lookout` |
| `services/connector/` | Robin's mail/calendar connector with the authenticator-code approval gate (`local.dunrobin.connector`) | `connector` | `/usr/local/dunrobin/connector/` | `sudo /usr/local/sbin/dunrobin-deploy connector` (shows the full diff; also restarts Robin) |
| `root/sbin/` | Root-run scripts: keeper helper, apply, heartbeat, backup, deploy | **root** | `/usr/local/sbin/` | **Never auto-installed.** `sudo /usr/local/sbin/dunrobin-deploy root` shows diffs and the install command; Evan installs by hand after reading them. |

## Changing a service
1. Open a PR against `main` (the Coder bot can do this).
2. Review it (Reviewer / QA bots can help) and merge.
3. On Dunrobin, Evan runs the deploy command above. It shows the commits and diff since the last deploy, asks for confirmation, installs root-owned, reinstalls dependencies if `requirements.txt` changed, and restarts the service.
4. If something breaks: add `--rollback`.

Install locations are hard-coded in the root-owned deploy script, not in this repo, and symlinks are dropped on install.
