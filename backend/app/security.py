import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken

from app.config import SECRET_KEY, TOKEN_ENCRYPTION_KEY

_ENC_PREFIX = "enc:v1:"


def _get_fernet() -> Fernet:
    if TOKEN_ENCRYPTION_KEY:
        key_bytes = TOKEN_ENCRYPTION_KEY.encode("utf-8")
        try:
            return Fernet(key_bytes)
        except Exception as error:
            raise RuntimeError(
                "TOKEN_ENCRYPTION_KEY must be a valid 32-byte URL-safe base64 Fernet key."
            ) from error

    if not SECRET_KEY:
        raise RuntimeError(
            "SECRET_KEY (or TOKEN_ENCRYPTION_KEY) must be configured to encrypt OAuth tokens."
        )

    derived = hashlib.sha256(f"devlens:oauth-token-encryption:v1:{SECRET_KEY}".encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(derived))


def is_encrypted_token(value: str) -> bool:
    return value.startswith(_ENC_PREFIX)


def encrypt_token(plaintext: str) -> str:
    if is_encrypted_token(plaintext):
        return plaintext
    token = _get_fernet().encrypt(plaintext.encode("utf-8")).decode("ascii")
    return f"{_ENC_PREFIX}{token}"


def decrypt_token(stored_value: str) -> str:
    if not is_encrypted_token(stored_value):
        return stored_value
    ciphertext = stored_value[len(_ENC_PREFIX) :].encode("ascii")
    try:
        return _get_fernet().decrypt(ciphertext).decode("utf-8")
    except InvalidToken as error:
        raise RuntimeError(
            "Stored GitHub OAuth token could not be decrypted. "
            "Verify SECRET_KEY / TOKEN_ENCRYPTION_KEY matches the key used to encrypt it."
        ) from error
