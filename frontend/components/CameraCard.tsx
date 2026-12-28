import Link from "next/link";

import SourceBadge from "@/components/SourceBadge";
import StatusBadge from "@/components/StatusBadge";
import type { Camera, CameraStatus } from "@/lib/types";

type CameraCardProps = {
  camera: Camera;
  status?: CameraStatus;
};

export default function CameraCard({ camera, status }: CameraCardProps) {
  const effectiveStatus = status ?? camera.latest_status ?? null;
  const statusText = effectiveStatus?.details || "No status details yet.";
  const checkedAt = effectiveStatus
    ? new Date(effectiveStatus.last_checked_at).toLocaleString()
    : "Not checked yet";

  return (
    <article className="camera-card">
      <Link className="camera-card-picture" href={`/cameras/${camera.id}`} tabIndex={-1} aria-hidden="true">
        {camera.latest_snapshot ? (
          <>
            <img src={camera.latest_snapshot.file_url} alt="" loading="lazy" />
            <span className="camera-card-picture-note">
              {camera.latest_snapshot.trigger === "motion" ? "Motion, " : "Snapshot, "}
              {new Date(camera.latest_snapshot.created_at).toLocaleString()}
            </span>
          </>
        ) : (
          <span className="camera-card-no-picture">No picture yet</span>
        )}
      </Link>

      <div className="camera-card-head">
        <div className="camera-card-title-wrap">
          <h2 className="camera-card-title">{camera.name}</h2>
          <p className="camera-card-room">{camera.room}</p>
        </div>
        <StatusBadge status={effectiveStatus?.status || "unknown"} />
      </div>

      <div className="camera-card-meta">
        <SourceBadge sourceType={camera.source_type} />
        <span className="meta-pill">{camera.is_active ? "Active" : "Disabled"}</span>
        <span className="meta-pill">PTZ {camera.has_onvif_credentials && camera.onvif_host ? "Enabled" : "Off"}</span>
      </div>

      <div className="camera-card-details">
        <div className="camera-card-detail">
          <span className="camera-card-detail-label">Status</span>
          <p className="camera-card-detail-value">{statusText}</p>
        </div>
        <div className="camera-card-detail">
          <span className="camera-card-detail-label">Last Checked</span>
          <p className="camera-card-detail-value">{checkedAt}</p>
        </div>
      </div>

      <div className="camera-card-footer">
        <Link className="button" href={`/cameras/${camera.id}`}>
          Open Camera
        </Link>
        <Link className="button secondary" href={`/cameras/${camera.id}/edit`}>
          Settings
        </Link>
      </div>
    </article>
  );
}
