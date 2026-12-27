from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from jose import jwt
from sqlalchemy import select

from app.core.config import get_settings
from app.main import app
from app.models.user_session import UserSession
from tests.conftest import TEST_PASSWORD, TEST_USERNAME

SAME_ORIGIN = {"Origin": "http://testserver"}


def login(client, headers=None, **options):
    return client.post(
        "/api/auth/login",
        json={"username": TEST_USERNAME, "password": TEST_PASSWORD, **options},
        headers=headers,
    )


def session_cookie(response) -> str:
    return next(
        value
        for value in response.headers.get_list("set-cookie")
        if value.startswith("auth_token=")
    )


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def fresh_client():
    return TestClient(app)


def signed(claims):
    return jwt.encode(claims, get_settings().secret_key, algorithm="HS256")


def test_cookie_attributes_over_http(client):
    cookie = session_cookie(login(client))

    assert "HttpOnly" in cookie
    assert "SameSite=lax" in cookie
    assert "Path=/" in cookie
    assert "Secure" not in cookie
    assert "Max-Age" not in cookie  # gone when the browser is closed


def test_cookie_is_secure_behind_an_https_proxy(client):
    cookie = session_cookie(login(client, headers={"X-Forwarded-Proto": "https"}))

    assert "Secure" in cookie


def test_stay_signed_in_keeps_cookie_and_session_equally_long(client, db):
    cookie = session_cookie(login(client, stay_signed_in=True))

    assert f"Max-Age={14 * 24 * 3600}" in cookie
    session = db.scalar(select(UserSession))
    remaining = session.expires_at.replace(tzinfo=timezone.utc) - datetime.now(timezone.utc)
    assert timedelta(days=13, hours=23) < remaining <= timedelta(days=14)


def test_web_page_does_not_get_to_see_the_token(client):
    response = login(client, cookie_only=True)

    assert response.status_code == 200
    assert response.json() == {}
    assert client.get("/api/auth/me").status_code == 200


def test_logout_ends_the_session_for_copied_tokens_too(client):
    copied = login(client).json()["access_token"]
    thief = fresh_client()
    assert thief.get("/api/auth/me", headers=bearer(copied)).status_code == 200

    response = client.post("/api/auth/logout", headers=SAME_ORIGIN)

    assert response.status_code == 204
    assert "auth_token" not in client.cookies
    assert client.get("/api/auth/me").status_code == 401
    assert thief.get("/api/auth/me", headers=bearer(copied)).status_code == 401
    assert thief.get("/api/auth/check", headers={"Cookie": f"auth_token={copied}"}).status_code == 401


def test_logout_leaves_other_sessions_open(client):
    phone = fresh_client()
    login(phone)
    login(client)

    client.post("/api/auth/logout", headers=SAME_ORIGIN)

    assert phone.get("/api/auth/me").status_code == 200


def test_logout_works_with_a_bearer_token(client):
    token = login(fresh_client()).json()["access_token"]

    assert client.post("/api/auth/logout", headers=bearer(token)).status_code == 204
    assert client.get("/api/auth/me", headers=bearer(token)).status_code == 401


def test_logout_without_a_session_is_refused(client):
    assert client.post("/api/auth/logout", headers=SAME_ORIGIN).status_code == 401


def test_expired_session_is_refused_even_if_the_token_is_not(client, db):
    login(client)
    db.scalar(select(UserSession)).expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    db.commit()

    response = client.get("/api/auth/me")

    assert response.status_code == 401
    # The cookie is removed, otherwise login page and dashboard would send the user in circles.
    assert "auth_token" not in client.cookies


def test_expired_sessions_are_deleted_at_the_next_login(client, db):
    login(client)
    db.scalar(select(UserSession)).expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    db.commit()

    login(client)

    assert len(db.scalars(select(UserSession)).all()) == 1


def test_forged_and_foreign_tokens_are_refused(client):
    response = login(client)
    token = response.json()["access_token"]
    device_token = client.cookies["login_device"]
    later = datetime.now(timezone.utc) + timedelta(hours=1)
    header, payload, signature = token.split(".")

    refused = [
        "",
        "x",
        "a.b.c",
        f"{header}.{payload}.",
        f"{header}.{payload}.{signature[::-1]}",
        jwt.encode({"sub": TEST_USERNAME, "exp": later}, "another key", algorithm="HS256"),
        # Tokens from before the update have no session.
        signed({"sub": TEST_USERNAME, "exp": later}),
        signed({"sub": TEST_USERNAME, "exp": later, "sid": "unknown"}),
        signed({"sub": TEST_USERNAME, "exp": later, "sid": ["unknown"]}),
        # The cookie that recognises a browser is not a login.
        device_token,
    ]
    for value in refused:
        answer = fresh_client().get("/api/auth/me", headers={"Cookie": f"auth_token={value}"})
        assert answer.status_code == 401, value


@pytest.mark.parametrize(
    "headers",
    [
        {},  # no browser sends this, and scripts should use the token
        {"Origin": "http://evil.example"},
        {"Origin": "null"},
        {"Sec-Fetch-Site": "cross-site", "Origin": "http://evil.example"},
        {"Sec-Fetch-Site": "same-site", "Origin": "http://testserver:9000"},
    ],
)
def test_foreign_page_cannot_change_anything_with_the_cookie(client, headers):
    login(client)

    for method, path in [
        ("POST", "/api/auth/logout"),
        ("POST", "/api/cameras"),
        ("PUT", "/api/cameras/1"),
        ("DELETE", "/api/cameras/1"),
        ("POST", "/api/cameras/1/snapshot"),
        ("POST", "/api/cameras/1/ptz/up"),
    ]:
        assert client.request(method, path, headers=headers).status_code == 403, path
    assert client.get("/api/auth/me").status_code == 200


def test_own_page_can_change_things_with_the_cookie(client):
    login(client)

    for headers in (SAME_ORIGIN, {"Sec-Fetch-Site": "same-origin"}):
        assert client.delete("/api/cameras/1", headers=headers).status_code == 404


def test_bearer_requests_do_not_need_an_origin(client):
    token = login(fresh_client()).json()["access_token"]

    assert client.delete("/api/cameras/1", headers=bearer(token)).status_code == 404


def test_other_authorization_schemes_do_not_skip_the_check(client):
    login(client)

    response = client.delete("/api/cameras/1", headers={"Authorization": "Basic eDp5"})

    assert response.status_code == 403


def test_foreign_page_cannot_start_a_login(client):
    assert login(client, headers={"Origin": "http://evil.example"}).status_code == 403
    assert login(client, headers=SAME_ORIGIN).status_code == 200
