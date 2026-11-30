# Working on this repo

- This is Dunrobin's own code. Changes go through a PR to `main`; never push to `main` or touch the `snapshot` branch.
- **No secrets in this repo, ever.** Tokens and keys live in each service's data folder on Dunrobin and are never read from this repo's folder.
- Each service folder is installed as-is (root-owned, read-only). Code must write runtime files (state, logs, caches, tokens) only to its data folder.
- Keep dependencies minimal and listed in the service's `requirements.txt`.
- Before opening a PR: `python3 -m py_compile` must pass for every changed `.py` file, and `bash -n` for every changed shell script. Describe how you tested.

## Lookout (`services/lookout/`)
- Python 3.13, discord.py, onnxruntime, Pillow, numpy, aiohttp. Entry point `lookout.py`; failure detection in `detector.py` (Obico's model + scoring; don't change `PARAMS` without Evan's OK).
- Data folder comes from `LOOKOUT_HOME`. Talks to Moonraker at `settings.json` → `moonraker`. Fixed command menu only; never add raw G-code.
- The model file (`model.onnx`, ~200 MB) is not in git; `model.url` + `model.sha256` describe it.

## Connector (`services/connector/`): security-sensitive
- Gives Robin (the personal assistant) mail and calendar access. Every send/create goes through `approve_action` with a one-time authenticator code; that gate, the readonly-account checks, the security-email hiding and the audit log must never be weakened, bypassed or made optional.
- Data folder is `/Users/connector/dunrobin-connector` (`BASE` in each script): tokens, accounts.json, bearer.token, totp.secret, webhook.url, audit.log.
- Keep PRs to this folder small and explain the security impact in the PR description. Evan reviews every line.

## Root scripts (`root/sbin/`): runs as root
- These run with full control of the machine. Changes are reviewed and installed by hand, never deployed automatically. Keep them small, readable and free of network fetches of code.
