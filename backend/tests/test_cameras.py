import pytest
from sqlalchemy import select

from app.api.routes import cameras
from app.models.camera import Camera
from app.models.snapshot import Snapshot
from app.services import source_service
from tests.conftest import TEST_PASSWORD, TEST_USERNAME

VALID = {"name": "Door", "room": "Hall", "rtsp_url": "rtsp://user:SECRET@192.168.1.20:554/live"}


@pytest.fixture
def api(client):
    """A client that is logged in like a script."""
    token = client.post(
        "/api/auth/login", json={"username": TEST_USERNAME, "password": TEST_PASSWORD}
    ).json()["access_token"]
    client.cookies.clear()
    client.headers["Authorization"] = f"Bearer {token}"
    return client


@pytest.fixture
def camera_id(api):
    response = api.post("/api/cameras", json=VALID)
    assert response.status_code == 201
    return response.json()["id"]


def test_answers_never_contain_the_camera_password(api, camera_id):
    answers = [
        api.get("/api/cameras"),
        api.get(f"/api/cameras/{camera_id}"),
        api.put(f"/api/cameras/{camera_id}", json={"rtsp_url": VALID["rtsp_url"] + "2"}),
        api.get(f"/api/cameras/{camera_id}/stream-info"),
        api.get("/api/events/recent"),
    ]

    for answer in answers:
        assert answer.status_code == 200
        assert "SECRET" not in answer.text
    assert answers[1].json()["rtsp_url"] == "rtsp://192.168.1.20:554/live"


@pytest.mark.parametrize(
    "change",
    [
        {"name": ""},
        {"name": "   "},
        {"name": "x" * 121},
        {"name": "Do\x00or"},
        {"name": "Do\nor"},
        {"name": None},
        {"room": "x" * 121},
        {"room": None},
        {"rtsp_url": ""},
        {"rtsp_url": None},
        {"rtsp_url": "file:///etc/passwd"},
        {"rtsp_url": "rtsp://localhost/x"},
        {"rtsp_url": "rtsp://169.254.169.254/x"},
        {"onvif_host": "127.0.0.1"},
        {"onvif_host": "http://192.168.1.5/onvif"},
        {"onvif_host": "x" * 256},
        {"onvif_port": 0},
        {"onvif_port": 65536},
        {"onvif_username": "x" * 121},
        {"onvif_username": "ad\x00min"},
        {"onvif_password": "x" * 256},
        {"is_active": None},
        {"is_active": "maybe"},
    ],
)
def test_invalid_input_is_refused(api, camera_id, change):
    assert api.post("/api/cameras", json={**VALID, **change}).status_code == 422
    assert api.put(f"/api/cameras/{camera_id}", json=change).status_code == 422


@pytest.mark.parametrize(
    "change",
    [
        {"name": "x" * 120},
        {"name": "  \u041a\u0443\u0445\u043d\u044f \U0001f3e0 "},
        {"onvif_host": "192.168.1.5", "onvif_port": 65535},
        {"onvif_host": ""},
        {"onvif_host": None, "onvif_port": None, "onvif_username": None, "onvif_password": None},
        {"onvif_password": "p\u00e4ss w\u00f6rd"},
        {},
    ],
)
def test_valid_input_is_accepted(api, camera_id, change):
    assert api.post("/api/cameras", json={**VALID, **change}).status_code == 201
    response = api.put(f"/api/cameras/{camera_id}", json=change)
    assert response.status_code == 200
    if "name" in change:
        assert response.json()["name"] == change["name"].strip()


def test_host_name_that_leads_to_a_blocked_address_is_refused(api, camera_id, monkeypatch):
    def blocked(host, port, *args, **kwargs):
        return [(2, 1, 6, "", ("127.0.0.1", port))]

    monkeypatch.setattr(source_service.socket, "getaddrinfo", blocked)
    change = {"rtsp_url": "rtsp://looks-harmless.example/x"}

    assert api.post("/api/cameras", json={**VALID, **change}).status_code == 422
    assert api.put(f"/api/cameras/{camera_id}", json=change).status_code == 422


def test_unknown_host_name_is_accepted_because_the_camera_may_be_off(api, monkeypatch):
    def unknown(*args, **kwargs):
        raise OSError("Name or service not known")

    monkeypatch.setattr(source_service.socket, "getaddrinfo", unknown)

    response = api.post("/api/cameras", json={**VALID, "rtsp_url": "rtsp://camera.invalid:554/x"})

    assert response.status_code == 201


def test_every_route_needs_a_login(client):
    open_paths = {"/api/auth/login", "/health"}
    checked = 0
    for path, methods in client.app.openapi()["paths"].items():
        if path in open_paths:
            continue
        url = path.replace("{camera_id}", "1").replace("{snapshot_id}", "1")
        for method in methods:
            assert client.request(method.upper(), url, json={}).status_code == 401, (method, path)
            checked += 1
    assert checked >= 18


def test_snapshot_outside_the_directory_is_not_served(api, camera_id, db, tmp_path, monkeypatch):
    root = tmp_path / "snapshots"
    root.mkdir()
    secret = tmp_path / "secret.txt"
    secret.write_text("secret")
    (root / "link.png").symlink_to(secret)
    (root / "good.png").write_bytes(b"picture")
    monkeypatch.setattr(cameras.settings, "snapshot_dir", str(root))

    def get(path, camera=camera_id):
        snapshot = Snapshot(camera_id=camera_id, file_path=str(path))
        db.add(snapshot)
        db.commit()
        return api.get(f"/api/cameras/{camera}/snapshots/{snapshot.id}/file")

    assert get(root / "good.png").content == b"picture"
    for path in (secret, root / ".." / "secret.txt", root / "link.png", root, "/etc/passwd"):
        response = get(path)
        assert response.status_code in {400, 404}
        assert b"secret" not in response.content

    other = api.post("/api/cameras", json=VALID).json()["id"]
    assert get(root / "good.png", camera=other).status_code == 404


def test_deleted_camera_is_gone(api, camera_id, db):
    assert api.delete(f"/api/cameras/{camera_id}").status_code == 204
    assert api.get(f"/api/cameras/{camera_id}").status_code == 404
    assert db.scalar(select(Camera)) is None


def test_the_list_shows_the_newest_picture_of_each_camera(api, camera_id, db):
    other_id = api.post("/api/cameras", json={**VALID, "name": "Garage"}).json()["id"]
    db.add_all(
        [
            Snapshot(camera_id=camera_id, file_path="/x/old.png"),
            Snapshot(camera_id=camera_id, file_path="/x/new.jpg", trigger="motion"),
        ]
    )
    db.commit()
    newest = db.scalar(select(Snapshot.id).where(Snapshot.file_path == "/x/new.jpg"))

    pictures = {camera["id"]: camera["latest_snapshot"] for camera in api.get("/api/cameras").json()}

    assert pictures[other_id] is None
    assert pictures[camera_id]["trigger"] == "motion"
    assert pictures[camera_id]["file_url"] == f"/api/cameras/{camera_id}/snapshots/{newest}/file"
