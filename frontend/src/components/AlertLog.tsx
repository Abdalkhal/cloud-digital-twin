import type { Alert, Motor } from "../types";
import { StatusIcon } from "./StatusBadge";

export function AlertLog({ alerts, motors }: { alerts: Alert[]; motors: Record<string, Motor> }) {
  return (
    <section className="panel" aria-labelledby="al-h">
      <h2 id="al-h">Alarm log <span className="hint">{alerts.filter((a) => !a.resolved_ts).length} active</span></h2>
      {alerts.length === 0 ? (
        <div className="muted">No alarms yet. Try damaging a bearing on one of the motors.</div>
      ) : (
        <div className="table-wrap">
          <table>
            <thead>
              <tr><th>Time</th><th>Motor</th><th>Severity</th><th>Message</th><th>State</th></tr>
            </thead>
            <tbody>
              {alerts.map((a) => (
                <tr key={a.id} className={a.resolved_ts ? "resolved" : ""}>
                  <td className="num">{new Date(a.ts * 1000).toLocaleTimeString()}</td>
                  <td>{motors[a.motor_id]?.name ?? a.motor_id}</td>
                  <td><span className="badge" style={{ fontWeight: 500 }}><StatusIcon status={a.severity} size={14} />{a.severity === "critical" ? "Critical" : "Warning"}</span></td>
                  <td>{a.message}</td>
                  <td>{a.resolved_ts ? "Cleared" : "Active"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
