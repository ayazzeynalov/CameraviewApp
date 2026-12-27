"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useState } from "react";

import ActivityFeed from "@/components/ActivityFeed";
import AppHeader from "@/components/AppHeader";
import PTZControls from "@/components/PTZControls";
import SnapshotList from "@/components/SnapshotList";
import SourceBadge from "@/components/SourceBadge";
import StatusBadge from "@/components/StatusBadge";
import StreamPlayer from "@/components/StreamPlayer";
import {
  ApiError,
  createSnapshot,
  getCamera,
  getCameraStatus,
  getCameraStreamInfo,
  getRecentEvents,
  getSnapshots,
  sendPTZ
} from "@/lib/api";
import { clearAuthToken } from "@/lib/auth";
import type {
  ActivityEvent,
  Camera,
  CameraStatus,
  CameraStreamInfo,
  PTZAction,
  PTZResponse,
  Snapshot
} from "@/lib/types";

export default function CameraDetailsPage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const cameraId = useMemo(() => Number(params.id), [params.id]);

  const [camera, setCamera] = useState<Camera | null>(null);
  const [status, setStatus] = useState<CameraStatus | null>(null);
  const [streamInfo, setStreamInfo] = useState<CameraStreamInfo | null>(null);
  const [snapshots, setSnapshots] = useState<Snapshot[]>([]);
  const [events, setEvents] = useState<ActivityEvent[]>([]);
  const [loading, setLoading] = useState(true);
  const [snapshotLoading, setSnapshotLoading] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadCameraData = useCallback(
    async (initialLoad = false) => {
      if (!Number.isFinite(cameraId)) {
        setError("Invalid camera id.");
        setLoading(false);
        return;
      }

      if (initialLoad) {
        setLoading(true);
      } else {
        setRefreshing(true);
      }
      setError(null);

      try {
        const [cameraData, statusData, streamData, snapshotsData, cameraEvents] = await Promise.all([
          getCamera(cameraId),
          getCameraStatus(cameraId),
          getCameraStreamInfo(cameraId),
          getSnapshots(cameraId),
          getRecentEvents({ cameraId, limit: 20 })
        ]);

        setCamera(cameraData);
        setStatus(statusData);
        setStreamInfo(streamData);
        setSnapshots(snapshotsData);
        setEvents(cameraEvents);
      } catch (err) {
        if (err instanceof ApiError && err.status === 401) {
          clearAuthToken();
          router.replace("/login");
          return;
        }
        setError(err instanceof Error ? err.message : "Failed to load camera.");
      } finally {
        if (initialLoad) {
          setLoading(false);
        } else {
          setRefreshing(false);
        }
      }
    },
    [cameraId, router]
  );

  useEffect(() => {
    void loadCameraData(true);
  }, [loadCameraData]);

  async function handlePTZ(action: PTZAction): Promise<Pick<PTZResponse, "accepted" | "message">> {
    try {
      const response = await sendPTZ(cameraId, action);
      // Only the activity list changes. A full reload would also check the camera status again.
      getRecentEvents({ cameraId, limit: 20 }).then(setEvents, () => undefined);
      return response;
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        clearAuthToken();
        router.replace("/login");
        return { accepted: false, message: "Session expired. Please log in again." };
      }
      throw err;
    }
  }

  async function handleTakeSnapshot(): Promise<void> {
    if (!camera) {
      return;
    }

    setSnapshotLoading(true);
    try {
      await createSnapshot(camera.id);
      const [refreshedSnapshots, cameraEvents] = await Promise.all([
        getSnapshots(camera.id),
        getRecentEvents({ cameraId: camera.id, limit: 20 })
      ]);
      setSnapshots(refreshedSnapshots);
      setEvents(cameraEvents);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        clearAuthToken();
        router.replace("/login");
        return;
      }
      setError(err instanceof Error ? err.message : "Failed to take snapshot.");
    } finally {
      setSnapshotLoading(false);
    }
  }

  const ptzConfigured = Boolean(camera?.has_onvif_credentials && camera.onvif_host);

  return (
    <>
      <AppHeader
        title="Home Camera Monitor"
        subtitle={camera ? `${camera.name} • ${camera.room}` : `Camera #${params.id}`}
        actions={
          <>
            <button
              className="button secondary"
              onClick={() => void loadCameraData()}
              disabled={loading || refreshing || snapshotLoading}
            >
              {refreshing ? "Refreshing..." : "Refresh"}
            </button>
            <Link className="button secondary" href={`/cameras/${params.id}/edit`}>
              Edit
            </Link>
            <Link className="button secondary" href="/dashboard">
              Back
            </Link>
          </>
        }
      />

      <main className="page">
        <div className="container monitor-main">
          {loading ? <p className="note">Loading camera...</p> : null}
          {error ? <p className="error-banner" role="alert">{error}</p> : null}

          {camera ? (
            <>
              <section className="monitor-grid">
                <article className="panel soft stream-panel">
                  <div className="row stream-panel-head">
                    <div className="page-intro">
                      <p className="eyebrow">Live Monitoring</p>
                      <h2 className="title">{camera.name}</h2>
                      <p className="subtitle">{camera.room}</p>
                    </div>
                    <div className="stream-status-column">
                      <StatusBadge status={status?.status || "unknown"} />
                      <SourceBadge sourceType={streamInfo?.source_type || camera.source_type} />
                    </div>
                  </div>

                  <StreamPlayer streamInfo={streamInfo} />
                </article>

                <div className="stack">
                  <article className="panel flat stack">
                    <h3 className="panel-title">Camera Status</h3>
                    <div className="kv-grid">
                      <div className="kv-item">
                        <span className="kv-key">Current Status</span>
                        <span className="kv-value">{status?.status || "unknown"}</span>
                      </div>
                      <div className="kv-item">
                        <span className="kv-key">Last Checked</span>
                        <span className="kv-value">
                          {status ? new Date(status.last_checked_at).toLocaleString() : "-"}
                        </span>
                      </div>
                      <div className="kv-item">
                        <span className="kv-key">Health Detail</span>
                        <span className="kv-value">{status?.details || "No extra details"}</span>
                      </div>
                      <div className="kv-item">
                        <span className="kv-key">Source Type</span>
                        <span className="kv-value">{(streamInfo?.source_type || camera.source_type || "unknown").toUpperCase()}</span>
                      </div>
                      <div className="kv-item">
                        <span className="kv-key">PTZ Configured</span>
                        <span className="kv-value">{ptzConfigured ? "Yes" : "No"}</span>
                      </div>
                    </div>
                  </article>

                  <article className="panel flat stack">
                    <h3 className="panel-title">PTZ Controls</h3>
                    <p className="form-section-description">
                      Each press moves the camera a small step. The picture follows with a short delay.
                    </p>
                    <PTZControls
                      enabled={ptzConfigured}
                      settingsHref={`/cameras/${camera.id}/edit`}
                      onAction={handlePTZ}
                    />
                  </article>
                </div>
              </section>

              <section className="monitor-bottom-grid">
                <article className="panel stack">
                  <SnapshotList snapshots={snapshots} loading={snapshotLoading} onTakeSnapshot={handleTakeSnapshot} />
                </article>

                <ActivityFeed
                  events={events}
                  title="Camera Activity"
                  emptyText="No activity recorded for this camera yet."
                />
              </section>
            </>
          ) : null}
        </div>
      </main>
    </>
  );
}
