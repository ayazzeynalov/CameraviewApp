from datetime import datetime, timedelta, timezone
from threading import BoundedSemaphore

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.api.routes import auth
from app.core.config import get_settings
from app.main import app
from app.models.activity_event import ActivityEvent
from app.models.login_attempt import LoginAttempt
from app.services import auth_service
from app.services.login_limit_service import (
    FORGET_AFTER,
    LIMITS,
    _delay,
    login_keys,
    register_attempt,
)
from tests.conftest import TEST_PASSWORD, TEST_USERNAME

FREE_ATTEMPTS = LIMITS["address"][0]


@pytest.fixture(autouse=True)
def one_proxy(monkeypatch):
    monkeypatch.setattr(get_settings(), "trusted_proxy_count", 1)


@pytest.fixture
def password_checks(monkeypatch):
    """Counts how often a password was really compared."""
    calls = []
    real_verify = auth_service.verify_password

    def counting_verify(password, password_hash):
        calls.append(password)
        return real_verify(password, password_hash)

    monkeypatch.setattr(auth_service, "verify_password", counting_verify)
    return calls


def login(client, password="wrong", username=TEST_USERNAME, address="203.0.113.7"):
    return client.post(
        "/api/auth/login",
        json={"username": username, "password": password},
        headers={"X-Forwarded-For": address},
    )


def let_time_pass(db, delta):
    db.expire_all()
    for counter in db.scalars(select(LoginAttempt)):
        counter.blocked_until -= delta
        counter.last_attempt_at -= delta
    db.commit()


def new_browser():
    return TestClient(app)


def test_guessing_is_stopped_after_a_few_attempts(client, password_checks):
    statuses = [login(client).status_code for _ in range(15)]

    assert statuses == [401] * FREE_ATTEMPTS + [429] * (15 - FREE_ATTEMPTS)
    assert len(password_checks) == FREE_ATTEMPTS


def test_blocked_answer_says_when_to_come_back(client):
    for _ in range(FREE_ATTEMPTS):
        login(client)
    response = login(client)

    assert response.status_code == 429
    assert 1 <= int(response.headers["Retry-After"]) <= 2
    assert "Try again in" in response.json()["detail"]


def test_right_password_has_to_wait_too(client, password_checks):
    for _ in range(FREE_ATTEMPTS):
        login(client)

    # Otherwise the answer would tell a guesser that the password is right.
    assert login(client, TEST_PASSWORD).status_code == 429
    assert TEST_PASSWORD not in password_checks


def test_right_password_works_after_the_delay_and_clears_the_counters(client, db):
    for _ in range(FREE_ATTEMPTS):
        login(client)
    let_time_pass(db, timedelta(seconds=3))

    assert login(client, TEST_PASSWORD).status_code == 200
    assert db.scalar(select(func.count()).select_from(LoginAttempt)) == 0


def test_requests_during_the_delay_do_not_extend_it(client, db):
    for _ in range(FREE_ATTEMPTS):
        login(client)
    before = [(row.key, row.failures, row.blocked_until) for row in db.scalars(select(LoginAttempt))]
    for _ in range(10):
        login(client)
    db.expire_all()

    assert before == [(row.key, row.failures, row.blocked_until) for row in db.scalars(select(LoginAttempt))]


def test_delay_grows_and_has_an_upper_bound():
    delays = [_delay("address:x", failures) for failures in range(1, 16)]

    assert delays == [0, 0, 0, 0, 2, 4, 8, 16, 32, 64, 128, 256, 300, 300, 300]
    assert _delay("user:x", 1_000_000) == 60


def test_changing_the_claimed_address_does_not_help(client):
    for number in range(FREE_ATTEMPTS):
        login(client, address=f"10.9.9.{number}, 203.0.113.7")

    assert login(client, address="10.9.9.99, 203.0.113.7").status_code == 429


def test_many_addresses_run_into_the_limit_for_the_username(client):
    free, longest = LIMITS["user"]
    statuses = [login(client, address=f"203.0.113.{number}").status_code for number in range(free + 3)]

    assert statuses == [401] * free + [429] * 3
    # Somebody else's attack must not lock a new device of the owner out for long.
    assert longest <= 60


def test_unknown_usernames_are_limited_in_the_same_way(client):
    free, _ = LIMITS["user"]

    def attack(username, network):
        return [
            login(client, username=username, address=f"{network}.{number}").status_code
            for number in range(free + 2)
        ]

    assert attack(TEST_USERNAME, "198.51.100") == attack("nobody", "203.0.113")


def test_attack_does_not_slow_down_a_browser_that_logged_in_before(client):
    owner = new_browser()
    assert login(owner, TEST_PASSWORD, address="192.168.1.10").status_code == 200
    for number in range(30):
        # The same address as the owner: many visitors can share one behind a proxy.
        login(new_browser(), address="192.168.1.10")
        login(new_browser(), address=f"203.0.113.{number}")

    assert login(new_browser(), TEST_PASSWORD, address="192.168.1.10").status_code == 429
    assert login(owner, TEST_PASSWORD, address="192.168.1.10").status_code == 200


def test_known_browser_is_limited_as_well(client):
    assert login(client, TEST_PASSWORD).status_code == 200
    statuses = [login(client).status_code for _ in range(FREE_ATTEMPTS + 1)]

    assert statuses == [401] * FREE_ATTEMPTS + [429]


def test_device_cookie_of_another_user_or_a_forged_one_is_ignored(client, db):
    assert login(client, TEST_PASSWORD).status_code == 200
    device_token = client.cookies["login_device"]

    login(client, username="nobody")
    client.cookies.set("login_device", device_token[:-3] + "abc", path="/api/auth/login")
    login(new_browser())

    keys = set(db.scalars(select(LoginAttempt.key)))
    assert keys == {"address:203.0.113.7", "user:nobody", f"user:{TEST_USERNAME}"}


def test_counters_are_forgotten_after_a_while(client, db):
    for _ in range(FREE_ATTEMPTS):
        login(client)
    let_time_pass(db, FORGET_AFTER + timedelta(seconds=1))

    assert [login(client).status_code for _ in range(FREE_ATTEMPTS)] == [401] * FREE_ATTEMPTS


def test_old_counters_of_others_are_deleted(client, db):
    login(client, username="a", address="203.0.113.1")
    let_time_pass(db, FORGET_AFTER + timedelta(seconds=1))
    login(client, username="b", address="203.0.113.2")

    assert set(db.scalars(select(LoginAttempt.key))) == {"address:203.0.113.2", "user:b"}


def test_blocked_attempts_do_not_fill_the_activity_log(client, db):
    for _ in range(FREE_ATTEMPTS + 20):
        login(client)

    events = db.scalars(select(ActivityEvent).where(ActivityEvent.event_type == "auth.login_failed"))
    assert len(events.all()) == FREE_ATTEMPTS


def test_no_counter_is_kept_for_a_username_when_the_address_is_blocked(db):
    now = datetime.now(timezone.utc)
    db.add(
        LoginAttempt(
            key="address:x", failures=9, last_attempt_at=now, blocked_until=now + timedelta(seconds=30)
        )
    )
    db.commit()

    assert register_attempt(db, login_keys(username="u", address="x", device_id=None)) > 0
    assert set(db.scalars(select(LoginAttempt.key))) == {"address:x"}


def test_login_is_refused_while_too_many_others_are_running(client, db, monkeypatch):
    slots = BoundedSemaphore(1)
    monkeypatch.setattr(auth, "_login_slots", slots)

    slots.acquire()
    response = login(client, TEST_PASSWORD)
    assert response.status_code == 503
    assert "Retry-After" in response.headers
    assert db.scalar(select(func.count()).select_from(LoginAttempt)) == 0

    slots.release()
    # Every way out of the route has to give the slot back.
    assert login(client).status_code == 401
    assert login(client, TEST_PASSWORD).status_code == 200
    assert login(client, TEST_PASSWORD).status_code == 200
