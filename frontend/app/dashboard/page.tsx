"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useState } from "react";

import ActivityFeed from "@/components/ActivityFeed";
import AppHeader from "@/components/AppHeader";
import CameraCard from "@/components/CameraCard";
import { ApiError, getCameraStatus, getRecentEvents, listCameras } from "@/lib/api";
import { clearAuthToken } from "@/lib/auth";
import type { ActivityEvent, Camera, CameraStatus } from "@/lib/types";

type StatusFilter = "all" | "online" | "offline" | "inactive" | "error" | "unknown";
type SourceFilter = "all" | "rtsp" | "hls" | "unknown";
type SortOption = "name-asc" | "name-desc" | "room-asc" | "newest";

function normalizeStatus(status?: string): StatusFilter {
  const normalized = (status || "unknown").toLowerCase();
  if (["online", "offline", "inactive", "error", "unknown"].includes(normalized)) {
    return normalized as StatusFilter;
  }
  return "unknown";
}

function normalizeSource(sourceType?: string): SourceFilter {
  const normalized = (sourceType || "unknown").toLowerCase();
  if (normalized === "rtsp" || normalized === "hls") {
    return normalized;
  }
  return "unknown";
}

export default function DashboardPage() {
  const router = useRouter();
  const [cameras, setCameras] = useState<Camera[]>([]);
  const [statusByCameraId, setStatusByCameraId] = useState<Record<number, CameraStatus>>({});
  const [events, setEvents] = useState<ActivityEvent[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [lastUpdatedAt, setLastUpdatedAt] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const [searchText, setSearchText] = useState("");
  const [statusFilter, setStatusFilter] = useState<StatusFilter>("all");
  const [sourceFilter, setSourceFilter] = useState<SourceFilter>("all");
  const [sortBy, setSortBy] = useState<SortOption>("name-asc");

  const loadDashboard = useCallback(
    async (initialLoad = false) => {
      if (initialLoad) {
        setLoading(true);
      } else {
        setRefreshing(true);
      }
      setError(null);

      try {
        const [cameraList, recentEvents] = await Promise.all([listCameras(), getRecentEvents({ limit: 16 })]);
        setCameras(cameraList);
        setEvents(recentEvents);

        const statusEntries: Array<readonly [number, CameraStatus]> = cameraList
          .filter((camera): camera is Camera & { latest_status: CameraStatus } => Boolean(camera.latest_status))
          .map((camera) => [camera.id, camera.latest_status] as const);

        const missingStatusCameras = cameraList.filter((camera) => !camera.latest_status);
        if (missingStatusCameras.length > 0) {
          const fetchedEntries = await Promise.all(
            missingStatusCameras.map(async (camera) => {
              try {
                const status = await getCameraStatus(camera.id);
                return [camera.id, status] as const;
              } catch {
                return [
                  camera.id,
                  {
                    camera_id: camera.id,
                    status: "unknown",
                    last_checked_at: new Date().toISOString(),
                    details: "Status check failed"
                  }
                ] as const;
              }
            })
          );
          statusEntries.push(...fetchedEntries);
        }

        setStatusByCameraId(Object.fromEntries(statusEntries));
        setLastUpdatedAt(new Date().toISOString());
      } catch (err) {
        if (err instanceof ApiError && err.status === 401) {
          clearAuthToken();
          router.replace("/login");
          return;
        }

        setError(err instanceof Error ? err.message : "Failed to load dashboard.");
      } finally {
        if (initialLoad) {
          setLoading(false);
        } else {
          setRefreshing(false);
        }
      }
    },
    [router]
  );

  useEffect(() => {
    void loadDashboard(true);
  }, [loadDashboard]);

  const summary = useMemo(() => {
    let online = 0;
    let offline = 0;
    let inactive = 0;
    let errorCount = 0;
    let rtsp = 0;
    let hls = 0;

    for (const camera of cameras) {
      const status = normalizeStatus(statusByCameraId[camera.id]?.status || camera.latest_status?.status);
      const source = normalizeSource(camera.source_type);

      if (status === "online") {
        online += 1;
      } else if (status === "offline") {
        offline += 1;
      } else if (status === "inactive") {
        inactive += 1;
      } else if (status === "error") {
        errorCount += 1;
      }

      if (source === "rtsp") {
        rtsp += 1;
      } else if (source === "hls") {
        hls += 1;
      }
    }

    return {
      total: cameras.length,
      online,
      offline,
      inactive,
      error: errorCount,
      rtsp,
      hls
    };
  }, [cameras, statusByCameraId]);

  const visibleCameras = useMemo(() => {
    const search = searchText.trim().toLowerCase();

    const filtered = cameras.filter((camera) => {
      const status = normalizeStatus(statusByCameraId[camera.id]?.status || camera.latest_status?.status);
      const source = normalizeSource(camera.source_type);

      const matchesSearch =
        search.length === 0 ||
        camera.name.toLowerCase().includes(search) ||
        camera.room.toLowerCase().includes(search);
      const matchesStatus = statusFilter === "all" || status === statusFilter;
      const matchesSource = sourceFilter === "all" || source === sourceFilter;

      return matchesSearch && matchesStatus && matchesSource;
    });

    const sorted = [...filtered].sort((a, b) => {
      if (sortBy === "name-asc") {
        return a.name.localeCompare(b.name);
      }
      if (sortBy === "name-desc") {
        return b.name.localeCompare(a.name);
      }
      if (sortBy === "room-asc") {
        return a.room.localeCompare(b.room);
      }
      return new Date(b.created_at).getTime() - new Date(a.created_at).getTime();
    });

    return sorted;
  }, [cameras, searchText, sortBy, sourceFilter, statusByCameraId, statusFilter]);

  return (
    <>
      <AppHeader
        title="Home Camera Monitor"
        subtitle="Dashboard"
        actions={
          <>
            <button className="button secondary" onClick={() => void loadDashboard()} disabled={loading || refreshing}>
              {refreshing ? "Refreshing..." : "Refresh"}
            </button>
            <Link className="button" href="/cameras/new">
              Add Camera
            </Link>
          </>
        }
      />

      <main className="page">
        <div className="container stack">
          <section className="panel soft dashboard-hero">
            <div className="row">
              <div className="page-intro">
                <p className="eyebrow">Overview</p>
                <h2 className="title">Camera Health Overview</h2>
                <p className="subtitle">
                  Monitor feed availability, quickly open camera consoles, and track recent system activity.
                </p>
                {lastUpdatedAt ? (
                  <p className="note dashboard-last-updated">Last updated: {new Date(lastUpdatedAt).toLocaleString()}</p>
                ) : null}
              </div>
            </div>

            <div className="stats-grid">
              <div className="stat-card total">
                <p className="stat-label">Total Cameras</p>
                <p className="stat-value">{summary.total}</p>
              </div>
              <div className="stat-card online">
                <p className="stat-label">Online</p>
                <p className="stat-value">{summary.online}</p>
              </div>
              <div className="stat-card offline">
                <p className="stat-label">Offline</p>
                <p className="stat-value">{summary.offline}</p>
              </div>
              <div className="stat-card inactive">
                <p className="stat-label">Inactive / Error</p>
                <p className="stat-value">{summary.inactive + summary.error}</p>
              </div>
            </div>

            <div className="stats-grid compact">
              <div className="stat-mini">RTSP Sources: {summary.rtsp}</div>
              <div className="stat-mini">HLS Sources: {summary.hls}</div>
            </div>
          </section>

          {error ? <p className="error-banner" role="alert">{error}</p> : null}

          <section className="panel filters-panel">
            <div className="field">
              <label htmlFor="camera-search">Search cameras</label>
              <input
                id="camera-search"
                className="input"
                value={searchText}
                onChange={(event) => setSearchText(event.target.value)}
                placeholder="Search by camera name or room"
              />
            </div>

            <div className="filters-grid">
              <div className="field">
                <label htmlFor="status-filter">Status</label>
                <select
                  id="status-filter"
                  className="select"
                  value={statusFilter}
                  onChange={(event) => setStatusFilter(event.target.value as StatusFilter)}
                >
                  <option value="all">All</option>
                  <option value="online">Online</option>
                  <option value="offline">Offline</option>
                  <option value="inactive">Inactive</option>
                  <option value="error">Error</option>
                  <option value="unknown">Unknown</option>
                </select>
              </div>

              <div className="field">
                <label htmlFor="source-filter">Source Type</label>
                <select
                  id="source-filter"
                  className="select"
                  value={sourceFilter}
                  onChange={(event) => setSourceFilter(event.target.value as SourceFilter)}
                >
                  <option value="all">All</option>
                  <option value="rtsp">RTSP</option>
                  <option value="hls">HLS</option>
                  <option value="unknown">Unknown</option>
                </select>
              </div>

              <div className="field">
                <label htmlFor="sort-by">Sort</label>
                <select
                  id="sort-by"
                  className="select"
                  value={sortBy}
                  onChange={(event) => setSortBy(event.target.value as SortOption)}
                >
                  <option value="name-asc">Name (A-Z)</option>
                  <option value="name-desc">Name (Z-A)</option>
                  <option value="room-asc">Room</option>
                  <option value="newest">Recently Added</option>
                </select>
              </div>
            </div>
          </section>

          {loading ? (
            <section className="loading-grid" aria-label="Loading cameras">
              {Array.from({ length: 4 }).map((_, index) => (
                <div key={index} className="loading-card" />
              ))}
            </section>
          ) : null}

          {!loading && !error ? (
            <section className="dashboard-content-grid">
              <div className="stack">
                {visibleCameras.length === 0 ? (
                  <section className="panel soft empty-state">
                    <h3 className="title">No cameras match your filters</h3>
                    <p className="subtitle">Try clearing filters or add a new camera to start monitoring.</p>
                    <div className="form-actions-primary">
                      <button
                        className="button secondary"
                        onClick={() => {
                          setSearchText("");
                          setStatusFilter("all");
                          setSourceFilter("all");
                        }}
                      >
                        Clear Filters
                      </button>
                      <Link className="button" href="/cameras/new">
                        Add Camera
                      </Link>
                    </div>
                  </section>
                ) : null}

                <div className="grid cards">
                  {visibleCameras.map((camera) => (
                    <CameraCard key={camera.id} camera={camera} status={statusByCameraId[camera.id]} />
                  ))}
                </div>
              </div>

              <aside>
                <ActivityFeed events={events} title="Recent Activity" emptyText="No recent activity yet." />
              </aside>
            </section>
          ) : null}
        </div>
      </main>
    </>
  );
}
