import pytest

from app.core.metrics import REQUESTS, record_camera_check


def metric_lines(client, name):
    return [line for line in client.get("/metrics").text.splitlines() if line.startswith(name)]


def test_requests_are_counted_by_route_and_not_by_address(client):
    client.get("/api/cameras/4711")
    client.get("/api/cameras/4712")

    text = client.get("/metrics").text
    assert 'cameraview_http_requests_total{method="GET",route="/cameras/{camera_id}",status="401"}' in text
    assert "/cameras/4711" not in text


def test_failed_logins_have_the_name_the_alert_looks_for(client):
    client.post("/api/auth/login", json={"username": "somebody", "password": "wrong"})

    # See ManyFailedLogins in k8s/monitoring/alerts.yml.
    expected = 'cameraview_http_requests_total{method="POST",route="/auth/login",status="401"}'
    assert metric_lines(client, expected)


def test_unknown_addresses_share_one_series(client):
    # Otherwise a scanner could fill the memory of Prometheus with made-up addresses.
    REQUESTS.clear()
    for path in ("/api/one", "/api/two", "/wp-login.php"):
        client.get(path)

    lines = [line for line in metric_lines(client, "cameraview_http_requests_total") if '"404"' in line]
    assert len(lines) == 1
    assert 'route="unknown"' in lines[0]


@pytest.mark.parametrize("path", ["/health", "/metrics"])
def test_probes_are_not_counted(client, path):
    client.get(path)

    assert f'route="{path}"' not in client.get("/metrics").text


def test_deleted_cameras_disappear(client):
    record_camera_check({(1, "Door"): True, (2, "Garage"): False})
    assert sorted(metric_lines(client, "cameraview_camera_up{")) == [
        'cameraview_camera_up{camera="Door",camera_id="1"} 1.0',
        'cameraview_camera_up{camera="Garage",camera_id="2"} 0.0',
    ]

    record_camera_check({(1, "Door"): True})
    assert len(metric_lines(client, "cameraview_camera_up{")) == 1
