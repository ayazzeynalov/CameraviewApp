"use client";

import { FormEvent, useEffect, useState } from "react";
import { useRouter } from "next/navigation";

import { ApiError, createCamera, deleteCamera, getCamera, updateCamera } from "@/lib/api";

type CameraFormProps = {
  mode: "create" | "edit";
  cameraId?: number;
};

type FormState = {
  name: string;
  room: string;
  rtsp_url: string;
  onvif_host: string;
  onvif_port: string;
  onvif_username: string;
  onvif_password: string;
  is_active: boolean;
  motion_detection: boolean;
};

const EMPTY_FORM: FormState = {
  name: "",
  room: "",
  rtsp_url: "",
  onvif_host: "",
  onvif_port: "",
  onvif_username: "",
  onvif_password: "",
  is_active: true,
  motion_detection: false
};

export default function CameraForm({ mode, cameraId }: CameraFormProps) {
  const router = useRouter();
  const [form, setForm] = useState<FormState>(EMPTY_FORM);
  const [loading, setLoading] = useState(mode === "edit");
  const [saving, setSaving] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (mode !== "edit" || cameraId === undefined) {
      return;
    }

    const targetCameraId = cameraId;
    let ignore = false;

    async function loadCamera(): Promise<void> {
      try {
        setLoading(true);
        const camera = await getCamera(targetCameraId);
        if (ignore) {
          return;
        }

        setForm({
          name: camera.name,
          room: camera.room,
          rtsp_url: "",
          onvif_host: camera.onvif_host || "",
          onvif_port: camera.onvif_port ? String(camera.onvif_port) : "",
          onvif_username: "",
          onvif_password: "",
          is_active: camera.is_active,
          motion_detection: camera.motion_detection
        });
      } catch (err) {
        if (err instanceof ApiError && err.status === 401) {
          router.replace("/login");
          return;
        }

        setError(err instanceof Error ? err.message : "Failed to load camera.");
      } finally {
        setLoading(false);
      }
    }

    void loadCamera();

    return () => {
      ignore = true;
    };
  }, [cameraId, mode, router]);

  function updateField<Key extends keyof FormState>(key: Key, value: FormState[Key]): void {
    setForm((prev) => ({ ...prev, [key]: value }));
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault();
    setSaving(true);
    setError(null);

    const name = form.name.trim();
    const room = form.room.trim();
    const sourceUrl = form.rtsp_url.trim();

    if (!name || !room) {
      setError("Camera name and room are required.");
      setSaving(false);
      return;
    }

    if (mode === "create" && !sourceUrl) {
      setError("Camera source URL is required for a new camera.");
      setSaving(false);
      return;
    }

    const parsedOnvifPort = form.onvif_port.trim() ? Number(form.onvif_port.trim()) : null;
    if (
      parsedOnvifPort !== null &&
      (!Number.isInteger(parsedOnvifPort) || parsedOnvifPort < 1 || parsedOnvifPort > 65535)
    ) {
      setError("ONVIF port must be a valid integer between 1 and 65535.");
      setSaving(false);
      return;
    }

    try {
      if (mode === "create") {
        const created = await createCamera({
          name,
          room,
          rtsp_url: sourceUrl,
          onvif_host: form.onvif_host.trim() || null,
          onvif_port: parsedOnvifPort,
          onvif_username: form.onvif_username.trim() || null,
          onvif_password: form.onvif_password.trim() || null,
          is_active: form.is_active,
          motion_detection: form.motion_detection
        });
        router.push(`/cameras/${created.id}`);
        return;
      }

      if (cameraId === undefined) {
        throw new Error("Missing camera id for edit mode.");
      }

      const payload: {
        name: string;
        room: string;
        onvif_host: string | null;
        onvif_port: number | null;
        is_active: boolean;
        motion_detection: boolean;
        rtsp_url?: string;
        onvif_username?: string | null;
        onvif_password?: string | null;
      } = {
        name,
        room,
        onvif_host: form.onvif_host.trim() || null,
        onvif_port: parsedOnvifPort,
        is_active: form.is_active,
        motion_detection: form.motion_detection
      };

      if (sourceUrl) {
        payload.rtsp_url = sourceUrl;
      }

      if (form.onvif_username.trim()) {
        payload.onvif_username = form.onvif_username.trim();
      }

      if (form.onvif_password.trim()) {
        payload.onvif_password = form.onvif_password.trim();
      }

      await updateCamera(cameraId, payload);
      router.push(`/cameras/${cameraId}`);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        router.replace("/login");
        return;
      }

      setError(err instanceof Error ? err.message : "Failed to save camera.");
    } finally {
      setSaving(false);
    }
  }

  async function handleDelete(): Promise<void> {
    if (cameraId === undefined) {
      return;
    }

    const confirmed = window.confirm(
      `Delete camera "${form.name || `#${cameraId}`}"?\n\nThis removes it from your dashboard.`
    );
    if (!confirmed) {
      return;
    }

    setDeleting(true);
    setError(null);

    try {
      await deleteCamera(cameraId);
      router.replace("/dashboard");
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        router.replace("/login");
        return;
      }
      setError(err instanceof Error ? err.message : "Delete failed.");
    } finally {
      setDeleting(false);
    }
  }

  if (loading) {
    return (
      <section className="panel soft">
        <p className="note">Loading camera settings...</p>
      </section>
    );
  }

  return (
    <form className="panel soft camera-form" onSubmit={handleSubmit}>
      <section className="form-section">
        <h2 className="panel-title">{mode === "create" ? "Add New Camera" : "Edit Camera"}</h2>
        <p className="subtitle">
          {mode === "create"
            ? "Add your camera source URL and optional ONVIF details for PTZ."
            : "Update this camera configuration. Existing sensitive credentials are never shown."}
        </p>
      </section>

      <section className="form-section">
        <h3 className="form-section-title">Basic Information</h3>
        <div className="field-grid">
          <div className="field">
            <label htmlFor="camera-name">Camera Name</label>
            <input
              id="camera-name"
              className="input"
              value={form.name}
              onChange={(event) => updateField("name", event.target.value)}
              placeholder="Front Door"
              maxLength={120}
              required
            />
          </div>

          <div className="field">
            <label htmlFor="camera-room">Room / Area</label>
            <input
              id="camera-room"
              className="input"
              value={form.room}
              onChange={(event) => updateField("room", event.target.value)}
              placeholder="Entrance"
              maxLength={120}
              required
            />
          </div>
        </div>
      </section>

      <section className="form-section">
        <h3 className="form-section-title">Stream Source</h3>
        <div className="field">
          <label htmlFor="camera-rtsp">Source URL</label>
          <input
            id="camera-rtsp"
            className="input"
            value={form.rtsp_url}
            onChange={(event) => updateField("rtsp_url", event.target.value)}
            placeholder={
              mode === "edit"
                ? "Leave blank to keep current source URL"
                : "rtsp://camera-host:554/stream or https://example.com/live/index.m3u8"
            }
            required={mode === "create"}
            autoComplete="off"
          />
          <p className="field-hint">
            Supports local RTSP and direct HLS `.m3u8` URLs.
            {mode === "edit" ? " Leave blank to keep the existing source." : ""}
          </p>
        </div>
      </section>

      <section className="form-section">
        <details className="advanced-block">
          <summary>Advanced ONVIF Settings (Optional)</summary>
          <div className="advanced-content">
            <p className="form-section-description">
              Configure these only when PTZ controls are needed.
            </p>

            <div className="field-grid">
              <div className="field">
                <label htmlFor="camera-onvif-host">ONVIF Host</label>
                <input
                  id="camera-onvif-host"
                  className="input"
                  value={form.onvif_host}
                  onChange={(event) => updateField("onvif_host", event.target.value)}
                  placeholder="192.168.1.120"
                  maxLength={255}
                  autoComplete="off"
                />
              </div>

              <div className="field">
                <label htmlFor="camera-onvif-port">ONVIF Port</label>
                <input
                  id="camera-onvif-port"
                  className="input"
                  type="number"
                  min={1}
                  max={65535}
                  value={form.onvif_port}
                  onChange={(event) => updateField("onvif_port", event.target.value)}
                  // In a closed section, the browser could not show what is wrong.
                  onInvalid={(event) => event.currentTarget.closest("details")?.setAttribute("open", "")}
                  placeholder="80"
                />
              </div>
            </div>

            <div className="field-grid">
              <div className="field">
                <label htmlFor="camera-onvif-user">ONVIF Username</label>
                <input
                  id="camera-onvif-user"
                  className="input"
                  value={form.onvif_username}
                  onChange={(event) => updateField("onvif_username", event.target.value)}
                  placeholder={mode === "edit" ? "Leave blank to keep current username" : "camera-user"}
                  maxLength={120}
                  autoComplete="off"
                />
              </div>

              <div className="field">
                <label htmlFor="camera-onvif-password">ONVIF Password</label>
                <input
                  id="camera-onvif-password"
                  className="input"
                  type="password"
                  value={form.onvif_password}
                  onChange={(event) => updateField("onvif_password", event.target.value)}
                  placeholder={mode === "edit" ? "Leave blank to keep current password" : "Enter password"}
                  maxLength={255}
                  autoComplete="new-password"
                />
              </div>
            </div>
          </div>
        </details>
      </section>

      <label className="checkbox-row">
        <input
          type="checkbox"
          checked={form.is_active}
          onChange={(event) => updateField("is_active", event.target.checked)}
        />
        <span>Camera is active and included in health checks.</span>
      </label>

      <label className="checkbox-row">
        <input
          type="checkbox"
          checked={form.motion_detection}
          onChange={(event) => updateField("motion_detection", event.target.checked)}
        />
        <span>
          Detect motion
          <small>Takes a snapshot when something moves. The camera then streams all the time.</small>
        </span>
      </label>

      {error ? <p className="error-banner" role="alert">{error}</p> : null}

      <div className="form-actions">
        <p className="note">{mode === "create" ? "You can edit this later." : "Changes apply immediately after save."}</p>

        <div className="form-actions-primary">
          {mode === "edit" ? (
            <button className="button danger" type="button" onClick={handleDelete} disabled={saving || deleting}>
              {deleting ? "Deleting..." : "Delete Camera"}
            </button>
          ) : null}
          <button className="button" type="submit" disabled={saving || deleting}>
            {saving ? "Saving..." : mode === "create" ? "Add Camera" : "Save Changes"}
          </button>
        </div>
      </div>
    </form>
  );
}
