from app.core.crypto import decrypt_value
from app.models.camera import Camera
from app.services.onvif_service import ONVIFService


def run_ptz_action(camera: Camera, action: str) -> tuple[bool, str]:
    onvif_password = decrypt_value(camera.onvif_password_encrypted)
    return ONVIFService.send_ptz_command(
        camera=camera,
        action=action,
        onvif_password=onvif_password,
    )
