import type { Motor } from "../types";
import { StatusBadge, fmtHours } from "./StatusBadge";

interface Props {
  motors: Motor[];
  selected: string | null;
  onSelect: (id: string) => void;
  rulCap: number;
}

export function FleetStrip({ motors, selected, onSelect, rulCap }: Props) {
  if (motors.length === 0) {
    return <div className="panel muted">Waiting for the first telemetry from the motors...</div>;
  }
  return (
    <div className="fleet" role="group" aria-label="Motors">
      {motors.map((m) => {
        const t = m.latest?.twin;
        const status = t?.status ?? "initializing";
        const rul = t?.rul_hours;
        return (
          <button
            key={m.motor_id}
            className={`tile s-${status}`}
            aria-pressed={selected === m.motor_id}
            onClick={() => onSelect(m.motor_id)}
          >
            <div className="tile-head">
              <div>
                <div className="tile-name">{m.name}</div>
                <div className="tile-id">{m.motor_id}</div>
              </div>
              <StatusBadge status={status} />
            </div>
            <div className="tile-stats">
              <div>
                <div className="stat-label">Health</div>
                <div className="stat-value num">{t?.health_pct != null ? `${Math.round(t.health_pct)}%` : "–"}</div>
              </div>
              <div>
                <div className="stat-label">Remaining life</div>
                <div className="stat-value num">{rul != null && rul >= rulCap - 1 ? `>${fmtHours(rulCap)}` : fmtHours(rul)}</div>
              </div>
              <div>
                <div className="stat-label">Temp</div>
                <div className="stat-value num">{m.latest ? `${Math.round(m.latest.readings.temperature)}°` : "–"}</div>
              </div>
            </div>
            <div className={`bar s-${status}`} aria-hidden>
              <span style={{ width: `${t?.health_pct ?? 0}%` }} />
            </div>
          </button>
        );
      })}
    </div>
  );
}
