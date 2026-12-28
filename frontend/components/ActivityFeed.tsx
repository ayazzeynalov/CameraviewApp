"use client";

import type { ActivityEvent } from "@/lib/types";

type ActivityFeedProps = {
  events: ActivityEvent[];
  title?: string;
  emptyText?: string;
};

function formatEventLabel(eventType: string): string {
  // "camera.snapshot_created" becomes "Camera snapshot created".
  const words = eventType.replace(/[._]/g, " ");
  return words.charAt(0).toUpperCase() + words.slice(1);
}

function severityClass(severity: string): "info" | "warning" | "error" {
  const normalized = severity.toLowerCase();
  if (normalized === "warning" || normalized === "error") {
    return normalized;
  }
  return "info";
}

export default function ActivityFeed({
  events,
  title = "Recent Activity",
  emptyText = "No activity yet."
}: ActivityFeedProps) {
  return (
    <section className="activity-panel">
      <div className="activity-header">
        <h3 className="panel-title">{title}</h3>
        <p className="note">{events.length} event{events.length === 1 ? "" : "s"}</p>
      </div>

      {events.length === 0 ? <p className="activity-empty">{emptyText}</p> : null}

      {/* The list scrolls, so the keyboard has to be able to reach it. */}
      <div className="activity-list" role="region" aria-label={title} tabIndex={0}>
        {events.map((event) => {
          const severity = severityClass(event.severity);
          return (
            <article className="activity-item" key={event.id}>
              <div className="activity-item-top">
                <span className={`severity-badge ${severity}`}>{severity}</span>
                <span className="activity-type">{formatEventLabel(event.event_type)}</span>
                <time className="activity-time">{new Date(event.created_at).toLocaleString()}</time>
              </div>

              <p className="activity-message">{event.message}</p>

              <div className="activity-meta">
                {event.camera_name ? <span className="meta-chip">Camera: {event.camera_name}</span> : null}
                {event.details ? <span className="meta-chip">Details: {event.details}</span> : null}
              </div>
            </article>
          );
        })}
      </div>
    </section>
  );
}
