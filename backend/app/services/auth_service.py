from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.passwords import get_password_hash, needs_new_hash, verify_password
from app.models.user import User


def authenticate_user(db: Session, username: str, password: str) -> User | None:
    # An unknown username must not be answered faster than a wrong password. So this is
    # always one query and one hash comparison: the wanted user comes first, and if there
    # is none, the hash of somebody else is checked and the result is ignored. A fixed
    # dummy hash would give itself away as long as the real one still uses bcrypt.
    user = db.scalar(
        select(User).order_by((User.username == username).desc(), User.id).limit(1)
    )
    if not user:
        return None

    password_matches = verify_password(password, user.password_hash)
    if user.username != username or not password_matches:
        return None

    if needs_new_hash(password, user.password_hash):
        user.password_hash = get_password_hash(password)
    return user
