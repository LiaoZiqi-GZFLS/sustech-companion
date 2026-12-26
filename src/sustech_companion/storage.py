"""Optional SQLCipher database. No secret in TOML, argv, output or the environment."""

import hashlib
import secrets
import sys


def credential_store():
    if sys.platform == "win32":
        from keyring.backends.Windows import WinVaultKeyring

        return WinVaultKeyring()
    if sys.platform == "darwin":
        from keyring.backends.macOS import Keyring

        return Keyring()
    from keyring.backends.SecretService import Keyring

    return Keyring()


def encrypted(path):
    try:
        from sqlcipher3 import dbapi2 as sql

        service = "sustech-companion-cache"
        label = hashlib.sha256(str(path.resolve()).encode()).hexdigest()
        vault = credential_store()
        key = vault.get_password(service, label)
        if not key:
            if path.exists():
                raise RuntimeError("Key not found")
            vault.set_password(service, label, secrets.token_hex(32))
            key = vault.get_password(service, label)
        if not key or len(key) != 64 or not all(ch in "0123456789abcdef" for ch in key):
            raise ValueError("Invalid key")
        conn = sql.connect(str(path), timeout=8)
        if not conn.execute("PRAGMA cipher_version").fetchone():
            raise RuntimeError("No cipher")
        conn.execute("PRAGMA key = \"x'" + key + "'\"")
        conn.execute("PRAGMA temp_store=MEMORY")
        conn.execute("SELECT count(*) FROM sqlite_master").fetchone()
        return conn
    except Exception as exc:
        raise RuntimeError("CIPHER_REQUIRED") from exc
