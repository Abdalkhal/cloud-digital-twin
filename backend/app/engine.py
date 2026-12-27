"""The digital twin engine.

For every physical motor the cloud keeps a MotorTwin that mirrors it:
  1. ingests telemetry (real-time monitoring),
  2. estimates the hidden wear state and predicts Remaining Useful Life with
     ML models, and flags abnormal behaviour (predictive maintenance),
  3. diagnoses the likely cause from physics residuals,
  4. runs forward "what-if" simulations from its estimated state (AI-powered
     simulation: ML state estimation + physics model).
"""
from __future__ import annotations

import json
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path

import joblib
import numpy as np

from twin.features import ANOMALY_IDX, FEATURE_NAMES, WINDOW, compute_features, estimate_cooling_factor
from twin.physics import (
    TEMP_CRITICAL, TEMP_WARNING, VIB_CRITICAL, VIB_WARNING,
    MotorModel, MotorParams, MotorState,
)

MODELS_DIR = Path(__file__).resolve().parent.parent.parent / "models"
HISTORY_LEN = 600
RUL_WARNING = 500
RUL_CRITICAL = 150
VIB_HISTORY = 48     # hours of vibration residuals kept for change detection
VIB_JUMP = 0.7       # mm/s rise versus a day earlier; wear alone adds about 0.2 per day
ALARM_DEADBAND = 24  # hours (one daily load cycle) a condition must be absent before its alarm clears
_F = {name: i for i, name in enumerate(FEATURE_NAMES)}


class Models:
    def __init__(self, path: Path = MODELS_DIR):
        self.wear = joblib.load(path / "wear_model.joblib")
        self.rul = joblib.load(path / "rul_model.joblib")
        self.anomaly = joblib.load(path / "anomaly_model.joblib")
        self.metrics = json.loads((path / "metrics.json").read_text())
        self.rul_cap = self.metrics["rul_cap_hours"]


@dataclass
class Alert:
    id: int
    motor_id: str
    kind: str
    severity: str  # warning | critical
    message: str
    ts: float
    resolved_ts: float | None = None

    def to_dict(self) -> dict:
        return self.__dict__.copy()


@dataclass
class MotorTwin:
    motor_id: str
    name: str
    history: deque = field(default_factory=lambda: deque(maxlen=HISTORY_LEN))
    window: deque = field(default_factory=lambda: deque(maxlen=WINDOW))
    anomaly_flags: deque = field(default_factory=lambda: deque(maxlen=6))
    vib_excess_hist: deque = field(default_factory=lambda: deque(maxlen=VIB_HISTORY))
    latest: dict | None = None
    rul_smooth: float | None = None
    last_hours: float = 0.0
    active_alerts: dict = field(default_factory=dict)  # kind -> Alert
    clear_counts: dict = field(default_factory=dict)   # kind -> hours the condition has been absent


class TwinEngine:
    def __init__(self, models: Models):
        self.models = models
        self.twins: dict[str, MotorTwin] = {}
        self.alerts: deque[Alert] = deque(maxlen=200)
        self._alert_seq = 0

    # --- ingestion --------------------------------------------------------
    def ingest(self, msg: dict) -> tuple[dict, list[Alert]]:
        """Process one telemetry message. Returns the twin snapshot and new alerts."""
        tw = self.twins.get(msg["motor_id"])
        if tw is None:
            tw = self.twins[msg["motor_id"]] = MotorTwin(msg["motor_id"], msg.get("name", msg["motor_id"]))

        # The device restarted its clock (a new simulation run): forget the old run entirely.
        if tw.latest is not None and msg["sim_hour"] < tw.latest["sim_hour"]:
            tw.history.clear()
            tw.latest = None
            tw.vib_excess_hist.clear()
        # Maintenance resets the operating-hours counter: start a fresh window.
        if msg["hours_since_maintenance"] < tw.last_hours:
            tw.window.clear()
            tw.anomaly_flags.clear()
            tw.vib_excess_hist.clear()
            tw.rul_smooth = None
        tw.last_hours = msg["hours_since_maintenance"]

        readings = msg["readings"]
        failed = msg["status"] == "failed"
        if not failed:
            tw.window.append(readings)

        state = self._assess(tw, readings, failed)
        point = {
            "ts": msg["ts"],
            "sim_hour": msg["sim_hour"],
            "readings": readings,
            "twin": state,
            "truth": msg.get("truth"),
        }
        tw.history.append(point)
        tw.latest = point
        new_alerts = self._update_alerts(tw, state, readings)
        return self.snapshot(tw), new_alerts

    def _assess(self, tw: MotorTwin, r: dict, failed: bool) -> dict:
        if failed:
            return {"status": "failed", "health_pct": 0.0, "wear_est": 1.0, "rul_hours": 0.0,
                    "anomaly_score": None, "anomaly": True, "diagnosis": ["Motor has failed"], "fault_suspected": True,
                    "recommendation": "Motor stopped. Replace bearings / repair motor, then restart.",
                    "cooling_factor": None, "warming_up": False}
        if len(tw.window) < WINDOW:
            return {"status": "initializing", "health_pct": None, "wear_est": None, "rul_hours": None,
                    "anomaly_score": None, "anomaly": False, "diagnosis": [], "fault_suspected": False,
                    "recommendation": f"Collecting data ({len(tw.window)}/{WINDOW} hours)...",
                    "cooling_factor": None, "warming_up": True}

        x = compute_features(tw.window).reshape(1, -1)
        m = self.models
        wear = float(np.clip(m.wear.predict(x)[0], 0, 1))
        rul = float(np.clip(m.rul.predict(x)[0], 0, m.rul_cap))
        tw.rul_smooth = rul if tw.rul_smooth is None else 0.8 * tw.rul_smooth + 0.2 * rul
        score = float(m.anomaly.decision_function(x[:, ANOMALY_IDX])[0])  # < 0 means anomalous
        tw.anomaly_flags.append(score < 0)
        anomaly = sum(tw.anomaly_flags) >= 4
        cooling = estimate_cooling_factor(tw.window, wear)
        tw.vib_excess_hist.append(float(x[0, _F["vib_excess"]]))
        diagnosis = self._diagnose(x[0], wear, cooling, _vibration_jump(tw.vib_excess_hist))

        rul_s = tw.rul_smooth
        # A named fault is a second safety net for faults the anomaly model misses.
        fault_found = any(d != "General ageing" for d in diagnosis)
        if rul_s < RUL_CRITICAL or r["vibration"] > VIB_CRITICAL or r["temperature"] > TEMP_CRITICAL:
            status = "critical"
        elif (rul_s < RUL_WARNING or anomaly or fault_found
              or r["vibration"] > VIB_WARNING or r["temperature"] > TEMP_WARNING):
            status = "warning"
        else:
            status = "healthy"

        return {
            "status": status,
            "health_pct": round(100 * (1 - wear), 1),
            "wear_est": round(wear, 4),
            "rul_hours": round(rul_s, 1),
            "anomaly_score": round(score, 4),
            "anomaly": anomaly,
            "diagnosis": diagnosis,
            "fault_suspected": fault_found,
            "recommendation": self._recommend(status, rul_s, diagnosis),
            "cooling_factor": round(cooling, 2),
            "warming_up": False,
        }

    @staticmethod
    def _diagnose(f: np.ndarray, wear: float, cooling: float, vib_jump: float) -> list[str]:
        """Root-cause hints from physics residuals (what differs from a healthy motor)."""
        causes = []
        # Wear alone raises vibration by about 9·wear² mm/s; anything well beyond that points to damage.
        unexplained_vib = f[_F["vib_excess"]] - 9.0 * wear**2
        if vib_jump > VIB_JUMP:
            causes.append(f"Bearing damage: vibration jumped {vib_jump:.1f} mm/s within a day")
        elif unexplained_vib > 1.0:
            causes.append("Bearing damage: vibration is higher than wear alone explains")
        elif f[_F["vib_excess"]] > 2.5:
            causes.append("Bearing wear: vibration well above normal for this load")
        if cooling > 1.3:
            causes.append(f"Cooling problem: motor runs {int((cooling - 1) * 100)}% hotter than the model expects")
        if f[_F["load_mean"]] > 1.02:
            causes.append("Overload: motor is operating above rated load")
        if f[_F["rpm_drop"]] > 20:
            causes.append("Increased friction: speed is dropping under load")
        if not causes and wear > 0.5:
            causes.append("General ageing")
        return causes

    @staticmethod
    def _recommend(status: str, rul: float, diagnosis: list[str]) -> str:
        days = rul / 24
        cause = f" Likely cause: {diagnosis[0].split(':')[0].lower()}." if diagnosis else ""
        if status == "critical":
            return f"Stop and service as soon as possible: about {rul:.0f} h ({days:.1f} days) of life left.{cause}"
        if status == "warning":
            target = max(rul * 0.6, 24)
            return f"Schedule maintenance within {target:.0f} h ({target / 24:.0f} days).{cause}"
        return "No action needed. Next check at the routine interval."

    # --- alerts -----------------------------------------------------------
    def _update_alerts(self, tw: MotorTwin, s: dict, r: dict) -> list[Alert]:
        conditions: dict[str, tuple[str, str]] = {}
        if s["status"] == "failed":
            conditions["failure"] = ("critical", f"{tw.name} has FAILED and stopped")
        elif not s["warming_up"]:
            if r["vibration"] > VIB_CRITICAL:
                conditions["vibration"] = ("critical", f"Vibration {r['vibration']:.1f} mm/s exceeds ISO limit {VIB_CRITICAL}")
            elif r["vibration"] > VIB_WARNING:
                conditions["vibration"] = ("warning", f"Vibration {r['vibration']:.1f} mm/s above {VIB_WARNING}")
            if r["temperature"] > TEMP_CRITICAL:
                conditions["temperature"] = ("critical", f"Temperature {r['temperature']:.0f} °C above {TEMP_CRITICAL:.0f} °C")
            elif r["temperature"] > TEMP_WARNING:
                conditions["temperature"] = ("warning", f"Temperature {r['temperature']:.0f} °C above {TEMP_WARNING:.0f} °C")
            if s["anomaly"] or s["fault_suspected"]:
                cause = s["diagnosis"][0] if s["diagnosis"] else "behaviour differs from healthy pattern"
                prefix = "AI detected abnormal behaviour" if s["anomaly"] else "Fault suspected"
                conditions["anomaly"] = ("warning", f"{prefix}: {cause}")
            if s["rul_hours"] < RUL_CRITICAL:
                conditions["rul"] = ("critical", f"Predicted failure in ~{s['rul_hours']:.0f} h")
            elif s["rul_hours"] < RUL_WARNING:
                conditions["rul"] = ("warning", f"Predicted remaining life {s['rul_hours']:.0f} h, plan maintenance")

        now = time.time()
        new = []
        for kind, (sev, text) in conditions.items():
            current = tw.active_alerts.get(kind)
            if current is None or (current.severity == "warning" and sev == "critical"):
                if current:
                    current.resolved_ts = now
                self._alert_seq += 1
                a = Alert(self._alert_seq, tw.motor_id, kind, sev, text, now)
                tw.active_alerts[kind] = a
                self.alerts.appendleft(a)
                new.append(a)
        # Deadband: an alarm clears only after its condition has been absent for a while,
        # so values hovering around a limit don't flood the log. Maintenance clears at once.
        for kind in list(tw.active_alerts):
            if kind in conditions:
                tw.clear_counts[kind] = 0
                continue
            tw.clear_counts[kind] = tw.clear_counts.get(kind, 0) + 1
            if s["warming_up"] or tw.clear_counts[kind] >= ALARM_DEADBAND:
                tw.active_alerts.pop(kind).resolved_ts = now
                tw.clear_counts.pop(kind)
        return new

    # --- what-if simulation ----------------------------------------------
    def what_if(self, motor_id: str, load: float, ambient: float, hours: int, repair_first: bool) -> dict:
        tw = self.twins[motor_id]
        if tw.latest is None or tw.latest["twin"]["wear_est"] is None:
            raise ValueError("twin is still collecting data")
        s = tw.latest["twin"]
        win = list(tw.window)
        current_load = float(np.mean([r["load"] for r in win]))
        current_ambient = float(np.mean([r["ambient"] for r in win]))
        temp = tw.latest["readings"]["temperature"]
        cooling = max(1.0, s["cooling_factor"] or 1.0)
        as_is = lambda: MotorState(wear=s["wear_est"], temperature=temp, cooling_factor=cooling)  # noqa: E731
        repaired = MotorState(wear=0.02, temperature=temp)

        baseline = _simulate(as_is(), current_load, current_ambient, hours)
        scenario = _simulate(repaired if repair_first else as_is(), load, ambient, hours)
        return {
            "motor_id": motor_id,
            "start": {"wear_est": s["wear_est"], "cooling_factor": s["cooling_factor"],
                      "load": round(current_load, 3), "ambient": round(current_ambient, 1)},
            "baseline": baseline,
            "scenario": {**scenario, "load": load, "ambient": ambient, "repair_first": repair_first},
        }

    # --- views ------------------------------------------------------------
    def snapshot(self, tw: MotorTwin) -> dict:
        return {"motor_id": tw.motor_id, "name": tw.name, "latest": tw.latest,
                "active_alerts": [a.to_dict() for a in tw.active_alerts.values()]}

    def fleet(self) -> list[dict]:
        return [self.snapshot(t) for t in sorted(self.twins.values(), key=lambda t: t.motor_id)]


def _simulate(state: MotorState, load: float, ambient: float, hours: int) -> dict:
    """Noise-free forward run of the physics model."""
    model = MotorModel(MotorParams(), state)
    stride = max(1, hours // 150)
    points, peak_temp, energy, ttf = [], 0.0, 0.0, None
    for h in range(1, hours + 1):
        r = model.step(load, ambient)
        peak_temp = max(peak_temp, r["temperature"])
        energy += r["power_kw"]
        if model.s.failed and ttf is None:
            ttf = h
        if h % stride == 0 or (ttf == h):
            points.append({"hour": h, "temperature": round(r["temperature"], 2),
                           "vibration": round(r["vibration"], 3), "wear": round(model.s.wear, 4)})
        if ttf is not None:
            break
    return {
        "points": points,
        "time_to_failure_hours": ttf,
        "survives_horizon": ttf is None,
        "peak_temperature": round(peak_temp, 1),
        "energy_kwh": round(energy),
        "hours": hours,
    }


def _vibration_jump(hist: deque) -> float:
    """Change detection: recent vibration residual versus this motor's own level a day or more ago.

    Comparing a motor with itself cancels out its individual baseline, and wear changes far
    too slowly to cause a step like a damaged bearing does.
    """
    if len(hist) < 30:
        return 0.0
    values = list(hist)
    return float(np.mean(values[-6:]) - np.mean(values[:-24]))
