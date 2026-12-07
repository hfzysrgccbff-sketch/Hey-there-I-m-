"""Encryption helpers for secrets persisted in SQLite.

Set SOLANA_KEY_ENCRYPTION_KEY to a Fernet key generated with:
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
"""
import os
from cryptography.fernet import Fernet, InvalidToken


def _fernet() -> Fernet:
    key = os.getenv("SOLANA_KEY_ENCRYPTION_KEY", "").strip().encode()
    if not key:
        raise RuntimeError("SOLANA_KEY_ENCRYPTION_KEY не задан: сохранение ключа в панели отключено")
    try:
        return Fernet(key)
    except Exception as exc:
        raise RuntimeError("SOLANA_KEY_ENCRYPTION_KEY имеет неверный формат Fernet") from exc


def encrypt_secret(value: str) -> str:
    return "fernet:" + _fernet().encrypt(value.encode()).decode()


def decrypt_secret(value: str) -> str:
    if not value:
        return ""
    if not value.startswith("fernet:"):
        raise RuntimeError("В базе найден незашифрованный ключ. Удали его и добавь заново после настройки SOLANA_KEY_ENCRYPTION_KEY")
    try:
        return _fernet().decrypt(value[7:].encode()).decode()
    except InvalidToken as exc:
        raise RuntimeError("Не удалось расшифровать ключ: проверь SOLANA_KEY_ENCRYPTION_KEY") from exc
