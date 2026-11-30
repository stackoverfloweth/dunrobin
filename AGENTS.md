# Working on this repo

- This is Dunrobin's own code. Changes go through a PR to `main`; never push to `main` or touch the `snapshot` branch.
- **No secrets in this repo, ever.** Tokens live in each service's data folder on Dunrobin (e.g. `/Users/lookout/lookout/.env`) and are never read by code from this repo's folder.
- Each service folder is installed as-is (root-owned, read-only). Code must write runtime files (state, logs, caches) only to its data folder, which is passed in by environment variable (Lookout: `LOOKOUT_HOME`).
- Keep dependencies minimal and listed in the service's `requirements.txt`.

## Lookout (`services/lookout/`)
- Python 3.13, discord.py, onnxruntime, Pillow, numpy, aiohttp. Entry point `lookout.py`; failure detection in `detector.py` (Obico's model + scoring; don't change `PARAMS` without Evan's OK).
- Talks to Moonraker at `settings.json` → `moonraker`; snapshots from `snapshot_url`. Fixed command menu only; never add raw G-code.
- Before opening a PR: `python3 -m py_compile services/lookout/*.py` must pass. Describe how you tested.
- The model file (`model.onnx`, ~200 MB) is not in git; `model.url` + `model.sha256` describe it.
