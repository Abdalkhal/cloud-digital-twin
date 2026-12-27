"""Physics model of a 3-phase induction motor.

The same model is used in two places:
  * the simulator, which plays the role of the *physical* motor (with sensor
    noise and hidden per-motor parameter differences), and
  * the digital twin in the cloud, which runs it without noise to simulate
    "what-if" scenarios from the motor's estimated state.

One simulation step = one hour of motor operation.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field, replace

import numpy as np

DT_HOURS = 1.0

# Sensor thresholds used for alarms (ISO 10816 class II for vibration).
VIB_WARNING = 4.5    # mm/s
VIB_CRITICAL = 7.1   # mm/s
TEMP_WARNING = 85.0  # °C
TEMP_CRITICAL = 100.0


@dataclass
class MotorParams:
    rated_current: float = 30.0          # A
    no_load_current: float = 8.0         # A
    rated_rpm: float = 1480.0            # rpm at no load (4-pole, 50 Hz)
    thermal_coeff: float = 50.0 / 30.0**2  # °C rise per A² at steady state
    thermal_tau: float = 3.0             # thermal time constant, hours
    wear_rate: float = 4.9e-4            # base wear per hour
    vib_offset: float = 0.0              # mounting/alignment differences, mm/s

    def varied(self, rng: np.random.Generator, spread: float = 0.1) -> "MotorParams":
        """A copy with random manufacturing differences (unknown to the twin)."""
        return replace(
            self,
            rated_rpm=self.rated_rpm + rng.normal(0, 6),
            no_load_current=self.no_load_current * rng.normal(1, spread / 2),
            thermal_coeff=self.thermal_coeff * rng.normal(1, spread / 2),
            wear_rate=self.wear_rate * rng.normal(1, spread * 2),
            vib_offset=rng.normal(0, 0.3),
        )


@dataclass
class MotorState:
    wear: float = 0.0              # 0 = new, 1 = failed (hidden, not measurable)
    temperature: float = 25.0      # winding temperature, °C
    hours_since_maintenance: float = 0.0
    cooling_factor: float = 1.0    # >1 means cooling is degraded
    bearing_fault: bool = False
    failed: bool = False
    faults: list[str] = field(default_factory=list)


def expected_current(p: MotorParams, load: float) -> float:
    return p.no_load_current + (p.rated_current - p.no_load_current) * load


def expected_vibration(load: float) -> float:
    return 0.8 + 1.2 * load


def expected_rpm(p: MotorParams, load: float) -> float:
    return p.rated_rpm - 30.0 * load


class MotorModel:
    def __init__(self, params: MotorParams | None = None, state: MotorState | None = None):
        self.p = params or MotorParams()
        self.s = state or MotorState()

    def step(self, load: float, ambient: float, rng: np.random.Generator | None = None) -> dict:
        """Advance one hour and return sensor readings. rng=None gives noise-free output."""
        p, s = self.p, self.s

        def noise(sigma: float) -> float:
            return float(rng.normal(0, sigma)) if rng is not None else 0.0

        if s.failed:
            s.temperature += (ambient - s.temperature) * (1 - math.exp(-DT_HOURS / p.thermal_tau))
            return {
                "temperature": s.temperature + noise(0.3),
                "vibration": max(0.0, 0.05 + noise(0.02)),
                "current": 0.0,
                "rpm": 0.0,
                "power_kw": 0.0,
                "load": 0.0,
                "ambient": ambient,
            }

        w = s.wear
        current = p.no_load_current + (p.rated_current - p.no_load_current) * load * (1 + 0.25 * w)
        steady_temp = ambient + p.thermal_coeff * s.cooling_factor * current**2 + 15.0 * w
        s.temperature += (steady_temp - s.temperature) * (1 - math.exp(-DT_HOURS / p.thermal_tau))
        vibration = expected_vibration(load) + p.vib_offset + 9.0 * w**2 + (1.5 if s.bearing_fault else 0.0)
        rpm = expected_rpm(p, load) - 40.0 * w
        power_kw = math.sqrt(3) * 0.4 * current * 0.86

        rate = p.wear_rate * (0.4 + load**2) * math.exp((s.temperature - 75.0) / 40.0) * (1 + 1.5 * w)
        if s.bearing_fault:
            rate *= 3.0
        if rng is not None:
            rate *= rng.lognormal(0, 0.3)
        s.wear = min(1.0, w + rate * DT_HOURS)
        s.hours_since_maintenance += DT_HOURS
        if s.wear >= 1.0:
            s.failed = True

        return {
            "temperature": s.temperature + noise(0.3),
            "vibration": max(0.0, vibration + noise(0.12) * (1 + w)),
            "current": max(0.0, current + noise(0.3)),
            "rpm": rpm + noise(2.0),
            "power_kw": power_kw,
            "load": load,
            "ambient": ambient,
        }

    # --- events -----------------------------------------------------------
    def inject(self, fault: str) -> None:
        if fault == "bearing_fault":
            self.s.bearing_fault = True
            self.s.wear = min(0.99, self.s.wear + 0.1)
        elif fault == "cooling_failure":
            self.s.cooling_factor = 1.7
        else:
            raise ValueError(f"unknown fault {fault!r}")
        if fault not in self.s.faults:
            self.s.faults.append(fault)

    def maintain(self) -> None:
        temp = self.s.temperature
        self.s = MotorState(wear=0.02, temperature=temp)
