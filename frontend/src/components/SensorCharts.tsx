import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { Point, Readings } from "../types";
import type { Theme } from "../theme";

interface Sensor {
  key: keyof Readings;
  title: string;
  unit: string;
  digits: number;
  domain: [number | string, number | string];
  limits?: { warning: number; critical: number };
}

const SENSORS: Sensor[] = [
  { key: "temperature", title: "Winding temperature", unit: "°C", digits: 1, domain: [20, "auto"], limits: { warning: 85, critical: 100 } },
  { key: "vibration", title: "Vibration", unit: "mm/s", digits: 2, domain: [0, "auto"], limits: { warning: 4.5, critical: 7.1 } },
  { key: "current", title: "Current", unit: "A", digits: 1, domain: [0, "auto"] },
  { key: "rpm", title: "Speed", unit: "rpm", digits: 0, domain: ["auto", "auto"] },
];

export function SensorCharts({ points, theme }: { points: Point[]; theme: Theme }) {
  const last = points[points.length - 1];
  return (
    <div className="charts">
      {SENSORS.map((s) => (
        <SensorChart key={s.key} sensor={s} points={points} theme={theme} now={last?.readings[s.key]} />
      ))}
    </div>
  );
}

function SensorChart({ sensor: s, points, theme, now }: { sensor: Sensor; points: Point[]; theme: Theme; now?: number }) {
  const data = points.map((p) => ({ hour: p.sim_hour, v: p.readings[s.key] }));
  const over = s.limits && now != null && now > s.limits.warning;
  return (
    <figure className="chart-card" style={{ margin: 0 }}>
      <figcaption className="chart-title">
        <h3>{s.title}</h3>
        <span className="now num" style={{ color: over ? (now! > s.limits!.critical ? theme.critical : undefined) : undefined }}>
          {now != null ? `${now.toFixed(s.digits)} ${s.unit}` : "–"}
        </span>
      </figcaption>
      <ResponsiveContainer width="100%" height={196}>
        <LineChart data={data} margin={{ top: 6, right: 12, bottom: 0, left: 0 }}>
          <CartesianGrid stroke={theme.grid} vertical={false} />
          <XAxis dataKey="hour" tick={{ fill: theme.muted, fontSize: 11 }} stroke={theme.line} tickLine={false}
            minTickGap={40} tickFormatter={(h) => `${h}h`} />
          <YAxis domain={s.domain} tick={{ fill: theme.muted, fontSize: 11 }} stroke={theme.line} tickLine={false}
            width={42} allowDecimals={s.digits > 0} tickFormatter={(v: number) => (Math.abs(v) >= 1000 ? v.toFixed(0) : String(+v.toFixed(1)))} />
          {s.limits && (
            <>
              <ReferenceLine y={s.limits.warning} stroke={theme.warning} strokeDasharray="5 4" ifOverflow="extendDomain"
                label={{ value: "warning", position: "insideBottomLeft", fill: theme.muted, fontSize: 10 }} />
              <ReferenceLine y={s.limits.critical} stroke={theme.critical} strokeDasharray="5 4" ifOverflow="extendDomain"
                label={{ value: "critical", position: "insideTopLeft", fill: theme.muted, fontSize: 10 }} />
            </>
          )}
          <Tooltip
            cursor={{ stroke: theme.muted, strokeWidth: 1 }}
            content={({ active, payload }) =>
              active && payload?.length ? (
                <div className="tooltip">
                  <div className="t">Hour {payload[0].payload.hour}</div>
                  <b className="num">{Number(payload[0].value).toFixed(s.digits)} {s.unit}</b>
                </div>
              ) : null
            }
          />
          <Line type="monotone" dataKey="v" stroke={theme["ink-2"]} strokeWidth={2} dot={false} isAnimationActive={false}
            activeDot={{ r: 4, stroke: theme.panel, strokeWidth: 2 }} />
        </LineChart>
      </ResponsiveContainer>
    </figure>
  );
}
