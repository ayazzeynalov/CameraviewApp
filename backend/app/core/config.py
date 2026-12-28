import json
from functools import lru_cache
from typing import Annotated
from urllib.parse import quote

from cryptography.fernet import Fernet
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
        # Otherwise an error about one setting prints the others, secrets included.
        hide_input_in_errors=True,
    )

    app_name: str = "Home Camera Monitor"
    # "development" turns on the interactive API documentation.
    environment: str = "production"
    api_v1_prefix: str = "/api"

    secret_key: str = Field(..., alias="SECRET_KEY")
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 60 * 24
    stay_signed_in_days: int = 14

    # How many of our own reverse proxies are in front of the API: 1 with Nginx or Traefik.
    # See client_address() in app/core/client_info.py.
    trusted_proxy_count: int = Field(default=0, ge=0)

    postgres_server: str = "postgres"
    postgres_port: int = 5432
    postgres_db: str = "camera_monitor"
    postgres_user: str = "postgres"
    postgres_password: str = "postgres"

    cors_origins: Annotated[list[str], NoDecode] = ["http://localhost:3000"]

    default_username: str = "admin"
    default_password: str = "change-me-now"

    snapshot_dir: str = "/app/storage/snapshots"
    # Older snapshots are deleted. 0 keeps everything.
    snapshot_retention_days: int = 0
    # The same for the entries of the activity list.
    activity_retention_days: int = 0
    # Automatic pictures per camera. The oldest ones make room for new ones.
    motion_snapshot_limit: int = 200
    media_hls_base_url: str = "/hls"
    # Control API of MediaMTX. Empty means that no media server is managed.
    media_api_url: str = ""
    media_api_username: str = "backend"
    media_api_password: str = ""
    media_rtsp_url: str = "rtsp://mediamtx:8554"

    # Receives a short text when something moves or a camera disappears, for example
    # https://ntfy.sh/<a name nobody can guess>. Empty sends nothing.
    notify_url: str = ""
    camera_status_check_interval_seconds: int = 30
    # Turn off where app.worker does the background work, so that the API can be scaled.
    camera_status_polling_enabled: bool = True

    # Encrypts the ONVIF passwords and the camera addresses. Without this key, both are lost.
    onvif_credential_key: str = Field(..., alias="ONVIF_CREDENTIAL_KEY")

    @field_validator("onvif_credential_key")
    @classmethod
    def check_onvif_credential_key(cls, value: str) -> str:
        try:
            Fernet(value)
        except ValueError:
            raise ValueError(
                "not a Fernet key. Create one with: openssl rand -base64 32 | tr '+/' '-_'"
            ) from None
        return value

    @field_validator("cors_origins", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: str | list[str] | None) -> list[str]:
        if value is None:
            return []

        if isinstance(value, list):
            return [str(origin).strip() for origin in value if str(origin).strip()]

        if not isinstance(value, str):
            raise TypeError("cors_origins must be a list or string")

        raw_value = value.strip()
        if not raw_value:
            return []

        if raw_value.startswith("["):
            try:
                parsed = json.loads(raw_value)
            except json.JSONDecodeError:
                parsed = None

            if isinstance(parsed, list):
                return [str(origin).strip() for origin in parsed if str(origin).strip()]

        return [origin.strip() for origin in raw_value.split(",") if origin.strip()]

    @property
    def database_url(self) -> str:
        # Without quoting, an "@" in the password makes the rest of it part of the host name,
        # and the error message then shows it.
        user = quote(self.postgres_user, safe="")
        password = quote(self.postgres_password, safe="")
        return (
            f"postgresql+psycopg2://{user}:{password}"
            f"@{self.postgres_server}:{self.postgres_port}/{self.postgres_db}"
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
