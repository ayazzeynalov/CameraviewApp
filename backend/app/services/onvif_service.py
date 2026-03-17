from app.models.camera import Camera


class ONVIFService:
    @staticmethod
    def send_ptz_command(camera: Camera, action: str, onvif_password: str | None) -> tuple[bool, str]:
        if not camera.onvif_host or not camera.onvif_username or not onvif_password:
            return False, "ONVIF configuration is incomplete"

        # STUB: Add real ONVIF PTZ command dispatch here (zeep/onvif client).
        return False, f"PTZ '{action}' is stubbed; ONVIF integration not implemented yet"
