import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select
from sqlalchemy.orm import Session, joinedload

from app.core.security import create_access_token, read_session_id
from app.models.user import User
from app.models.user_session import UserSession


def start_session(db: Session, user: User, lifetime: timedelta) -> str:
    """Returns the access token of a new session."""
    now = datetime.now(timezone.utc)
    db.execute(delete(UserSession).where(UserSession.expires_at < now))

    session = UserSession(id=secrets.token_urlsafe(32), user_id=user.id, expires_at=now + lifetime)
    db.add(session)
    return create_access_token(
        username=user.username, session_id=session.id, expires_at=session.expires_at
    )


def find_session(db: Session, token: str) -> UserSession | None:
    session_id = read_session_id(token)
    if session_id is None:
        return None
    return db.scalar(
        select(UserSession)
        .options(joinedload(UserSession.user))
        .where(
            UserSession.id == session_id,
            UserSession.expires_at > datetime.now(timezone.utc),
        )
    )


def end_session(db: Session, session: UserSession) -> None:
    db.execute(delete(UserSession).where(UserSession.id == session.id))
