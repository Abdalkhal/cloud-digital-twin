import type { Status } from "../types";

const LABEL: Record<Status, string> = {
  healthy: "Normal",
  warning: "Warning",
  critical: "Critical",
  failed: "Failed",
  initializing: "Starting",
};

/** Status is always shape + label, never colour alone (ISA-101 alarm conventions). */
export function StatusIcon({ status, size = 16 }: { status: Status; size?: number }) {
  switch (status) {
    case "critical":
      return (
        <svg width={size} height={size} viewBox="0 0 16 16" aria-hidden>
          <path d="M8 1 15 8 8 15 1 8Z" fill="var(--critical)" />
          <path d="M8 4.5v4.5M8 11v.5" stroke="#fff" strokeWidth="1.8" strokeLinecap="round" />
        </svg>
      );
    case "warning":
      return (
        <svg width={size} height={size} viewBox="0 0 16 16" aria-hidden>
          <path d="M8 1.5 15 14.5H1Z" fill="var(--warning)" />
          <path d="M8 6v4M8 12v.4" stroke="#0b0b0b" strokeWidth="1.7" strokeLinecap="round" />
        </svg>
      );
    case "failed":
      return (
        <svg width={size} height={size} viewBox="0 0 16 16" aria-hidden>
          <rect x="1" y="1" width="14" height="14" rx="2" fill="var(--critical)" />
          <path d="m5 5 6 6M11 5l-6 6" stroke="#fff" strokeWidth="1.8" strokeLinecap="round" />
        </svg>
      );
    case "initializing":
      return (
        <svg width={size} height={size} viewBox="0 0 16 16" aria-hidden>
          <circle cx="8" cy="8" r="6" fill="none" stroke="var(--muted)" strokeWidth="2" strokeDasharray="3 3" />
        </svg>
      );
    default:
      return (
        <svg width={size} height={size} viewBox="0 0 16 16" aria-hidden>
          <circle cx="8" cy="8" r="6.5" fill="none" stroke="var(--ink-2)" strokeWidth="1.6" />
          <path d="m5.2 8.2 2 2 3.8-4" fill="none" stroke="var(--ink-2)" strokeWidth="1.6" strokeLinecap="round" />
        </svg>
      );
  }
}

export function StatusBadge({ status }: { status: Status }) {
  return (
    <span className="badge">
      <StatusIcon status={status} />
      {LABEL[status]}
    </span>
  );
}

export const fmtHours = (h: number | null | undefined) =>
  h == null ? "–" : h >= 1000 ? `${(h / 1000).toFixed(1)}k h` : `${Math.round(h)} h`;
