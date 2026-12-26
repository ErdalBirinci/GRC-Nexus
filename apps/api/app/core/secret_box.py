"""AES-256-GCM encryption for tenant integration credentials.

The encryption key comes from ``INTEGRATION_ENCRYPTION_KEY`` (base64-encoded 32 bytes).
Ciphertext is bound to its tenant with additional authenticated data, so a copied ciphertext
cannot be decrypted inside another tenant.
"""

import base64
import binascii
import os
import re
from dataclasses import dataclass

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from pydantic import SecretStr

_NONCE_BYTES = 12
_KEY_BYTES = 32


class SecretBoxError(ValueError):
    """Raised when a secret cannot be encrypted or decrypted safely."""


@dataclass(frozen=True)
class EncryptedSecret:
    nonce: bytes
    ciphertext: bytes


def decode_encryption_key(key: SecretStr | str) -> bytes:
    raw = key.get_secret_value() if isinstance(key, SecretStr) else key
    try:
        decoded = base64.b64decode(raw.strip(), validate=True)
    except (ValueError, binascii.Error):
        raise SecretBoxError("The encryption key must be base64-encoded 32 bytes.") from None
    if len(decoded) != _KEY_BYTES:
        raise SecretBoxError("The encryption key must be base64-encoded 32 bytes.")
    return decoded


def tenant_aad(tenant_id: object) -> bytes:
    return f"grc-nexus:integration:{tenant_id}".encode()


_KEY_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,31}$")


def load_keyring(
    keyring: SecretStr | str | None,
    legacy_key: SecretStr | str | None,
    active_key_id: str = "v1",
) -> tuple[dict[str, str], str]:
    """Return validated ``key_id -> base64 key`` entries and the active key ID.

    ``INTEGRATION_ENCRYPTION_KEYS`` accepts comma-separated ``id:base64key`` entries.
    When it is absent, ``INTEGRATION_ENCRYPTION_KEY`` is used under ``active_key_id``.
    """

    normalized_active = active_key_id.strip()
    if not _KEY_ID_PATTERN.fullmatch(normalized_active):
        raise SecretBoxError("Encryption key IDs must be short ASCII tokens.")
    raw_keyring = keyring.get_secret_value() if isinstance(keyring, SecretStr) else keyring
    entries: dict[str, str] = {}
    if raw_keyring is not None and raw_keyring.strip():
        for raw_item in raw_keyring.split(","):
            item = raw_item.strip()
            if not item or ":" not in item:
                raise SecretBoxError("Encryption keyring entries must use id:base64key format.")
            key_id, encoded = item.split(":", 1)
            key_id = key_id.strip()
            encoded = encoded.strip()
            if not _KEY_ID_PATTERN.fullmatch(key_id):
                raise SecretBoxError("Encryption key IDs must be short ASCII tokens.")
            if key_id in entries:
                raise SecretBoxError("Encryption keyring contains duplicate key IDs.")
            decode_encryption_key(encoded)
            entries[key_id] = encoded
    else:
        raw_legacy = (
            legacy_key.get_secret_value() if isinstance(legacy_key, SecretStr) else legacy_key
        )
        if raw_legacy is not None and raw_legacy.strip():
            decode_encryption_key(raw_legacy)
            entries[normalized_active] = raw_legacy.strip()
    if normalized_active not in entries:
        raise SecretBoxError("The active encryption key ID must exist in the keyring.")
    return entries, normalized_active


def encrypt_secret(
    plaintext: str,
    key: SecretStr | str,
    *,
    aad: bytes | None = None,
) -> EncryptedSecret:
    cipher = AESGCM(decode_encryption_key(key))
    nonce = os.urandom(_NONCE_BYTES)
    ciphertext = cipher.encrypt(nonce, plaintext.encode("utf-8"), aad)
    return EncryptedSecret(nonce=nonce, ciphertext=ciphertext)


def decrypt_secret(
    encrypted: EncryptedSecret,
    key: SecretStr | str,
    *,
    aad: bytes | None = None,
) -> str:
    cipher = AESGCM(decode_encryption_key(key))
    try:
        plaintext = cipher.decrypt(encrypted.nonce, encrypted.ciphertext, aad)
    except InvalidTag:
        raise SecretBoxError("The stored secret could not be decrypted.") from None
    try:
        return plaintext.decode("utf-8")
    except UnicodeDecodeError:
        raise SecretBoxError("The stored secret could not be decrypted.") from None
