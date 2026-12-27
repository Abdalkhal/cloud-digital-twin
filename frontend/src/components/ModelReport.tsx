import { useEffect, useRef } from "react";
import { Bar, BarChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { ModelReport as Report } from "../types";
import type { Theme } from "../theme";

const FEATURE_LABELS: Record<string, string> = {
  vib_mean: "Vibration (avg)", vib_std: "Vibration (spread)", vib_slope: "Vibration trend",
  vib_excess: "Vibration above normal", temp_mean: "Temperature (avg)", temp_rise: "Temperature above ambient",
  temp_slope: "Temperature trend", thermal_residual: "Heat above model", current_mean: "Current (avg)",
  current_excess: "Current above normal", rpm_mean: "Speed (avg)", rpm_drop: "Speed loss",
  load_mean: "Load", ambient_mean: "Ambient temperature",
};

interface Props {
  report: Report | null;
  open: boolean;
  onClose: () => void;
  theme: Theme;
}

/** How accurate the AI is, measured on motors it never saw during training. */
export function ModelReport({ report, open, onClose, theme }: Props) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    if (open) ref.current?.showModal();
    else ref.current?.close();
  }, [open]);

  const top = report?.feature_importance.slice(0, 8).map((f) => ({ ...f, label: FEATURE_LABELS[f.feature] ?? f.feature })) ?? [];

  return (
    <dialog ref={ref} onClose={onClose} aria-labelledby="mr-h">
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline" }}>
        <h2 id="mr-h">AI model report</h2>
        <button className="link-btn" onClick={onClose}>Close</button>
      </div>
      {!report ? (
        <p className="muted">Loading...</p>
      ) : (
        <>
          <p className="muted" style={{ margin: "6px 0 0" }}>
            Trained on {report.training_runs} simulated motors run until failure ({report.samples.train.toLocaleString()} samples).
            Tested on {report.samples.test.toLocaleString()} samples from motors held out of training.
          </p>
          <div className="report-grid">
            <div className="metric">
              <div className="stat-label">Health estimate accuracy</div>
              <div className="stat-value num">R² {report.wear.r2.toFixed(3)}</div>
              <div className="stat-sub num">average error {(report.wear.mae * 100).toFixed(1)} percentage points</div>
            </div>
            <div className="metric">
              <div className="stat-label">Remaining-life error</div>
              <div className="stat-value num">±{Math.round(report.rul.mae_hours_last_300h)} h</div>
              <div className="stat-sub num">in the last 300 h before failure (±{Math.round(report.rul.mae_hours)} h overall)</div>
            </div>
            <div className="metric">
              <div className="stat-label">Anomaly detection</div>
              <div className="stat-value num">{(report.anomaly.detection_rate_new_faults * 100).toFixed(0)}%</div>
              <div className="stat-sub num">of new faults caught ({(report.anomaly.detection_rate_degraded * 100).toFixed(0)}% of all degraded states), {(report.anomaly.false_alarm_rate * 100).toFixed(1)}% false alarms</div>
            </div>
          </div>
          <h3 style={{ fontSize: "0.95rem" }}>What the remaining-life model relies on most</h3>
          <ResponsiveContainer width="100%" height={top.length * 28 + 20}>
            <BarChart data={top} layout="vertical" margin={{ top: 6, right: 24, bottom: 0, left: 0 }}>
              <XAxis type="number" hide />
              <YAxis type="category" dataKey="label" width={170} tick={{ fill: theme["ink-2"], fontSize: 12 }} tickLine={false} axisLine={false} />
              <Tooltip cursor={{ fill: theme.grid }} content={({ active, payload }) =>
                active && payload?.length ? (
                  <div className="tooltip"><b>{payload[0].payload.label}</b><div className="num">importance {payload[0].payload.importance}</div></div>
                ) : null} />
              <Bar dataKey="importance" fill={theme["series-1"]} radius={[0, 4, 4, 0]} barSize={16} isAnimationActive={false} />
            </BarChart>
          </ResponsiveContainer>
          <p className="muted" style={{ fontSize: "0.85rem" }}>
            Features marked "above normal" or "above model" compare readings to what the physics model expects at the current load.
            Combining physics with machine learning is what makes this a hybrid digital twin.
          </p>
        </>
      )}
    </dialog>
  );
}
