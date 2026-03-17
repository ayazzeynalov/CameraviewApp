from datetime import datetime, timedelta, timezone
from typing import Any

from jose import JWTError, jwt
from passlib.context import CryptContext

from app.core.config import get_settings

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def get_password_hash(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    return pwd_context.verify(plain_password, hashed_password)


def create_access_token(subject: str, expires_delta_minutes: int | None = None) -> str:
    if not subject:
        raise ValueError("JWT subject cannot be empty")

    settings = get_settings()
    expire_minutes = expires_delta_minutes or settings.access_token_expire_minutes
    issued_at = datetime.now(timezone.utc)
    expire_at = issued_at + timedelta(minutes=expire_minutes)
    payload: dict[str, Any] = {"sub": subject, "iat": issued_at, "exp": expire_at}
    return jwt.encode(payload, settings.secret_key, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> dict[str, Any] | None:
    settings = get_settings()
    try:
        return jwt.decode(
            token,
            settings.secret_key,
            algorithms=[settings.jwt_algorithm],
        )
    except JWTError:
        return None
