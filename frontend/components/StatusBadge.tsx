type StatusBadgeProps = {
  status: string;
};

const STATUS_LABELS: Record<string, string> = {
  online: "Online",
  offline: "Offline",
  inactive: "Inactive",
  error: "Error",
  unknown: "Unknown"
};

function normalizeStatus(status: string): keyof typeof STATUS_LABELS {
  const normalized = status.toLowerCase();
  if (normalized in STATUS_LABELS) {
    return normalized as keyof typeof STATUS_LABELS;
  }
  return "unknown";
}

export default function StatusBadge({ status }: StatusBadgeProps) {
  const normalized = normalizeStatus(status);
  const label = STATUS_LABELS[normalized];

  return (
    <span className={`status ${normalized}`} role="status" aria-label={`Camera status ${label}`}>
      <span className="status-dot" />
      {label}
    </span>
  );
}
