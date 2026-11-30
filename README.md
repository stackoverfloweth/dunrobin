# Dunrobin

Source code for Dunrobin's custom services (the home AI server).

## Branches
- **`main`**: source of truth for custom code. Changes only via pull request; nobody pushes directly.
- **`snapshot`**: nightly rebuild kit written by `/usr/local/sbin/dunrobin-backup` (configs, SOULs, plists, inventory; secrets redacted). Don't edit it by hand.

## Services
| Path | Service | Runs as | Installed to |
|---|---|---|---|
| `services/lookout/` | Lookout, the printer Discord bot (`local.dunrobin.lookout`) | `lookout` | `/usr/local/dunrobin/lookout/` |

## Changing a service
1. Open a PR against `main` (the Coder bot can do this).
2. Review it (Reviewer / QA bots can help) and merge.
3. On Dunrobin, Evan runs `sudo dunrobin-deploy <service>`. It shows the commits and diff since the last deploy, asks for confirmation, installs the files root-owned, reinstalls dependencies if `requirements.txt` changed, and restarts the service.
4. If something breaks: `sudo dunrobin-deploy <service> --rollback`.

Install locations are hard-coded in the root-owned deploy script, not in this repo.
