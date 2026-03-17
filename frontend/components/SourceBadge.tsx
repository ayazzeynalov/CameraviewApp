type SourceBadgeProps = {
  sourceType?: string | null;
};

function normalizeSource(sourceType?: string | null): "rtsp" | "hls" | "unknown" {
  const normalized = (sourceType || "").toLowerCase();
  if (normalized === "rtsp" || normalized === "hls") {
    return normalized;
  }
  return "unknown";
}

export default function SourceBadge({ sourceType }: SourceBadgeProps) {
  const normalized = normalizeSource(sourceType);
  const label = normalized === "rtsp" ? "RTSP" : normalized === "hls" ? "HLS" : "Unknown";

  return (
    <span className={`source-badge ${normalized}`} aria-label={`Source type ${label}`}>
      {label}
    </span>
  );
}
