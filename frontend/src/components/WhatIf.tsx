import { useEffect, useState } from "react";
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "../api";
import type { SimRun, WhatIfResult } from "../types";
import type { Theme } from "../theme";
import { fmtHours } from "./StatusBadge";

interface Props {
  motorId: string;
  currentLoad: number | null;
  ready: boolean;
  theme: Theme;
}

/** Ask the twin "what happens if...?" by simulating forward from its estimated state. */
export function WhatIf({ motorId, currentLoad, ready, theme }: Props) {
  const [load, setLoad] = useState(80);
  const [ambient, setAmbient] = useState(25);
  const [hours, setHours] = useState(2000);
  const [repair, setRepair] = useState(false);
  const [result, setResult] = useState<WhatIfResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  // New motor selected: start from its current operating point.
  useEffect(() => {
    setResult(null);
    setError(null);
    if (currentLoad != null) setLoad(Math.round(currentLoad * 100 / 5) * 5);
  }, [motorId]); // eslint-disable-line react-hooks/exhaustive-deps -- only reset on motor change

  const run = async () => {
    setBusy(true);
    setError(null);
    try {
      setResult(await api.whatIf(motorId, { load: load / 100, ambient, hours, repair_first: repair }));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const merged = result ? mergeRuns(result.baseline, result.scenario) : [];

  return (
    <section className="panel" aria-labelledby="wi-h">
      <h2 id="wi-h">What-if simulation <span className="hint">runs on the twin, not the motor</span></h2>
      <div className="field">
        <div className="field-row"><label htmlFor="wi-load">Load</label><output className="num">{load}%</output></div>
        <input id="wi-load" type="range" min={10} max={130} step={5} value={load} onChange={(e) => setLoad(+e.target.value)} />
      </div>
      <div className="field">
        <div className="field-row"><label htmlFor="wi-amb">Ambient temperature</label><output className="num">{ambient} °C</output></div>
        <input id="wi-amb" type="range" min={0} max={45} step={1} value={ambient} onChange={(e) => setAmbient(+e.target.value)} />
      </div>
      <div className="field">
        <div className="field-row"><label htmlFor="wi-h">Look ahead</label><output className="num">{hours} h</output></div>
        <input id="wi-h" type="range" min={250} max={5000} step={250} value={hours} onChange={(e) => setHours(+e.target.value)} />
      </div>
      <label className="check">
        <input type="checkbox" checked={repair} onChange={(e) => setRepair(e.target.checked)} />
        Repair the motor first
      </label>
      <button className="btn primary" onClick={run} disabled={!ready || busy}>
        {busy ? "Simulating..." : "Run simulation"}
      </button>
      {!ready && <div className="muted" style={{ marginTop: 8 }}>Available once the twin has 12 hours of data.</div>}
      {error && <div className="error">{error}</div>}

      {result && (
        <>
          <div className="compare">
            <RunSummary title="Current conditions" run={result.baseline}
              sub={`${Math.round(result.start.load * 100)}% load, ${result.start.ambient} °C`} />
            <RunSummary title="Your scenario" run={result.scenario} scenario
              sub={`${Math.round(result.scenario.load * 100)}% load, ${result.scenario.ambient} °C${result.scenario.repair_first ? ", repaired" : ""}`} />
          </div>
          <div className="legend">
            <span><i style={{ background: theme["series-1"] }} />Current conditions</span>
            <span><i style={{ background: theme["series-2"] }} />Your scenario</span>
          </div>
          <ResponsiveContainer width="100%" height={170}>
            <LineChart data={merged} margin={{ top: 8, right: 12, bottom: 0, left: 0 }}>
              <CartesianGrid stroke={theme.grid} vertical={false} />
              <XAxis dataKey="hour" type="number" domain={[0, hours]} tick={{ fill: theme.muted, fontSize: 11 }}
                stroke={theme.line} tickLine={false} tickFormatter={(h) => `${h}h`} />
              <YAxis domain={[0, 100]} tick={{ fill: theme.muted, fontSize: 11 }} stroke={theme.line} tickLine={false}
                width={42} tickFormatter={(v) => `${v}%`} />
              <Tooltip
                cursor={{ stroke: theme.muted, strokeWidth: 1 }}
                content={({ active, payload }) =>
                  active && payload?.length ? (
                    <div className="tooltip">
                      <div className="t">After {payload[0].payload.hour} h</div>
                      {payload[0].payload.base != null && <div className="num">Current <b>{payload[0].payload.base}%</b> health</div>}
                      {payload[0].payload.scn != null && <div className="num">Scenario <b>{payload[0].payload.scn}%</b> health</div>}
                    </div>
                  ) : null
                }
              />
              <Line dataKey="base" stroke={theme["series-1"]} strokeWidth={2} dot={false} connectNulls isAnimationActive={false} />
              <Line dataKey="scn" stroke={theme["series-2"]} strokeWidth={2} dot={false} connectNulls isAnimationActive={false} />
            </LineChart>
          </ResponsiveContainer>
        </>
      )}
    </section>
  );
}

function RunSummary({ title, sub, run, scenario }: { title: string; sub: string; run: SimRun; scenario?: boolean }) {
  return (
    <div className={`metric${scenario ? " scn" : ""}`}>
      <div className="stat-label">{title}</div>
      <div className="stat-value num">
        {run.survives_horizon ? `>${fmtHours(run.hours)}` : fmtHours(run.time_to_failure_hours)}
      </div>
      <div className="stat-sub">{run.survives_horizon ? "survives the whole period" : "until failure"}</div>
      <div className="stat-sub num">peak {run.peak_temperature} °C, {run.energy_kwh.toLocaleString()} kWh</div>
      <div className="stat-sub">{sub}</div>
    </div>
  );
}

function mergeRuns(a: SimRun, b: SimRun) {
  const rows = new Map<number, { hour: number; base?: number; scn?: number }>();
  for (const p of a.points) rows.set(p.hour, { hour: p.hour, base: +(100 * (1 - p.wear)).toFixed(1) });
  for (const p of b.points) rows.set(p.hour, { ...rows.get(p.hour), hour: p.hour, scn: +(100 * (1 - p.wear)).toFixed(1) });
  return [...rows.values()].sort((x, y) => x.hour - y.hour);
}
