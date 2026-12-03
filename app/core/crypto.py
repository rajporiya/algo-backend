import json

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import get_settings


class CredentialCryptoError(RuntimeError):
    """Raised when broker credentials cannot be encrypted or decrypted."""


def _fernet() -> Fernet:
    key = get_settings().credential_encryption_key
    if not key:
        raise CredentialCryptoError("CREDENTIAL_ENCRYPTION_KEY is not configured")
    try:
        return Fernet(key.encode())
    except (ValueError, TypeError) as exc:
        raise CredentialCryptoError("CREDENTIAL_ENCRYPTION_KEY must be a valid Fernet key") from exc


def encrypt_credentials(credentials: dict[str, str]) -> str:
    payload = json.dumps(credentials, separators=(",", ":")).encode()
    return _fernet().encrypt(payload).decode()


def decrypt_credentials(token: str) -> dict[str, str]:
    try:
        payload = _fernet().decrypt(token.encode())
    except InvalidToken as exc:
        raise CredentialCryptoError("Stored credentials could not be decrypted") from exc
    return json.loads(payload)
