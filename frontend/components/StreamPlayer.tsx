"use client";

import { useMemo } from "react";

import SourceBadge from "@/components/SourceBadge";
import type { CameraStreamInfo } from "@/lib/types";

type StreamPlayerProps = {
  streamInfo: CameraStreamInfo | null;
};

function resolveUrl(url: string): string {
  if (url.startsWith("http://") || url.startsWith("https://")) {
    return url;
  }

  if (typeof window !== "undefined") {
    return `${window.location.origin}${url}`;
  }

  return url;
}

export default function StreamPlayer({ streamInfo }: StreamPlayerProps) {
  const hlsUrl = useMemo(() => (streamInfo ? resolveUrl(streamInfo.hls_url) : ""), [streamInfo]);
  const sourceType = streamInfo?.source_type || "unknown";
  const unsupported = sourceType === "unknown";

  if (!streamInfo || !hlsUrl) {
    return (
      <div className="stream-player">
        <div className="stream-frame">
          <div className="stream-placeholder">
            <p className="subtitle">Stream metadata is not available yet.</p>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="stream-player">
      <div className="stream-meta-row">
        <SourceBadge sourceType={sourceType} />
        <p className="note">Path: <code>{streamInfo.stream_path}</code></p>
      </div>

      <div className="stream-frame">
        {unsupported ? (
          <div className="stream-placeholder">
            <p className="subtitle">Unsupported source URL format.</p>
            <p className="note">Use RTSP or direct HLS (.m3u8) URLs.</p>
          </div>
        ) : (
          <video className="video" controls autoPlay muted playsInline src={hlsUrl} />
        )}
      </div>

      <div className="stream-footer">
        <p className="note">
          {sourceType === "hls"
            ? "Direct HLS source. Safari can play natively; Chrome/Firefox may require HLS.js for full compatibility."
            : "RTSP source routed through MediaMTX HLS output. Safari can play natively; Chrome/Firefox may require HLS.js."}
        </p>
        <a className="button secondary sm" href={hlsUrl} target="_blank" rel="noreferrer">
          Open Stream URL
        </a>
      </div>
    </div>
  );
}
