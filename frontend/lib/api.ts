import type {
  ActivityEvent,
  Camera,
  CameraCreatePayload,
  CameraStatus,
  CameraStreamInfo,
  CameraUpdatePayload,
  LoginPayload,
  PTZAction,
  PTZResponse,
  Snapshot,
  User
} from "@/lib/types";

const FIELD_LABELS: Record<string, string> = {
  name: "Camera name",
  room: "Room",
  rtsp_url: "Source URL",
  onvif_host: "ONVIF host",
  onvif_port: "ONVIF port",
  onvif_username: "ONVIF username",
  onvif_password: "ONVIF password",
  username: "Username",
  password: "Password"
};

const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL || "/api";

export class ApiError extends Error {
  status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

function normalizePath(path: string): string {
  if (path.startsWith("http://") || path.startsWith("https://")) {
    return path;
  }

  const baseUrl = API_BASE_URL.endsWith("/") ? API_BASE_URL.slice(0, -1) : API_BASE_URL;
  const normalized = path.startsWith("/") ? path : `/${path}`;
  return `${baseUrl}${normalized}`;
}

async function parseResponse<T>(response: Response): Promise<T> {
  if (response.status === 204) {
    return undefined as T;
  }

  const contentType = response.headers.get("content-type") || "";
  if (contentType.includes("application/json")) {
    return (await response.json()) as T;
  }

  return (await response.text()) as T;
}

// Invalid input is answered with a list that names the fields.
type ErrorBody = {
  detail?: string | { loc: (string | number)[]; msg: string }[];
};

function describeError({ detail }: ErrorBody): string | undefined {
  if (!Array.isArray(detail)) {
    return detail;
  }
  return detail.map(({ loc, msg }) => `${FIELD_LABELS[loc[loc.length - 1]] || "Input"}: ${msg}`).join(". ");
}

type RequestOptions = Omit<RequestInit, "body"> & {
  body?: unknown;
};

export async function apiRequest<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const headers = new Headers(options.headers);

  let body: BodyInit | undefined;
  if (options.body !== undefined && options.body !== null) {
    headers.set("Content-Type", "application/json");
    body = JSON.stringify(options.body);
  }

  // The login is in an HttpOnly cookie. The browser sends it, and no script can read it.
  const response = await fetch(normalizePath(path), {
    ...options,
    headers,
    body,
    credentials: "include",
    cache: "no-store"
  });

  const parsed = await parseResponse<ErrorBody | string | T>(response);

  if (!response.ok) {
    const message = typeof parsed === "string" ? parsed : describeError(parsed as ErrorBody);
    throw new ApiError(message || `Request failed (${response.status})`, response.status);
  }

  return parsed as T;
}

export function login(payload: LoginPayload): Promise<void> {
  return apiRequest<void>("/auth/login", {
    method: "POST",
    body: { ...payload, cookie_only: true }
  });
}

export async function logout(): Promise<void> {
  try {
    await apiRequest<void>("/auth/logout", { method: "POST" });
  } catch (err) {
    // The session was already over.
    if (!(err instanceof ApiError && err.status === 401)) {
      throw err;
    }
  }
}

export function getMe(): Promise<User> {
  return apiRequest<User>("/auth/me");
}

export function listCameras(): Promise<Camera[]> {
  return apiRequest<Camera[]>("/cameras");
}

export function createCamera(payload: CameraCreatePayload): Promise<Camera> {
  return apiRequest<Camera>("/cameras", {
    method: "POST",
    body: payload
  });
}

export function getCamera(cameraId: number): Promise<Camera> {
  return apiRequest<Camera>(`/cameras/${cameraId}`);
}

export function updateCamera(cameraId: number, payload: CameraUpdatePayload): Promise<Camera> {
  return apiRequest<Camera>(`/cameras/${cameraId}`, {
    method: "PUT",
    body: payload
  });
}

export function deleteCamera(cameraId: number): Promise<void> {
  return apiRequest<void>(`/cameras/${cameraId}`, {
    method: "DELETE"
  });
}

export function getCameraStatus(cameraId: number): Promise<CameraStatus> {
  return apiRequest<CameraStatus>(`/cameras/${cameraId}/status`);
}

export function getCameraStreamInfo(cameraId: number): Promise<CameraStreamInfo> {
  return apiRequest<CameraStreamInfo>(`/cameras/${cameraId}/stream-info`);
}

export function createSnapshot(cameraId: number): Promise<Snapshot> {
  return apiRequest<Snapshot>(`/cameras/${cameraId}/snapshot`, {
    method: "POST"
  });
}

export function getSnapshots(cameraId: number): Promise<Snapshot[]> {
  return apiRequest<Snapshot[]>(`/cameras/${cameraId}/snapshots`);
}

export function getRecentEvents(params: { cameraId?: number; limit?: number } = {}): Promise<ActivityEvent[]> {
  const query = new URLSearchParams();
  if (params.limit !== undefined) {
    query.set("limit", String(params.limit));
  }
  if (params.cameraId !== undefined) {
    query.set("camera_id", String(params.cameraId));
  }

  const queryPart = query.toString();
  const path = queryPart ? `/events/recent?${queryPart}` : "/events/recent";
  return apiRequest<ActivityEvent[]>(path);
}

export function sendPTZ(cameraId: number, action: PTZAction): Promise<PTZResponse> {
  return apiRequest<PTZResponse>(`/cameras/${cameraId}/ptz/${action}`, {
    method: "POST"
  });
}
