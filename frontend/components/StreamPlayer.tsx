"use client";

import type Hls from "hls.js";
import { useEffect, useRef, useState } from "react";

import type { CameraStreamInfo } from "@/lib/types";

type StreamPlayerProps = {
  streamInfo: CameraStreamInfo | null;
};

type PlayerState = "connecting" | "live" | "waiting";

const RETRY_DELAY_MS = 5000;
const MAX_DELAY_SECONDS = 2;

const STATE_LABELS: Record<PlayerState, string> = {
  connecting: "Connecting",
  live: "Live",
  waiting: "No signal"
};

export default function StreamPlayer({ streamInfo }: StreamPlayerProps) {
  const videoRef = useRef<HTMLVideoElement>(null);
  const [state, setState] = useState<PlayerState>("connecting");
  const hlsUrl = streamInfo?.hls_url || "";

  useEffect(() => {
    const video = videoRef.current;
    if (!video || !hlsUrl) {
      return;
    }

    let player: Hls | null = null;
    let retryTimer: ReturnType<typeof setTimeout> | undefined;
    let closed = false;

    async function connect(target: HTMLVideoElement) {
      // Loaded only on pages with a player, because the library is large.
      const { default: HlsPlayer } = await import("hls.js");
      if (closed) {
        return;
      }

      // Safari on iPhone has no support for hls.js, but plays the stream by itself.
      if (!HlsPlayer.isSupported()) {
        target.src = hlsUrl;
        return;
      }

      player = new HlsPlayer({ liveDurationInfinity: true, backBufferLength: 30 });
      player.on(HlsPlayer.Events.ERROR, (_event, data) => {
        if (data.fatal) {
          retryLater();
        }
      });
      player.loadSource(hlsUrl);
      player.attachMedia(target);
    }

    // A camera that was switched off comes back without reloading the page.
    function retryLater() {
      if (closed || !video) {
        return;
      }
      setState("waiting");
      player?.destroy();
      player = null;
      clearTimeout(retryTimer);
      retryTimer = setTimeout(() => void connect(video), RETRY_DELAY_MS);
    }

    const onPlaying = () => {
      setState("live");
      // After a break, the picture would stay late for good. Skip what was missed.
      const newest = player?.liveSyncPosition;
      if (newest && newest - video.currentTime > MAX_DELAY_SECONDS) {
        video.currentTime = newest;
      }
    };
    const onNativeError = () => {
      if (!player) {
        retryLater();
      }
    };

    setState("connecting");
    video.addEventListener("playing", onPlaying);
    video.addEventListener("error", onNativeError);
    void connect(video);

    return () => {
      closed = true;
      clearTimeout(retryTimer);
      video.removeEventListener("playing", onPlaying);
      video.removeEventListener("error", onNativeError);
      player?.destroy();
      video.removeAttribute("src");
    };
  }, [hlsUrl]);

  if (!streamInfo) {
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
      {hlsUrl ? (
        <span className={`stream-state ${state}`} role="status">
          <span className="status-dot" />
          {STATE_LABELS[state]}
        </span>
      ) : null}

      <div className="stream-frame">
        {hlsUrl ? (
          <>
            <video ref={videoRef} className="video" controls autoPlay muted playsInline />
            {state !== "live" ? (
              <p className="stream-overlay">
                {state === "connecting"
                  ? "Connecting to the camera..."
                  : "The camera sends no picture right now. Trying again every few seconds."}
              </p>
            ) : null}
          </>
        ) : (
          <div className="stream-placeholder">
            <p className="subtitle">Unsupported source URL format.</p>
            <p className="note">Use RTSP or HLS (.m3u8) URLs.</p>
          </div>
        )}
      </div>
    </div>
  );
}
