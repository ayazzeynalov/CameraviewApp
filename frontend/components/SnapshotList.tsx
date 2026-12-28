"use client";

import type { Snapshot } from "@/lib/types";

type SnapshotListProps = {
  snapshots: Snapshot[];
  loading: boolean;
  onTakeSnapshot: () => Promise<void>;
};

function basename(path: string): string {
  const parts = path.split("/");
  return parts[parts.length - 1] || path;
}

function resolveUrl(url: string | null | undefined): string | null {
  if (!url) {
    return null;
  }
  if (url.startsWith("http://") || url.startsWith("https://")) {
    return url;
  }
  if (typeof window !== "undefined") {
    return `${window.location.origin}${url}`;
  }
  return url;
}

export default function SnapshotList({ snapshots, loading, onTakeSnapshot }: SnapshotListProps) {
  return (
    <div className="stack">
      <div className="snapshot-toolbar">
        <div>
          <h3 className="panel-title">Snapshots</h3>
          <p className="note">{snapshots.length} saved snapshot{snapshots.length === 1 ? "" : "s"}</p>
        </div>
        <button className="button secondary" type="button" onClick={() => void onTakeSnapshot()} disabled={loading}>
          {loading ? "Capturing..." : "Take Snapshot"}
        </button>
      </div>

      {snapshots.length === 0 ? (
        <div className="snapshot-empty">
          <p className="snapshot-empty-title">No snapshots yet</p>
          <p className="note">Capture your first frame to verify stream quality and archive a moment in time.</p>
        </div>
      ) : null}

      <div className="snapshot-grid">
        {snapshots.map((snapshot) => {
          const fileUrl = resolveUrl(snapshot.file_url);
          const previewUrl = resolveUrl(snapshot.preview_url || snapshot.file_url);
          const fileName = basename(snapshot.file_path);

          return (
            <article className="snapshot-card" key={snapshot.id}>
              {previewUrl ? (
                <a className="snapshot-preview" href={previewUrl} target="_blank" rel="noreferrer">
                  <img className="snapshot-thumb" src={previewUrl} alt={`Snapshot ${fileName}`} loading="lazy" />
                </a>
              ) : (
                <div className="snapshot-thumb-placeholder">Preview unavailable</div>
              )}

              <div className="snapshot-card-body">
                {fileUrl ? (
                  <a className="snapshot-name snapshot-link" href={fileUrl} target="_blank" rel="noreferrer">
                    {fileName}
                  </a>
                ) : (
                  <p className="snapshot-name">{fileName}</p>
                )}
                <p className="note">
                  {snapshot.trigger === "motion" ? <span className="snapshot-motion">Motion</span> : null}
                  {new Date(snapshot.created_at).toLocaleString()}
                </p>

                <div className="snapshot-actions">
                  {fileUrl ? (
                    <>
                      <a className="button secondary sm" href={fileUrl} target="_blank" rel="noreferrer">
                        Open
                      </a>
                      <a className="button secondary sm" href={fileUrl} download={fileName}>
                        Download
                      </a>
                    </>
                  ) : (
                    <span className="note">File unavailable</span>
                  )}
                </div>
              </div>
            </article>
          );
        })}
      </div>
    </div>
  );
}
