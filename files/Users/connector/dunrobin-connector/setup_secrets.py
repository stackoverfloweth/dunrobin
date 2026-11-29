#!/usr/bin/env python3
"""Create the connector's bearer token and authenticator secret (once). Safe to re-run: existing secrets are kept."""
import os
import secrets
from pathlib import Path

import pyotp

BASE = Path("/Users/connector/dunrobin-connector")


def ensure(name: str, value: str) -> tuple[str, bool]:
    path = BASE / name
    if path.exists():
        return path.read_text().strip(), False
    path.write_text(value + "\n")
    os.chmod(path, 0o600)
    return value, True


_, made_bearer = ensure("bearer.token", secrets.token_urlsafe(32))
totp_secret, made_totp = ensure("totp.secret", pyotp.random_base32())

print("bearer.token:", "created" if made_bearer else "already existed (kept)")
if made_totp:
    print("\nAuthenticator setup key (enter it in Apple Passwords, then clear this screen):\n")
    print("   ", " ".join(totp_secret[i:i + 4] for i in range(0, len(totp_secret), 4)))
    print("\nSettings: 6 digits, 30 seconds (the standard defaults).")
else:
    print("totp.secret: already existed (kept). Not displaying it again.")
