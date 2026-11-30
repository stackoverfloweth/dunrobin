#!/usr/bin/env python3
"""One-time Google sign-in for an account.

Usage:  auth.py <account-name> <readonly|readwrite>

Run on Dunrobin as the connector user while an SSH tunnel forwards port 8085 from the MacBook:
    ssh -L 8085:localhost:8085 dunrobin.local
Open the printed URL in the MacBook's browser and sign in with the account to connect.
"""
import json
import os
import re
import sys
from pathlib import Path

from google_auth_oauthlib.flow import InstalledAppFlow

BASE = Path("/Users/connector/dunrobin-connector")
SCOPES = {
    "readonly": [
        "https://www.googleapis.com/auth/gmail.readonly",
        "https://www.googleapis.com/auth/calendar.events.readonly",
    ],
    "readwrite": [
        "https://www.googleapis.com/auth/gmail.readonly",
        "https://www.googleapis.com/auth/gmail.send",
        "https://www.googleapis.com/auth/calendar.events",
    ],
}

if len(sys.argv) != 3 or sys.argv[2] not in SCOPES or not re.fullmatch(r"[a-z0-9_-]{1,32}", sys.argv[1]):
    sys.exit(__doc__)
name, access = sys.argv[1], sys.argv[2]

flow = InstalledAppFlow.from_client_secrets_file(str(BASE / "client_secret.json"), SCOPES[access])
creds = flow.run_local_server(
    host="localhost", port=8085, open_browser=False,
    access_type="offline", prompt="consent",
    authorization_prompt_message="\nOpen this URL in your MacBook browser and sign in:\n\n{url}\n",
    success_message="Dunrobin Connector is authorized. You can close this tab.",
)
if not creds.refresh_token:
    sys.exit("No refresh token was returned. Remove the app at myaccount.google.com/permissions and try again.")

tokens = BASE / "tokens"
tokens.mkdir(mode=0o700, exist_ok=True)
path = tokens / f"{name}.json"
path.write_text(creds.to_json())
os.chmod(path, 0o600)

accounts_file = BASE / "accounts.json"
data = json.loads(accounts_file.read_text()) if accounts_file.exists() else {}
data[name] = {"access": access}
accounts_file.write_text(json.dumps(data, indent=2) + "\n")
os.chmod(accounts_file, 0o600)
print(f"\nConnected '{name}' ({access}). Restart the connector service to pick it up.")
