export type User = {
  id: number;
  username: string;
  created_at: string;
};

export type LoginPayload = {
  username: string;
  password: string;
  stay_signed_in?: boolean;
};

export type CameraStatus = {
  camera_id: number;
  status: "online" | "offline" | "unknown" | "inactive" | "error" | string;
  last_checked_at: string;
  details: string | null;
};

export type Camera = {
  id: number;
  name: string;
  room: string;
  rtsp_url: string;
  onvif_host: string | null;
  onvif_port: number | null;
  has_onvif_credentials: boolean;
  source_type?: "rtsp" | "hls" | "unknown" | "demo" | string;
  latest_status?: CameraStatus | null;
  latest_snapshot?: { file_url: string; trigger: string; created_at: string } | null;
  is_active: boolean;
  motion_detection: boolean;
  created_at: string;
};

export type CameraCreatePayload = {
  name: string;
  room: string;
  rtsp_url: string;
  onvif_host?: string | null;
  onvif_port?: number | null;
  onvif_username?: string | null;
  onvif_password?: string | null;
  is_active: boolean;
  motion_detection: boolean;
};

export type CameraUpdatePayload = Partial<CameraCreatePayload>;

export type CameraStreamInfo = {
  camera_id: number;
  stream_path: string;
  hls_url: string;
  source_type?: "rtsp" | "hls" | "unknown" | string;
  webrtc_url: string | null;
};

export type Snapshot = {
  id: number;
  camera_id: number;
  file_path: string;
  trigger: "manual" | "motion" | string;
  file_url?: string | null;
  preview_url?: string | null;
  created_at: string;
};

export type ActivityEvent = {
  id: number;
  camera_id: number | null;
  camera_name?: string | null;
  user_id: number | null;
  event_type: string;
  severity: "info" | "warning" | "error" | string;
  message: string;
  details: string | null;
  created_at: string;
};

export type PTZAction = "up" | "down" | "left" | "right" | "zoom-in" | "zoom-out";

export type PTZResponse = {
  camera_id: number;
  action: string;
  accepted: boolean;
  message: string;
};
