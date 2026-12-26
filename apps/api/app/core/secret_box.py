"""AES-256-GCM encryption for tenant integration credentials.

The encryption key comes from ``INTEGRATION_ENCRYPTION_KEY`` (base64-encoded 32 bytes).
Ciphertext is bound to its tenant with additional authenticated data, so a copied ciphertext
cannot be decrypted inside another tenant.
"""

import base64
import binascii
import os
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
