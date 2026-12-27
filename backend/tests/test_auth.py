from tests.conftest import TEST_PASSWORD, TEST_USERNAME


def test_login_with_valid_credentials_returns_working_token(client):
    response = client.post(
        "/api/auth/login",
        json={"username": TEST_USERNAME, "password": TEST_PASSWORD},
    )

    assert response.status_code == 200
    token = response.json()["access_token"]

    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["username"] == TEST_USERNAME


def test_login_with_wrong_password_returns_401(client):
    response = client.post(
        "/api/auth/login",
        json={"username": TEST_USERNAME, "password": "wrong-password"},
    )

    assert response.status_code == 401
    assert "access_token" not in response.json()


def test_check_accepts_the_session_cookie_only(client):
    assert client.get("/api/auth/check").status_code == 401

    token = client.post(
        "/api/auth/login",
        json={"username": TEST_USERNAME, "password": TEST_PASSWORD},
    ).json()["access_token"]

    assert client.get("/api/auth/check", headers={"Cookie": f"auth_token={token}"}).status_code == 204
    assert client.get("/api/auth/check", headers={"Cookie": "auth_token=forged"}).status_code == 401
