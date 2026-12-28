import subprocess
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.camera import Camera
from app.models.snapshot import Snapshot
from app.services.source_service import SOURCE_TYPE_RTSP, detect_source_type


class SnapshotCaptureError(RuntimeError):
    pass


def _ensure_snapshot_dir() -> Path:
    settings = get_settings()
    snapshot_dir = Path(settings.snapshot_dir)
    snapshot_dir.mkdir(parents=True, exist_ok=True)
    return snapshot_dir


def _build_ffmpeg_command(source_url: str, output_file: Path) -> list[str]:
    command = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-nostdin",
        "-y",
    ]

    if detect_source_type(source_url) == SOURCE_TYPE_RTSP:
        command.extend(["-rtsp_transport", "tcp"])

    command.extend(
        [
            "-i",
            source_url,
            "-frames:v",
            "1",
            str(output_file),
        ]
    )

    return command


def _capture_frame(source_url: str, output_file: Path) -> None:
    command = _build_ffmpeg_command(source_url=source_url, output_file=output_file)

    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
    except FileNotFoundError as exc:
        raise SnapshotCaptureError("ffmpeg is not installed in backend container.") from exc
    except subprocess.TimeoutExpired as exc:
        raise SnapshotCaptureError("Snapshot capture timed out.") from exc

    if result.returncode != 0:
        stderr_text = (result.stderr or "").strip()
        details = stderr_text.splitlines()[-1] if stderr_text else "ffmpeg failed"
        raise SnapshotCaptureError(f"Snapshot capture failed: {details}")

    if not output_file.exists() or output_file.stat().st_size == 0:
        raise SnapshotCaptureError("Snapshot capture failed: output file was not created.")


def take_snapshot(
    db: Session, camera: Camera, *, trigger: str = "manual", source_url: str | None = None
) -> Snapshot:
    snapshot_dir = _ensure_snapshot_dir()
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    # PNG for pictures somebody asked for, smaller JPEG for the many automatic ones.
    extension = "png" if trigger == "manual" else "jpg"
    filename = f"camera_{camera.id}_{timestamp}.{extension}"
    file_path = snapshot_dir / filename

    _capture_frame(source_url=source_url or camera.rtsp_url, output_file=file_path)

    snapshot = Snapshot(camera_id=camera.id, file_path=str(file_path), trigger=trigger)
    db.add(snapshot)
    db.flush()
    return snapshot


def list_snapshots(db: Session, camera_id: int) -> list[Snapshot]:
    return db.scalars(
        select(Snapshot)
        .where(Snapshot.camera_id == camera_id)
        .order_by(Snapshot.created_at.desc())
    ).all()
