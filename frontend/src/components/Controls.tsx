import { useState } from "react";
import { api, type Action } from "../api";

/** Demo controls: these act on the simulated physical motor, not on the twin. */
export function Controls({ motorId, failed, viewOnly }: { motorId: string; failed: boolean; viewOnly: boolean }) {
  const [load, setLoad] = useState(80);
  const [msg, setMsg] = useState<{ text: string; error?: boolean } | null>(null);

  const send = async (action: Action, label: string, value?: number) => {
    try {
      await api.command(motorId, action, value);
      setMsg({ text: `${label}: sent to ${motorId}` });
    } catch (e) {
      setMsg({ text: (e as Error).message, error: true });
    }
  };

  if (viewOnly) {
    return (
      <section className="panel" aria-labelledby="ctl-h">
        <h2 id="ctl-h">Factory events <span className="hint">simulator</span></h2>
        <p className="muted" style={{ margin: 0 }}>
          This link is view-only. The presenter can damage bearings, change load and perform maintenance;
          watch the twin react here in real time.
        </p>
      </section>
    );
  }

  return (
    <section className="panel" aria-labelledby="ctl-h">
      <h2 id="ctl-h">Factory events <span className="hint">simulator</span></h2>
      <div className="btn-stack">
        <button className="btn" disabled={failed} onClick={() => send("bearing_fault", "Bearing fault")}>
          Damage a bearing<small>Vibration rises, wear speeds up</small>
        </button>
        <button className="btn" disabled={failed} onClick={() => send("cooling_failure", "Cooling failure")}>
          Block the cooling fan<small>Motor runs hotter</small>
        </button>
        <button className="btn" disabled={failed} onClick={() => send("overload", "Overload")}>
          Overload the motor<small>Load jumps to 115%</small>
        </button>
        <div className="field" style={{ margin: "4px 0 0" }}>
          <div className="field-row"><label htmlFor="ctl-load">Operating load</label><output className="num">{load}%</output></div>
          <input id="ctl-load" type="range" min={10} max={130} step={5} value={load} onChange={(e) => setLoad(+e.target.value)} />
        </div>
        <button className="btn" disabled={failed} onClick={() => send("set_load", "Set load", load / 100)}>Set load</button>
        <button className="btn primary" onClick={() => send("maintenance", "Maintenance")}>
          Perform maintenance<small style={{ color: "inherit", opacity: 0.8 }}>Replace bearings, fix cooling</small>
        </button>
      </div>
      {msg && <div className={msg.error ? "error" : "muted"} style={{ marginTop: 10 }} role="status">{msg.text}</div>}
    </section>
  );
}
