import os
import pytest
from cryptography.fernet import Fernet
import secrets_store


def test_secret_is_encrypted_and_round_trips(monkeypatch):
    monkeypatch.setenv("SOLANA_KEY_ENCRYPTION_KEY", Fernet.generate_key().decode())
    encrypted = secrets_store.encrypt_secret("not-a-real-wallet-key")
    assert encrypted.startswith("fernet:")
    assert "not-a-real-wallet-key" not in encrypted
    assert secrets_store.decrypt_secret(encrypted) == "not-a-real-wallet-key"


def test_plaintext_is_rejected(monkeypatch):
    monkeypatch.setenv("SOLANA_KEY_ENCRYPTION_KEY", Fernet.generate_key().decode())
    with pytest.raises(RuntimeError, match="незашифрованный"):
        secrets_store.decrypt_secret("legacy-plaintext")


def test_missing_encryption_key_fails_closed(monkeypatch):
    monkeypatch.delenv("SOLANA_KEY_ENCRYPTION_KEY", raising=False)
    with pytest.raises(RuntimeError, match="не задан"):
        secrets_store.encrypt_secret("secret")
