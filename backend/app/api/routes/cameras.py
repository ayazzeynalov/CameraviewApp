import mimetypes
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Response, status
from fastapi.responses import FileResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.crypto import encrypt_value
from app.core.deps import get_current_user
from app.db.session import get_db
from app.models.camera import Camera
from app.models.camera_status import CameraStatus
from app.models.snapshot import Snapshot
from app.models.user import User
from app.schemas.camera import (
    CameraCreate,
    CameraPicture,
    CameraPTZResponse,
    CameraRead,
    CameraStatusSummary,
    CameraStreamInfo,
    CameraUpdate,
)
from app.schemas.snapshot import SnapshotRead
from app.schemas.status import CameraStatusRead
from app.services.activity_service import log_event
from app.services.media_service import try_sync_media_paths
from app.services.ptz_service import run_ptz_action
from app.services.snapshot_service import (
    SnapshotCaptureError,
    list_snapshots,
    take_snapshot,
)
from app.services.source_service import (
    BlockedAddressError,
    detect_source_type,
    redact_source_url,
    resolve_camera_host,
    split_source_url,
)
from app.services.status_service import get_or_create_status, refresh_camera_status
from app.services.stream_service import build_stream_info

router = APIRouter(
    prefix="/cameras",
    tags=["cameras"],
    dependencies=[Depends(get_current_user)],
)
settings = get_settings()


def _get_camera_or_404(db: Session, camera_id: int) -> Camera:
    camera = db.scalar(select(Camera).where(Camera.id == camera_id))
    if not camera:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Camera not found",
        )
    return camera


def _refuse_blocked_host(source_url: str) -> None:
    """A harmless name can lead to a blocked address, and only DNS can tell."""
    _, host, port = split_source_url(source_url)
    try:
        resolve_camera_host(host, port)
    except BlockedAddressError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Camera address: {exc}",
        ) from None
    except OSError:
        # Unknown for now. The camera may be off, and every connection checks again.
        pass


def _to_status_summary(status_obj: CameraStatus | None) -> CameraStatusSummary | None:
    if not status_obj:
        return None

    return CameraStatusSummary(
        camera_id=status_obj.camera_id,
        status=status_obj.status,
        last_checked_at=status_obj.last_checked_at,
        details=status_obj.details,
    )


def _snapshot_url(snapshot: Snapshot) -> str:
    return (
        f"{settings.api_v1_prefix}/cameras/{snapshot.camera_id}/snapshots/{snapshot.id}/file"
    )


def _latest_snapshots(db: Session, camera_ids: list[int]) -> dict[int, Snapshot]:
    newest = (
        select(func.max(Snapshot.id))
        .where(Snapshot.camera_id.in_(camera_ids))
        .group_by(Snapshot.camera_id)
    )
    snapshots = db.scalars(select(Snapshot).where(Snapshot.id.in_(newest)))
    return {snapshot.camera_id: snapshot for snapshot in snapshots}


def _to_camera_read(
    camera: Camera,
    status_obj: CameraStatus | None = None,
    snapshot: Snapshot | None = None,
) -> CameraRead:
    has_onvif_credentials = bool(camera.onvif_username and camera.onvif_password_encrypted)
    return CameraRead(
        id=camera.id,
        name=camera.name,
        room=camera.room,
        rtsp_url=redact_source_url(camera.rtsp_url),
        onvif_host=camera.onvif_host,
        onvif_port=camera.onvif_port,
        has_onvif_credentials=has_onvif_credentials,
        source_type=detect_source_type(camera.rtsp_url),
        latest_status=_to_status_summary(status_obj),
        latest_snapshot=CameraPicture(
            file_url=_snapshot_url(snapshot),
            trigger=snapshot.trigger,
            created_at=snapshot.created_at,
        )
        if snapshot
        else None,
        is_active=camera.is_active,
        motion_detection=camera.motion_detection,
        created_at=camera.created_at,
    )


def _to_snapshot_read(snapshot: Snapshot) -> SnapshotRead:
    file_url = _snapshot_url(snapshot)
    return SnapshotRead(
        id=snapshot.id,
        camera_id=snapshot.camera_id,
        file_path=snapshot.file_path,
        trigger=snapshot.trigger,
        file_url=file_url,
        preview_url=file_url,
        created_at=snapshot.created_at,
    )


def _get_snapshot_or_404(db: Session, camera_id: int, snapshot_id: int) -> Snapshot:
    snapshot = db.scalar(
        select(Snapshot).where(
            Snapshot.id == snapshot_id,
            Snapshot.camera_id == camera_id,
        )
    )
    if not snapshot:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Snapshot not found",
        )
    return snapshot


def _resolve_snapshot_path(snapshot: Snapshot) -> Path:
    snapshot_path = Path(snapshot.file_path).resolve()
    snapshot_root = Path(settings.snapshot_dir).resolve()

    try:
        snapshot_path.relative_to(snapshot_root)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid snapshot path",
        ) from exc

    if not snapshot_path.exists() or not snapshot_path.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Snapshot file not found on disk",
        )

    return snapshot_path


@router.get("", response_model=list[CameraRead])
def get_cameras(
    db: Session = Depends(get_db),
) -> list[CameraRead]:
    cameras = db.scalars(select(Camera).order_by(Camera.created_at.desc())).all()
    camera_ids = [camera.id for camera in cameras]

    status_by_camera_id: dict[int, CameraStatus] = {}
    if camera_ids:
        statuses = db.scalars(
            select(CameraStatus).where(CameraStatus.camera_id.in_(camera_ids))
        ).all()
        status_by_camera_id = {status_row.camera_id: status_row for status_row in statuses}
    snapshots = _latest_snapshots(db, camera_ids)

    return [
        _to_camera_read(camera, status_by_camera_id.get(camera.id), snapshots.get(camera.id))
        for camera in cameras
    ]


@router.post("", response_model=CameraRead, status_code=status.HTTP_201_CREATED)
def create_camera(
    payload: CameraCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CameraRead:
    _refuse_blocked_host(payload.rtsp_url)
    camera_data = payload.model_dump(exclude={"onvif_password"})
    encrypted_onvif_password = (
        encrypt_value(payload.onvif_password) if payload.onvif_password else None
    )

    camera = Camera(
        **camera_data,
        onvif_password_encrypted=encrypted_onvif_password,
    )
    db.add(camera)
    db.flush()

    status_obj = get_or_create_status(db=db, camera_id=camera.id)
    log_event(
        db,
        event_type="camera.created",
        message=f"Camera '{camera.name}' was created",
        details=f"room={camera.room}",
        camera_id=camera.id,
        user_id=current_user.id,
    )

    db.commit()
    try_sync_media_paths(db)
    db.refresh(camera)
    db.refresh(status_obj)
    return _to_camera_read(camera, status_obj)


@router.get("/{camera_id}", response_model=CameraRead)
def get_camera(
    camera_id: int,
    db: Session = Depends(get_db),
) -> CameraRead:
    camera = _get_camera_or_404(db=db, camera_id=camera_id)
    status_obj = get_or_create_status(db=db, camera_id=camera.id)
    return _to_camera_read(camera, status_obj)


@router.put("/{camera_id}", response_model=CameraRead)
def update_camera(
    camera_id: int,
    payload: CameraUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CameraRead:
    camera = _get_camera_or_404(db=db, camera_id=camera_id)
    status_obj = get_or_create_status(db=db, camera_id=camera_id)
    update_data = payload.model_dump(exclude_unset=True)
    if "rtsp_url" in update_data:
        _refuse_blocked_host(update_data["rtsp_url"])

    if "onvif_password" in update_data:
        onvif_password = update_data.pop("onvif_password")
        camera.onvif_password_encrypted = (
            encrypt_value(onvif_password) if onvif_password else None
        )

    changed_fields = []
    for field, value in update_data.items():
        setattr(camera, field, value)
        changed_fields.append(field)

    db.add(camera)
    log_event(
        db,
        event_type="camera.updated",
        message=f"Camera '{camera.name}' was updated",
        details=(
            f"changed_fields={','.join(changed_fields)}"
            if changed_fields
            else "No effective field changes"
        ),
        camera_id=camera.id,
        user_id=current_user.id,
    )
    db.commit()
    try_sync_media_paths(db)
    db.refresh(camera)
    db.refresh(status_obj)
    return _to_camera_read(camera, status_obj)


@router.delete("/{camera_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_camera(
    camera_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    camera = _get_camera_or_404(db=db, camera_id=camera_id)

    log_event(
        db,
        event_type="camera.deleted",
        severity="warning",
        message=f"Camera '{camera.name}' was deleted",
        details=f"camera_id={camera.id}; room={camera.room}",
        camera_id=camera.id,
        user_id=current_user.id,
    )

    db.delete(camera)
    db.commit()
    try_sync_media_paths(db)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{camera_id}/status", response_model=CameraStatusRead)
def get_camera_status(
    camera_id: int,
    db: Session = Depends(get_db),
) -> CameraStatusRead:
    camera = _get_camera_or_404(db=db, camera_id=camera_id)
    status_obj = refresh_camera_status(db=db, camera=camera, emit_events=True)
    db.commit()

    return CameraStatusRead(
        camera_id=camera.id,
        status=status_obj.status,
        last_checked_at=status_obj.last_checked_at,
        details=status_obj.details,
    )


@router.get("/{camera_id}/stream-info", response_model=CameraStreamInfo)
def get_camera_stream_info(
    camera_id: int,
    db: Session = Depends(get_db),
) -> CameraStreamInfo:
    camera = _get_camera_or_404(db=db, camera_id=camera_id)
    return build_stream_info(camera=camera)


@router.post("/{camera_id}/snapshot", response_model=SnapshotRead, status_code=status.HTTP_201_CREATED)
def create_snapshot(
    camera_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> SnapshotRead:
    camera = _get_camera_or_404(db=db, camera_id=camera_id)
    try:
        snapshot = take_snapshot(db=db, camera=camera)
    except SnapshotCaptureError as exc:
        log_event(
            db,
            event_type="camera.snapshot_failed",
            severity="warning",
            message=f"Snapshot failed for camera '{camera.name}'",
            details=str(exc),
            camera_id=camera.id,
            user_id=current_user.id,
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc

    log_event(
        db,
        event_type="camera.snapshot_created",
        message=f"Snapshot created for camera '{camera.name}'",
        details=Path(snapshot.file_path).name,
        camera_id=camera.id,
        user_id=current_user.id,
    )

    db.commit()
    db.refresh(snapshot)
    return _to_snapshot_read(snapshot)


@router.get("/{camera_id}/snapshots", response_model=list[SnapshotRead])
def get_snapshots(
    camera_id: int,
    db: Session = Depends(get_db),
) -> list[SnapshotRead]:
    _get_camera_or_404(db=db, camera_id=camera_id)
    snapshots = list_snapshots(db=db, camera_id=camera_id)
    return [_to_snapshot_read(snapshot) for snapshot in snapshots]


@router.get("/{camera_id}/snapshots/{snapshot_id}/file")
def get_snapshot_file(
    camera_id: int,
    snapshot_id: int,
    db: Session = Depends(get_db),
) -> FileResponse:
    _get_camera_or_404(db=db, camera_id=camera_id)
    snapshot = _get_snapshot_or_404(db=db, camera_id=camera_id, snapshot_id=snapshot_id)
    snapshot_path = _resolve_snapshot_path(snapshot)

    media_type, _ = mimetypes.guess_type(str(snapshot_path))
    return FileResponse(
        path=snapshot_path,
        media_type=media_type or "application/octet-stream",
        filename=snapshot_path.name,
        content_disposition_type="inline",
    )


def _execute_ptz_action(
    camera_id: int,
    action: str,
    *,
    db: Session,
    current_user: User,
) -> CameraPTZResponse:
    camera = _get_camera_or_404(db=db, camera_id=camera_id)
    accepted, message = run_ptz_action(camera=camera, action=action)

    log_event(
        db,
        event_type=f"camera.ptz.{action}",
        severity="info" if accepted else "warning",
        message=f"PTZ action '{action}' on '{camera.name}'",
        details=message,
        camera_id=camera.id,
        user_id=current_user.id,
    )
    db.commit()

    return CameraPTZResponse(
        camera_id=camera.id,
        action=action,
        accepted=accepted,
        message=message,
    )


@router.post("/{camera_id}/ptz/up", response_model=CameraPTZResponse)
def ptz_up(
    camera_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CameraPTZResponse:
    return _execute_ptz_action(camera_id=camera_id, action="up", db=db, current_user=current_user)


@router.post("/{camera_id}/ptz/down", response_model=CameraPTZResponse)
def ptz_down(
    camera_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CameraPTZResponse:
    return _execute_ptz_action(camera_id=camera_id, action="down", db=db, current_user=current_user)


@router.post("/{camera_id}/ptz/left", response_model=CameraPTZResponse)
def ptz_left(
    camera_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CameraPTZResponse:
    return _execute_ptz_action(camera_id=camera_id, action="left", db=db, current_user=current_user)


@router.post("/{camera_id}/ptz/right", response_model=CameraPTZResponse)
def ptz_right(
    camera_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CameraPTZResponse:
    return _execute_ptz_action(camera_id=camera_id, action="right", db=db, current_user=current_user)


@router.post("/{camera_id}/ptz/zoom-in", response_model=CameraPTZResponse)
def ptz_zoom_in(
    camera_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CameraPTZResponse:
    return _execute_ptz_action(camera_id=camera_id, action="zoom-in", db=db, current_user=current_user)


@router.post("/{camera_id}/ptz/zoom-out", response_model=CameraPTZResponse)
def ptz_zoom_out(
    camera_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CameraPTZResponse:
    return _execute_ptz_action(camera_id=camera_id, action="zoom-out", db=db, current_user=current_user)
