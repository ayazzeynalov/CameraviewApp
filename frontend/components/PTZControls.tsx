"use client";

import Link from "next/link";
import { useRef, useState } from "react";

import type { PTZAction, PTZResponse } from "@/lib/types";

type PTZResult = Pick<PTZResponse, "accepted" | "message">;

type PTZControlsProps = {
  enabled: boolean;
  settingsHref: string;
  onAction: (action: PTZAction) => Promise<PTZResult>;
};

const LABELS: Record<PTZAction, string> = {
  up: "Up",
  down: "Down",
  left: "Left",
  right: "Right",
  "zoom-in": "Zoom In",
  "zoom-out": "Zoom Out"
};

export default function PTZControls({ enabled, settingsHref, onAction }: PTZControlsProps) {
  // The ref blocks a second click at once, the state only after the next render.
  const busy = useRef(false);
  const [activeAction, setActiveAction] = useState<PTZAction | null>(null);
  const [result, setResult] = useState<PTZResult | null>(null);

  async function trigger(action: PTZAction): Promise<void> {
    if (busy.current) {
      return;
    }

    busy.current = true;
    setActiveAction(action);
    try {
      setResult(await onAction(action));
    } catch {
      setResult({ accepted: false, message: "The command could not be sent. Please try again." });
    } finally {
      busy.current = false;
      setActiveAction(null);
    }
  }

  function renderButton(action: PTZAction) {
    return (
      <button
        className={`button secondary ptz-btn${activeAction === action ? " active" : ""}`}
        type="button"
        onClick={() => void trigger(action)}
        disabled={!enabled}
        // Not "disabled" while the camera moves: that would take the keyboard focus away.
        aria-disabled={activeAction !== null}
      >
        {LABELS[action]}
      </button>
    );
  }

  return (
    <div className="ptz-controls">
      <div className="ptz-pad">
        <span className="ptz-center" />
        {renderButton("up")}
        <span className="ptz-center" />

        {renderButton("left")}
        <span className="ptz-center" />
        {renderButton("right")}

        <span className="ptz-center" />
        {renderButton("down")}
        <span className="ptz-center" />
      </div>

      <div className="ptz-zoom-row">
        {renderButton("zoom-in")}
        {renderButton("zoom-out")}
      </div>

      {enabled ? (
        <p
          className={`ptz-message${result && !result.accepted && !activeAction ? " error" : ""}`}
          role="status"
        >
          {activeAction ? "Moving..." : result?.message || "Ready."}
        </p>
      ) : (
        <p className="note">
          These buttons need the ONVIF host and login of the camera. Add them in the{" "}
          <Link className="ptz-settings-link" href={settingsHref}>
            camera settings
          </Link>
          .
        </p>
      )}
    </div>
  );
}
