import { useEffect, useMemo, useState } from "react";
import { api, hasControlKey } from "./api";
import { useTheme } from "./theme";
import { useTwinStream } from "./useTwinStream";
import type { ModelReport as Report } from "./types";
import { AlertLog } from "./components/AlertLog";
import { Assessment } from "./components/Assessment";
import { Controls } from "./components/Controls";
import { FleetStrip } from "./components/FleetStrip";
import { ModelReport } from "./components/ModelReport";
import { MotorScene } from "./components/MotorScene";
import { SensorCharts } from "./components/SensorCharts";
import { StatusBadge } from "./components/StatusBadge";
import { WhatIf } from "./components/WhatIf";

export default function App() {
  const { motors, history, alerts, connected } = useTwinStream();
  const theme = useTheme();
  const [selected, setSelected] = useState<string | null>(null);
  const [report, setReport] = useState<Report | null>(null);
  const [showReport, setShowReport] = useState(false);
  const [viewOnly, setViewOnly] = useState(false);

  useEffect(() => {
    api.model().then(setReport).catch(() => setReport(null));
    api.config().then((c) => setViewOnly(c.controls_protected && !hasControlKey)).catch(() => setViewOnly(false));
  }, []);

  const fleet = useMemo(() => Object.values(motors).sort((a, b) => a.motor_id.localeCompare(b.motor_id)), [motors]);
  const motorId = selected ?? fleet[0]?.motor_id ?? null;
  const motor = motorId ? motors[motorId] : null;
  const points = motorId ? history[motorId] ?? [] : [];
  const latest = motor?.latest ?? null;
  const status = latest?.twin.status ?? "initializing";
  const rulCap = report?.rul_cap_hours ?? 1500;
  const recentLoad = points.length ? points.slice(-12).reduce((s, p) => s + p.readings.load, 0) / Math.min(12, points.length) : null;

  return (
    <div className="shell">
      <header className="topbar">
        <div>
          <h1>Motor fleet digital twin</h1>
          <div className="sub">Live monitoring and predictive maintenance for Plant 1</div>
        </div>
        <div className="spacer" />
        {latest && <span className="clock num">Operating hour {latest.sim_hour.toLocaleString()}</span>}
        <span className={`conn${connected ? " on" : ""}`}><span className="dot" />{connected ? "Live" : "Reconnecting..."}</span>
        <button className="link-btn" onClick={() => setShowReport(true)}>AI model report</button>
      </header>

      <FleetStrip motors={fleet} selected={motorId} onSelect={setSelected} rulCap={rulCap} />

      {motor && motorId && (
        <>
          <div className="detail">
            <section className="panel" aria-labelledby="twin-h">
              <h2 id="twin-h" style={{ justifyContent: "space-between" }}>
                <span>{motor.name} <span className="hint">{motorId}</span></span>
                <StatusBadge status={status} />
              </h2>
              <div className="scene">
                <MotorScene readings={latest?.readings ?? null} status={status} theme={theme} />
                {latest && (
                  <div className="scene-overlay num">
                    <span>Load <b>{Math.round(latest.readings.load * 100)}%</b></span>
                    <span>Power <b>{latest.readings.power_kw.toFixed(1)} kW</b></span>
                    <span>Ambient <b>{latest.readings.ambient.toFixed(0)} °C</b></span>
                  </div>
                )}
              </div>
              <div className="scene-caption">
                The 3D model mirrors the motor: it spins at the measured speed, shakes with measured vibration and glows as it heats up.
                Drag to rotate.
              </div>
            </section>
            <section className="panel" aria-labelledby="live-h">
              <h2 id="live-h">Live sensors <span className="hint">last {points.length} operating hours</span></h2>
              <SensorCharts points={points} theme={theme} />
            </section>
          </div>

          <div className="lower">
            <Assessment twin={latest?.twin ?? null} points={points} theme={theme} rulCap={rulCap} />
            <WhatIf motorId={motorId} currentLoad={recentLoad} ready={latest?.twin.wear_est != null && status !== "failed"} theme={theme} />
            <Controls motorId={motorId} failed={status === "failed"} viewOnly={viewOnly} />
          </div>
        </>
      )}

      <AlertLog alerts={alerts} motors={motors} />
      <ModelReport report={report} open={showReport} onClose={() => setShowReport(false)} theme={theme} />
    </div>
  );
}
