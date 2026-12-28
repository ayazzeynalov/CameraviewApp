"""Password hashes: Argon2id for new ones, bcrypt only to read old ones."""

from threading import BoundedSemaphore

import bcrypt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

# 46 MiB is one of the settings OWASP recommends, with one pass more than its minimum.
# It suits the memory limit of 384 MiB per pod better than the smaller 19 MiB setting:
# the C library returns blocks above 32 MiB to the system at once, but keeps smaller
# ones. After ten threads, 19 MiB left 202 MiB in the process and 46 MiB left 12 MiB.
_hasher = PasswordHasher(time_cost=2, memory_cost=46 * 1024, parallelism=1)

# FastAPI runs up to 40 requests at once. Without a limit, a burst of logins would need
# 40 x 46 MiB, and the pod would be killed.
_hash_slots = BoundedSemaphore(2)

BCRYPT_MAX_BYTES = 72


def get_password_hash(password: str) -> str:
    with _hash_slots:
        return _hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    with _hash_slots:
        if password_hash.startswith("$argon2"):
            try:
                return _hasher.verify(password_hash, password)
            except VerifyMismatchError:
                return False

        # bcrypt has always ignored everything after 72 bytes. Newer versions of the
        # library refuse longer passwords, so they are cut here to keep them working.
        return bcrypt.checkpw(password.encode()[:BCRYPT_MAX_BYTES], password_hash.encode())


def needs_new_hash(password: str, password_hash: str) -> bool:
    """Call this only after the password was verified."""
    if password_hash.startswith("$argon2"):
        return _hasher.check_needs_rehash(password_hash)

    # bcrypt did not check the end of a longer password. A typing mistake there would
    # become part of the new hash and lock the user out.
    return len(password.encode()) <= BCRYPT_MAX_BYTES
