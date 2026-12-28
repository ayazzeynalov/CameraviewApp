import pytest
from cryptography.fernet import Fernet
from pydantic import ValidationError
from sqlalchemy import text

from app.core.config import Settings, get_settings
from app.models.camera import Camera
from app.services.startup_service import encrypt_camera_addresses

ADDRESS = "rtsp://user:SECRET@192.168.1.20/live"


def stored_address(db, camera_id):
    return db.scalar(text("SELECT rtsp_url FROM cameras WHERE id = :id"), {"id": camera_id})


def add_camera(db, address=ADDRESS):
    camera = Camera(name="Door", room="Hall", rtsp_url=address)
    db.add(camera)
    db.commit()
    return camera


def add_old_camera(db, address=ADDRESS):
    """As the version before the encryption stored it."""
    camera = add_camera(db)
    db.execute(
        text("UPDATE cameras SET rtsp_url = :address WHERE id = :id"),
        {"address": address, "id": camera.id},
    )
    db.commit()
    return camera


def test_address_is_encrypted_in_the_database_only(db):
    camera = add_camera(db)

    assert stored_address(db, camera.id).startswith("enc:v1:")
    assert "SECRET" not in stored_address(db, camera.id)
    db.expire_all()
    assert db.get(Camera, camera.id).rtsp_url == ADDRESS


def test_same_address_looks_different_each_time(db):
    first, second = add_camera(db), add_camera(db)

    assert stored_address(db, first.id) != stored_address(db, second.id)


def test_old_plain_text_address_can_still_be_read(db):
    camera = add_old_camera(db)

    assert db.get(Camera, camera.id).rtsp_url == ADDRESS


def test_startup_encrypts_old_addresses_once(db):
    old, new = add_old_camera(db), add_camera(db)
    before = stored_address(db, new.id)

    encrypt_camera_addresses(db)
    db.commit()
    encrypted = stored_address(db, old.id)
    encrypt_camera_addresses(db)
    db.commit()

    assert encrypted.startswith("enc:v1:")
    assert stored_address(db, old.id) == encrypted
    assert stored_address(db, new.id) == before
    db.expire_all()
    assert db.get(Camera, old.id).rtsp_url == ADDRESS


def test_changing_another_field_keeps_the_address(db):
    camera = add_camera(db)
    before = stored_address(db, camera.id)

    camera.name = "Garden"
    db.commit()

    assert stored_address(db, camera.id) == before


def test_wrong_key_hides_the_address_but_does_not_destroy_it(db, monkeypatch, caplog):
    camera = add_camera(db)
    before = stored_address(db, camera.id)
    right_key = get_settings().onvif_credential_key

    monkeypatch.setattr(get_settings(), "onvif_credential_key", Fernet.generate_key().decode())
    db.expire_all()
    assert db.get(Camera, camera.id).rtsp_url == ""
    assert "ONVIF_CREDENTIAL_KEY" in caplog.text
    encrypt_camera_addresses(db)
    db.get(Camera, camera.id).name = "Garden"
    db.commit()

    assert stored_address(db, camera.id) == before
    monkeypatch.setattr(get_settings(), "onvif_credential_key", right_key)
    db.expire_all()
    assert db.get(Camera, camera.id).rtsp_url == ADDRESS


@pytest.mark.parametrize("key", ["", "replace-with-a-fernet-key", "a" * 40, "a" * 44 + "="])
def test_unusable_key_is_reported_at_startup(monkeypatch, key):
    monkeypatch.setenv("ONVIF_CREDENTIAL_KEY", key)

    with pytest.raises(ValidationError, match="not a Fernet key"):
        Settings(_env_file=None)
