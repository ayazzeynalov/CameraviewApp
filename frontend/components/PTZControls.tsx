"use client";

import { useState } from "react";

import type { PTZAction } from "@/lib/types";

type PTZControlsProps = {
  enabled: boolean;
  onAction: (action: PTZAction) => Promise<string>;
};

export default function PTZControls({ enabled, onAction }: PTZControlsProps) {
  const [activeAction, setActiveAction] = useState<PTZAction | null>(null);
  const [message, setMessage] = useState<string>("");

  async function trigger(action: PTZAction): Promise<void> {
    setActiveAction(action);
    try {
      const responseMessage = await onAction(action);
      setMessage(responseMessage);
    } catch {
      setMessage("PTZ command failed.");
    } finally {
      setActiveAction(null);
    }
  }

  const busy = activeAction !== null;

  return (
    <div className="ptz-controls">
      <div className="ptz-pad">
        <span className="ptz-center" />
        <button
          className="button secondary ptz-btn"
          type="button"
          onClick={() => void trigger("up")}
          disabled={!enabled || busy}
        >
          Up
        </button>
        <span className="ptz-center" />

        <button
          className="button secondary ptz-btn"
          type="button"
          onClick={() => void trigger("left")}
          disabled={!enabled || busy}
        >
          Left
        </button>
        <span className="ptz-center" />
        <button
          className="button secondary ptz-btn"
          type="button"
          onClick={() => void trigger("right")}
          disabled={!enabled || busy}
        >
          Right
        </button>

        <span className="ptz-center" />
        <button
          className="button secondary ptz-btn"
          type="button"
          onClick={() => void trigger("down")}
          disabled={!enabled || busy}
        >
          Down
        </button>
        <span className="ptz-center" />
      </div>

      <div className="ptz-zoom-row">
        <button
          className="button secondary"
          type="button"
          onClick={() => void trigger("zoom-in")}
          disabled={!enabled || busy}
        >
          Zoom In
        </button>
        <button
          className="button secondary"
          type="button"
          onClick={() => void trigger("zoom-out")}
          disabled={!enabled || busy}
        >
          Zoom Out
        </button>
      </div>

      {!enabled ? <p className="note">Configure ONVIF host and credentials to enable PTZ.</p> : null}
      {message ? <p className="ptz-message">{message}</p> : null}
    </div>
  );
}
