"""Signed tokens: one for a login session, one that recognises a browser."""

from datetime import datetime, timedelta, timezone
from typing import Any

from jose import JWTError, jwt

from app.core.config import get_settings

DEVICE_TOKEN_LIFETIME = timedelta(days=180)
DEVICE_TOKEN_PURPOSE = "login-device"


def _encode(claims: dict[str, Any]) -> str:
    settings = get_settings()
    return jwt.encode(claims, settings.secret_key, algorithm=settings.jwt_algorithm)


def _decode(token: str) -> dict[str, Any]:
    settings = get_settings()
    try:
        return jwt.decode(token, settings.secret_key, algorithms=[settings.jwt_algorithm])
    except JWTError:
        return {}


def create_access_token(*, username: str, session_id: str, expires_at: datetime) -> str:
    return _encode(
        {
            "sub": username,
            "sid": session_id,
            "iat": datetime.now(timezone.utc),
            "exp": expires_at,
        }
    )


def read_session_id(token: str) -> str | None:
    """The session of a valid access token. Whether it is still open is in the database."""
    # Both kinds of tokens are signed with the same key, but only this one has a "sid".
    session_id = _decode(token).get("sid")
    return session_id if isinstance(session_id, str) else None


def create_device_token(*, username: str, device_id: str) -> str:
    return _encode(
        {
            "sub": username,
            "device": device_id,
            "purpose": DEVICE_TOKEN_PURPOSE,
            "exp": datetime.now(timezone.utc) + DEVICE_TOKEN_LIFETIME,
        }
    )


def read_device_id(token: str | None, *, username: str) -> str | None:
    claims = _decode(token) if token else {}
    if claims.get("purpose") != DEVICE_TOKEN_PURPOSE or claims.get("sub") != username:
        return None
    return claims.get("device")
