"""Status checks and snapshots: the places where the server contacts a camera itself."""

import base64
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace

import pytest

from app.models.camera import Camera
from app.models.camera_status import CameraStatus
from app.services import hls_check_service, snapshot_service, status_service
from app.services.hls_check_service import is_hls_reachable
from app.services.snapshot_service import SnapshotCaptureError
from app.services.source_service import BlockedAddressError


@pytest.fixture
def hls_server(loopback_allowed):
    """A real HTTP server on two ports. Its answers are set per path as (status, headers)."""

    class Handler(BaseHTTPRequestHandler):
        answers = {}
        requests = []

        def answer(self):
            self.requests.append((self.command, self.path, dict(self.headers)))
            status, headers = self.answers.get(self.path, (404, {}))
            self.send_response(status)
            for name, value in headers.items():
                self.send_header(name, value)
            self.end_headers()

        do_GET = do_HEAD = answer

        def log_message(self, *args):
            pass

    servers = [ThreadingHTTPServer(("127.0.0.1", 0), Handler) for _ in range(2)]
    for server in servers:
        threading.Thread(target=server.serve_forever, daemon=True).start()
    Handler.port, Handler.other_port = [server.server_port for server in servers]
    yield Handler
    for server in servers:
        server.shutdown()
        server.server_close()


def test_hls_check(hls_server):
    hls_server.answers = {"/a.m3u8": (200, {}), "/moved.m3u8": (302, {"Location": "/a.m3u8"})}
    base = f"http://127.0.0.1:{hls_server.port}"

    assert is_hls_reachable(f"{base}/a.m3u8") == (True, "HLS endpoint reachable (HTTP 200)")
    assert is_hls_reachable(f"{base}/moved.m3u8")[0] is True
    assert is_hls_reachable(f"{base}/missing.m3u8") == (False, "HLS endpoint unreachable (HTTP 404)")


@pytest.mark.parametrize(
    "target", ["http://169.254.169.254/latest/meta-data/", "https://[::1]/", "http://127.0.0.2/"]
)
def test_redirect_to_a_blocked_address_is_not_followed(hls_server, target):
    hls_server.answers = {"/a.m3u8": (302, {"Location": target})}

    with pytest.raises(BlockedAddressError):
        is_hls_reachable(f"http://127.0.0.1:{hls_server.port}/a.m3u8")


@pytest.mark.parametrize("target", ["ftp://192.168.1.20/a.m3u8", "file:///etc/passwd"])
def test_redirect_to_another_protocol_is_not_followed(hls_server, target):
    hls_server.answers = {"/a.m3u8": (302, {"Location": target})}

    assert is_hls_reachable(f"http://127.0.0.1:{hls_server.port}/a.m3u8")[0] is False


def test_login_in_an_hls_address_stays_with_its_server(hls_server):
    hls_server.answers = {
        "/a.m3u8": (302, {"Location": "/b.m3u8"}),
        "/b.m3u8": (302, {"Location": f"http://127.0.0.1:{hls_server.other_port}/c.m3u8"}),
        "/c.m3u8": (200, {}),
    }

    assert is_hls_reachable(f"http://user:p%40ss@127.0.0.1:{hls_server.port}/a.m3u8")[0] is True

    login = "Basic " + base64.b64encode(b"user:p@ss").decode()
    sent = [(path, headers.get("Authorization")) for _, path, headers in hls_server.requests[-3:]]
    assert sent == [("/a.m3u8", login), ("/b.m3u8", login), ("/c.m3u8", None)]


def test_unreachable_hls_camera_does_not_reveal_its_password(monkeypatch):
    def refuse(host, port, timeout):
        raise ConnectionRefusedError(111, "Connection refused")

    monkeypatch.setattr(hls_check_service, "connect_to_camera", refuse)

    reachable, details = is_hls_reachable("http://user:SECRET@192.168.1.20/a.m3u8")

    assert not reachable
    assert details == "HLS endpoint unreachable ([Errno 111] Connection refused)"


def add_camera(db, rtsp_url, name="Door"):
    camera = Camera(name=name, room="Hall", rtsp_url=rtsp_url)
    db.add(camera)
    db.flush()
    return camera


@pytest.mark.parametrize(
    "address",
    [
        "rtsp://camera:99999/x",
        "rtsp://user:SECRET/x@camera/x",
        "http://[broken/x.m3u8",
        "rtsp://a..b/x",
        "rtsp://127.0.0.1/x",
        "http://169.254.169.254/x.m3u8",
        "",
    ],
)
def test_broken_address_in_the_database_does_not_stop_the_status_check(db, address):
    camera = add_camera(db, address)

    result = status_service.refresh_camera_status(db, camera)

    assert result.status in {"error", "offline"}
    assert "SECRET" not in result.details


def test_name_that_leads_to_a_blocked_address_is_reported(db, monkeypatch):
    def blocked(host, port, timeout):
        raise BlockedAddressError()

    monkeypatch.setattr(status_service, "connect_to_camera", blocked)

    result = status_service.refresh_camera_status(db, add_camera(db, "rtsp://camera.example/x"))

    assert result.status == "error"
    assert "not allowed" in result.details


@pytest.fixture
def ffmpeg(monkeypatch):
    """Records the commands instead of running them."""
    commands = []
    result = subprocess.CompletedProcess([], returncode=1, stdout="", stderr="")

    def fake_run(command, **kwargs):
        commands.append(command)
        return result

    monkeypatch.setattr(snapshot_service.subprocess, "run", fake_run)
    return SimpleNamespace(commands=commands, result=result)


@pytest.mark.parametrize(
    ("address", "protocols", "demuxer"),
    [
        ("rtsp://192.168.1.20/x", {"tcp", "tls"}, "rtsp"),
        ("rtsps://192.168.1.20/x", {"tcp", "tls"}, "rtsp"),
        ("http://192.168.1.20/x.m3u8", {"http", "https", "tcp", "tls", "crypto"}, "hls"),
    ],
)
def test_ffmpeg_gets_only_the_protocols_it_needs(ffmpeg, tmp_path, address, protocols, demuxer):
    with pytest.raises(SnapshotCaptureError):
        snapshot_service._capture_frame(address, tmp_path / "x.png")

    command = ffmpeg.commands[0]
    before_input = command[: command.index("-i")]
    assert set(before_input[before_input.index("-protocol_whitelist") + 1].split(",")) == protocols
    assert before_input[before_input.index("-f") + 1] == demuxer
    assert command[command.index("-i") + 1] == address
    assert command.count(address) == 1


@pytest.mark.parametrize(
    "address",
    [
        "-version",
        "file:///etc/passwd",
        "concat:/etc/passwd",
        "http://192.168.1.20/a.mp4",
        "rtsp://127.0.0.1/x",
        "",
    ],
)
def test_ffmpeg_is_not_started_for_other_addresses(ffmpeg, tmp_path, address):
    with pytest.raises(SnapshotCaptureError):
        snapshot_service._capture_frame(address, tmp_path / "x.png")

    assert ffmpeg.commands == []


def test_snapshot_error_does_not_reveal_the_password(ffmpeg, tmp_path):
    address = "rtsp://user:SECRET@192.168.1.20/x"
    ffmpeg.result.stderr = f"[in#0] Error\nError opening input file {address}: 401 Unauthorized\n"

    with pytest.raises(SnapshotCaptureError) as error:
        snapshot_service._capture_frame(address, tmp_path / "x.png")

    assert "SECRET" not in str(error.value)
    assert "401 Unauthorized" in str(error.value)


def test_snapshot_timeout_does_not_carry_the_command(monkeypatch, tmp_path):
    def timeout(command, **kwargs):
        raise subprocess.TimeoutExpired(command, 15)

    monkeypatch.setattr(snapshot_service.subprocess, "run", timeout)

    with pytest.raises(SnapshotCaptureError) as error:
        snapshot_service._capture_frame("rtsp://user:SECRET@192.168.1.20/x", tmp_path / "x.png")

    assert error.value.__suppress_context__


def test_one_broken_camera_does_not_stop_the_others(session_factory, monkeypatch):
    monkeypatch.setattr(status_service, "SessionLocal", session_factory)
    monkeypatch.setattr(status_service, "_is_rtsp_reachable", lambda host, port: (True, "ok"))
    with session_factory() as db:
        add_camera(db, "rtsp://camera:99999/x", name="broken")
        good = add_camera(db, "rtsp://192.168.1.20/x", name="good")
        good_id = good.id
        db.commit()

    status_service._poll_camera_status_once()

    with session_factory() as db:
        assert db.query(CameraStatus).filter_by(camera_id=good_id).one().status == "online"
