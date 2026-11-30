#!/usr/bin/env python3
"""Connect an iCloud account using an app-specific password.

Usage:  add_icloud.py <account-name> <readonly|readwrite> <icloud-email-address>

Create the app-specific password at https://account.apple.com (Sign-In and Security ->
App-Specific Passwords). The password is prompted for (hidden), tested against iCloud Mail,
and stored only in the connector's own files.

Note: an app-specific password can't be limited by Apple. "readonly" is enforced by the
connector (it refuses send/create for that account), not by Apple.
"""
import getpass
import imaplib
import json
import os
import re
import sys
from pathlib import Path

BASE = Path("/Users/connector/dunrobin-connector")

if (len(sys.argv) != 4 or sys.argv[2] not in ("readonly", "readwrite")
        or not re.fullmatch(r"[a-z0-9_-]{1,32}", sys.argv[1]) or "@" not in sys.argv[3]):
    sys.exit(__doc__)
name, access, address = sys.argv[1], sys.argv[2], sys.argv[3]

password = getpass.getpass("App-specific password (hidden): ").strip()
try:
    conn = imaplib.IMAP4_SSL("imap.mail.me.com", 993)
    conn.login(address, password)
    conn.logout()
except Exception as e:
    sys.exit(f"Login to iCloud Mail failed: {e}\nCheck the address and the app-specific password.")

tokens = BASE / "tokens"
tokens.mkdir(mode=0o700, exist_ok=True)
secret = tokens / f"{name}.secret"
secret.write_text(password + "\n")
os.chmod(secret, 0o600)

accounts_file = BASE / "accounts.json"
data = json.loads(accounts_file.read_text()) if accounts_file.exists() else {}
data[name] = {"access": access, "provider": "icloud", "email": address}
accounts_file.write_text(json.dumps(data, indent=2) + "\n")
os.chmod(accounts_file, 0o600)
print(f"Connected iCloud account '{name}' ({access}). Restart the connector service to pick it up.")
