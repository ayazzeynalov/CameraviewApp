import bcrypt
import pytest
from sqlalchemy import select

from app.core.passwords import get_password_hash, needs_new_hash, verify_password
from app.models.user import User
from app.services import auth_service
from tests.conftest import TEST_PASSWORD, TEST_USERNAME


def old_hash(password: str) -> str:
    # The cost is the lowest possible one, to keep the tests fast.
    return bcrypt.hashpw(password.encode()[:72], bcrypt.gensalt(4)).decode()


def login(client, password, username=TEST_USERNAME):
    return client.post("/api/auth/login", json={"username": username, "password": password})


def set_hash(db, password_hash):
    db.scalar(select(User)).password_hash = password_hash
    db.commit()


def test_new_hashes_use_argon2id():
    password_hash = get_password_hash("secret")

    assert password_hash.startswith("$argon2id$v=19$m=47104,t=2,p=1$")
    assert verify_password("secret", password_hash)
    assert not verify_password("Secret", password_hash)
    assert not needs_new_hash("secret", password_hash)


@pytest.mark.parametrize("prefix", ["$2b$", "$2a$", "$2y$"])
def test_old_bcrypt_hashes_are_still_accepted(prefix):
    password_hash = old_hash("secret").replace("$2b$", prefix, 1)

    assert verify_password("secret", password_hash)
    assert not verify_password("wrong", password_hash)


def test_login_replaces_an_old_hash_once(client, db):
    set_hash(db, old_hash(TEST_PASSWORD))

    assert login(client, TEST_PASSWORD).status_code == 200
    db.expire_all()
    new_hash = db.scalar(select(User)).password_hash
    assert new_hash.startswith("$argon2id$")

    assert login(client, TEST_PASSWORD).status_code == 200
    db.expire_all()
    assert db.scalar(select(User)).password_hash == new_hash


def test_failed_login_keeps_the_old_hash(client, db):
    set_hash(db, old_hash(TEST_PASSWORD))

    assert login(client, "wrong").status_code == 401
    db.expire_all()
    assert db.scalar(select(User)).password_hash.startswith("$2b$")


def test_password_longer_than_bcrypt_allows_keeps_working(client, db):
    password = "a" * 72 + "end"
    set_hash(db, old_hash(password))

    # bcrypt cannot see the typing mistake. It must not become the new password.
    assert login(client, "a" * 72 + "edn").status_code == 200
    assert login(client, password).status_code == 200
    db.expire_all()
    assert db.scalar(select(User)).password_hash.startswith("$2b$")


def test_argon2_checks_the_whole_password():
    password_hash = get_password_hash("a" * 200 + "b")

    assert not verify_password("a" * 200 + "c", password_hash)


def test_unknown_user_costs_the_same_work_and_gets_the_same_answer(client, monkeypatch):
    checked = []
    real_verify = auth_service.verify_password

    def recording_verify(password, password_hash):
        checked.append(password_hash)
        return real_verify(password, password_hash)

    monkeypatch.setattr(auth_service, "verify_password", recording_verify)

    wrong_password = login(client, "wrong")
    # The right password of somebody else must not help either.
    unknown_user = login(client, TEST_PASSWORD, username="nobody")

    assert wrong_password.status_code == unknown_user.status_code == 401
    assert wrong_password.json() == unknown_user.json()
    assert len(checked) == 2 and checked[0] == checked[1]
