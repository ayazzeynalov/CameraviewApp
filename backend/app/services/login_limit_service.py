"""Slows down password guessing.

The counters are in PostgreSQL because the API runs in several replicas. An attempt is
counted before its password is checked, and the count is removed after a success. Counting
only the failures afterwards would let many parallel requests through.

Nobody is locked out for good, otherwise a stranger could do that to the owner. The delay
grows, but only up to a few minutes. In addition, a browser that has logged in before is
recognised by a signed cookie and has a counter of its own, so an attack from elsewhere
does not slow it down at all.
"""

import math
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.orm import Session

from app.models.login_attempt import LoginAttempt

# For each kind of key: attempts without a delay, and the longest delay in seconds.
# The limit per username also stops guessing from many addresses. It is short, because
# it is the one that an attack can use against new devices of the owner.
LIMITS = {
    "device": (5, 300),
    "address": (5, 300),
    "user": (10, 60),
}
FORGET_AFTER = timedelta(hours=1)


def login_keys(*, username: str, address: str, device_id: str | None) -> list[str]:
    if device_id:
        return [f"device:{device_id}"]
    # Always in this order. Requests that lock the same rows in a different order could
    # block each other.
    return [f"address:{address}", f"user:{username}"]


def _delay(key: str, failures: int) -> int:
    free_attempts, longest = LIMITS[key.partition(":")[0]]
    if failures < free_attempts:
        return 0
    return min(longest, 2 ** min(failures - free_attempts + 1, 20))


def _as_utc(value: datetime) -> datetime:
    # SQLite in the tests gives times back without a time zone.
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _lock_counter(db: Session, key: str, now: datetime) -> LoginAttempt:
    """Creates the counter if necessary and locks it until the transaction ends."""
    dialect = postgresql if db.get_bind().dialect.name == "postgresql" else sqlite
    insert = dialect.insert(LoginAttempt).values(
        key=key, failures=0, last_attempt_at=now, blocked_until=now
    )
    # The update changes nothing. It is there to lock and return an existing row.
    statement = insert.on_conflict_do_update(
        index_elements=[LoginAttempt.key], set_={"key": insert.excluded.key}
    ).returning(LoginAttempt)
    return db.scalars(statement, execution_options={"populate_existing": True}).one()


def _forget_old_attempts(db: Session, now: datetime) -> None:
    old = (
        select(LoginAttempt.key)
        .where(LoginAttempt.last_attempt_at < now - FORGET_AFTER)
        .with_for_update(skip_locked=True)
    )
    db.execute(delete(LoginAttempt).where(LoginAttempt.key.in_(old)))
    db.commit()


def register_attempt(db: Session, keys: list[str]) -> int:
    """Counts a login attempt. Returns how many seconds to wait, or 0 if it may go on."""
    now = datetime.now(timezone.utc)
    _forget_old_attempts(db, now)

    counters = [_lock_counter(db, key, now) for key in keys]
    wait = max((_as_utc(counter.blocked_until) - now).total_seconds() for counter in counters)
    if wait > 0:
        # Attempts during a delay are not counted, otherwise the delay would never end.
        db.rollback()
        return math.ceil(wait)

    for counter in counters:
        counter.failures += 1
        counter.last_attempt_at = now
        counter.blocked_until = now + timedelta(seconds=_delay(counter.key, counter.failures))
    db.commit()
    return 0


def forget_attempts(db: Session, keys: list[str]) -> None:
    """After a successful login. One by one, to keep the order of the locks."""
    for key in keys:
        db.execute(delete(LoginAttempt).where(LoginAttempt.key == key))
