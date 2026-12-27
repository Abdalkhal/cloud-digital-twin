import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { Point, TwinState } from "../types";
import type { Theme } from "../theme";
import { fmtHours } from "./StatusBadge";

interface Props {
  twin: TwinState | null;
  points: Point[];
  theme: Theme;
  rulCap: number;
}

/** What the AI concludes about the selected motor. */
export function Assessment({ twin, points, theme, rulCap }: Props) {
  if (!twin) return null;
  const rul = twin.rul_hours;
  const data = points
    .filter((p) => p.twin.health_pct != null)
    .map((p) => ({
      hour: p.sim_hour,
      est: p.twin.health_pct,
      truth: p.truth ? +(100 * (1 - p.truth.wear)).toFixed(1) : null,
    }));

  return (
    <section className="panel" aria-labelledby="ai-h">
      <h2 id="ai-h">AI assessment <span className="hint">updated every operating hour</span></h2>
      <div className="metrics">
        <div className="metric">
          <div className="stat-label">Estimated health</div>
          <div className="stat-value num">{twin.health_pct != null ? `${twin.health_pct.toFixed(0)}%` : "–"}</div>
          <div className="stat-sub">wear is not measurable, the AI infers it</div>
        </div>
        <div className="metric">
          <div className="stat-label">Remaining useful life</div>
          <div className="stat-value num">{rul != null && rul >= rulCap - 1 ? `>${fmtHours(rulCap)}` : fmtHours(rul)}</div>
          <div className="stat-sub">{rul != null ? `about ${(rul / 24).toFixed(0)} days at 24/7` : "–"}</div>
        </div>
        <div className="metric">
          <div className="stat-label">Behaviour</div>
          <div className="stat-value">{twin.anomaly_score == null ? "–" : twin.anomaly || twin.fault_suspected ? "Abnormal" : "Normal"}</div>
          <div className="stat-sub num">
            {twin.fault_suspected && !twin.anomaly ? "found by the fault rules; " : ""}
            anomaly score {twin.anomaly_score?.toFixed(3) ?? "–"} (below 0 is abnormal)
          </div>
        </div>
      </div>

      {twin.diagnosis.length > 0 && (
        <>
          <div className="stat-label" style={{ marginBottom: 6 }}>Likely causes</div>
          <ul className="diag">{twin.diagnosis.map((d) => <li key={d}>{d}</li>)}</ul>
        </>
      )}
      <div className={`recommend s-${twin.status}`}>{twin.recommendation}</div>

      {data.length > 1 && (
        <figure style={{ margin: "16px 0 0" }}>
          <figcaption className="chart-title" style={{ paddingLeft: 0 }}>
            <h3>Health: AI estimate vs. true value</h3>
          </figcaption>
          <div className="legend">
            <span><i style={{ background: theme["series-1"] }} />AI estimate</span>
            <span><i style={{ background: theme.muted }} />True health (simulator only)</span>
          </div>
          <ResponsiveContainer width="100%" height={150}>
            <LineChart data={data} margin={{ top: 8, right: 12, bottom: 0, left: 0 }}>
              <CartesianGrid stroke={theme.grid} vertical={false} />
              <XAxis dataKey="hour" tick={{ fill: theme.muted, fontSize: 11 }} stroke={theme.line} tickLine={false}
                minTickGap={40} tickFormatter={(h) => `${h}h`} />
              <YAxis domain={[0, 100]} tick={{ fill: theme.muted, fontSize: 11 }} stroke={theme.line} tickLine={false} width={42}
                tickFormatter={(v) => `${v}%`} />
              <Tooltip
                cursor={{ stroke: theme.muted, strokeWidth: 1 }}
                content={({ active, payload }) =>
                  active && payload?.length ? (
                    <div className="tooltip">
                      <div className="t">Hour {payload[0].payload.hour}</div>
                      <div className="num">AI estimate <b>{payload[0].payload.est}%</b></div>
                      {payload[0].payload.truth != null && <div className="num">True <b>{payload[0].payload.truth}%</b></div>}
                    </div>
                  ) : null
                }
              />
              <Line dataKey="truth" stroke={theme.muted} strokeWidth={2} strokeDasharray="4 3" dot={false} isAnimationActive={false} />
              <Line dataKey="est" stroke={theme["series-1"]} strokeWidth={2} dot={false} isAnimationActive={false}
                activeDot={{ r: 4, stroke: theme.panel, strokeWidth: 2 }} />
            </LineChart>
          </ResponsiveContainer>
        </figure>
      )}
    </section>
  );
}
