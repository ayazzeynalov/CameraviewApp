import os
import subprocess
import sys

import pytest
from fastapi.testclient import TestClient

from app.api.routes import auth
from tests.conftest import TEST_USERNAME


@pytest.mark.parametrize(
    ("path", "status"), [("/health", 200), ("/api/cameras", 401), ("/api/missing", 404)]
)
def test_every_answer_has_security_headers(client, path, status):
    response = client.get(path)

    assert response.status_code == status
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert response.headers["Cache-Control"] == "no-store"
    assert "default-src 'none'" in response.headers["Content-Security-Policy"]


def test_interactive_documentation_is_off_by_default(client):
    for path in ("/docs", "/redoc", "/openapi.json"):
        assert client.get(path).status_code == 404


def test_interactive_documentation_is_there_in_development():
    # A new interpreter, because the app reads its settings when it is imported.
    script = (
        "from fastapi.testclient import TestClient; from app.main import app;"
        "client = TestClient(app);"
        "print(client.get('/openapi.json').status_code,"
        " 'content-security-policy' in client.get('/docs').headers)"
    )
    result = subprocess.run(
        [sys.executable, "-W", "ignore", "-c", script],
        capture_output=True,
        text=True,
        env={**os.environ, "ENVIRONMENT": "development"},
    )

    assert result.stdout.split() == ["200", "False"], result.stderr


def test_errors_do_not_repeat_what_was_sent(client):
    response = client.post(
        "/api/auth/login", json={"username": "a", "password": "SECRET" * 100, "stay_signed_in": "x"}
    )

    assert response.status_code == 422
    assert "SECRET" not in response.text
    assert response.json()["detail"][0] == {
        "type": "string_too_long",
        "loc": ["body", "password"],
        "msg": "String should have at most 255 characters",
    }


@pytest.mark.parametrize(
    "body",
    [
        b"",
        b"{",
        b"[]",
        b"null",
        b'{"username": 1, "password": "x"}',
        b'{"username": "a\\u0000b", "password": "x"}',
        b'{"username": "\\ud800", "password": "x"}',
        b'{"username": "", "password": "x"}',
        b'{"username": "a", "password": ""}',
        b'{"username": "a", "password": null}',
        b"\xff\xfe",
    ],
)
def test_broken_login_requests_are_refused(client, body):
    response = client.post(
        "/api/auth/login", content=body, headers={"Content-Type": "application/json"}
    )

    assert response.status_code in {400, 422}


def test_password_may_contain_any_character(client):
    response = client.post(
        "/api/auth/login", json={"username": TEST_USERNAME, "password": "\x00\n\U0001f512"}
    )

    assert response.status_code == 401


def test_foreign_origin_is_not_allowed_to_read_answers(client):
    preflight = {"Access-Control-Request-Method": "DELETE", "Origin": "http://evil.example"}

    response = client.options("/api/cameras/1", headers=preflight)

    assert response.status_code == 400
    assert "access-control-allow-origin" not in response.headers


def test_unexpected_error_does_not_show_details(client, monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError("SECRET")

    monkeypatch.setattr(auth, "authenticate_user", broken)
    quiet_client = TestClient(client.app, raise_server_exceptions=False)

    response = quiet_client.post("/api/auth/login", json={"username": "a", "password": "b"})

    assert response.status_code == 500
    assert "SECRET" not in response.text
