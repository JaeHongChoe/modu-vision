"""Prepare an installation for tests of maintenance commands, without starting a server."""
from pathlib import Path
import secrets

from backend.engine.shared_accounts import AccountStore


def prepare(data):
    path = Path(data) / "accounts/accounts.sqlite"
    accounts = AccountStore(path)
    if not accounts.users(limit=1):
        accounts.bootstrap("admin", secrets.token_urlsafe(24))
    return path
