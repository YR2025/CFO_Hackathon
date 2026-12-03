from __future__ import annotations

import hashlib
import hmac
import json
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

import jwt
from cryptography.fernet import Fernet, InvalidToken

from app.core.config import get_settings

PBKDF2_ITERATIONS = 310_000


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), PBKDF2_ITERATIONS)
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt}${dk.hex()}"


def verify_password(plain_password: str, password_hash: str) -> bool:
    try:
        scheme, iter_str, salt, expected_hex = password_hash.split("$", 3)
        if scheme != "pbkdf2_sha256":
            return False
        iterations = int(iter_str)
        dk = hashlib.pbkdf2_hmac(
            "sha256",
            plain_password.encode("utf-8"),
            salt.encode("utf-8"),
            iterations,
        )
        return hmac.compare_digest(dk.hex(), expected_hex)
    except (ValueError, TypeError):
        return False


def create_access_token(subject: str, extra_claims: dict[str, Any] | None = None) -> str:
    settings = get_settings()
    now = datetime.now(timezone.utc)
    expire = now + timedelta(minutes=settings.access_token_expire_minutes)
    payload: dict[str, Any] = {
        "sub": subject,
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
    }
    if extra_claims:
        payload.update(extra_claims)
    return jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> dict[str, Any]:
    settings = get_settings()
    return jwt.decode(token, settings.jwt_secret_key, algorithms=[settings.jwt_algorithm])


def _get_fernet() -> Fernet:
    settings = get_settings()
    return Fernet(settings.get_fernet_key_bytes())


def encrypt_json_payload(data: dict[str, Any]) -> str:
    serialized = json.dumps(data, sort_keys=True).encode("utf-8")
    return _get_fernet().encrypt(serialized).decode("utf-8")


def decrypt_json_payload(token: str) -> dict[str, Any]:
    try:
        decrypted = _get_fernet().decrypt(token.encode("utf-8"))
        return json.loads(decrypted.decode("utf-8"))
    except (InvalidToken, json.JSONDecodeError) as exc:
        raise ValueError("Unable to decrypt stored credentials.") from exc


def redact_connection_config(config: dict[str, Any]) -> dict[str, Any]:
    """Return a safe copy of SQL connection config with secrets stripped/masked."""
    safe: dict[str, Any] = {}
    for key, value in config.items():
        lower = key.lower()
        if any(secret in lower for secret in ("password", "secret", "token", "key", "credential")):
            continue
        safe[key] = value
    safe["has_password"] = bool(config.get("password"))
    return safe
