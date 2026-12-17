"""Encrypt local provider credentials separately from the SQLite database."""
import os
from pathlib import Path
from cryptography.fernet import Fernet, InvalidToken


def cipher(database):
    key = os.getenv("BOT_CONFIG_KEY")
    if key:
        return Fernet(key.encode())
    path = Path(str(database) + ".key")
    if not path.exists():
        try:
            with open(path, "xb", opener=lambda p, flags: os.open(p, flags, 0o600)) as f:
                f.write(Fernet.generate_key())
        except FileExistsError:
            pass
    return Fernet(path.read_bytes())


def seal(database, value):
    return "fernet:" + cipher(database).encrypt(value.encode()).decode() if value else ""


def reveal(database, value):
    if not value.startswith("fernet:"):
        return value
    try:
        return cipher(database).decrypt(value[7:].encode()).decode()
    except InvalidToken as exc:
        raise ValueError("Restore the matching provider credential key.") from exc
