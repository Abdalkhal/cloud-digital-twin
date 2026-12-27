"""Feature engineering shared by model training and the live twin.

Besides plain statistics, we compute *physics-informed residuals*: the
difference between what a healthy motor should read at the current load
(from the physics model) and what the sensors actually read. Wear and faults
show up clearly in these residuals, which makes the ML models far more
accurate than raw readings alone.
"""
from __future__ import annotations

from typing import Sequence

import numpy as np

from .physics import MotorParams, expected_current, expected_rpm, expected_vibration

WINDOW = 12  # readings (hours) per feature window

FEATURE_NAMES = [
    "vib_mean", "vib_std", "vib_slope", "vib_excess",
    "temp_mean", "temp_rise", "temp_slope", "thermal_residual",
    "current_mean", "current_excess",
    "rpm_mean", "rpm_drop",
    "load_mean", "ambient_mean",
]

# The anomaly detector looks only at the physics residuals: near zero for any healthy motor.
ANOMALY_FEATURES = ["vib_excess", "thermal_residual", "rpm_drop", "current_excess"]
ANOMALY_IDX = [FEATURE_NAMES.index(f) for f in ANOMALY_FEATURES]

_NOMINAL = MotorParams()
_X = np.arange(WINDOW) - (WINDOW - 1) / 2


def _slope(y: np.ndarray) -> float:
    return float(np.dot(_X[-len(y):], y - y.mean()) / np.dot(_X[-len(y):], _X[-len(y):]))


def compute_features(window: Sequence[dict]) -> np.ndarray:
    """window: the last WINDOW readings (dicts from MotorModel.step)."""
    col = lambda k: np.array([r[k] for r in window], dtype=float)  # noqa: E731
    temp, vib, cur, rpm, load, amb = (col(k) for k in
                                      ("temperature", "vibration", "current", "rpm", "load", "ambient"))
    p = _NOMINAL
    vib_excess = vib - expected_vibration(load)
    cur_excess = cur - expected_current(p, load)
    rpm_drop = expected_rpm(p, load) - rpm
    thermal_residual = (temp - amb) - p.thermal_coeff * cur**2
    return np.array([
        vib.mean(), vib.std(), _slope(vib), vib_excess.mean(),
        temp.mean(), (temp - amb).mean(), _slope(temp), thermal_residual.mean(),
        cur.mean(), cur_excess.mean(),
        rpm.mean(), rpm_drop.mean(),
        load.mean(), amb.mean(),
    ])


def estimate_cooling_factor(window: Sequence[dict], wear: float) -> float:
    """Calibrate the twin's thermal model from data (parameter estimation)."""
    p = _NOMINAL
    ratios = [
        (r["temperature"] - r["ambient"] - 15.0 * wear) / (p.thermal_coeff * r["current"] ** 2)
        for r in window if r["current"] > 12
    ]
    if not ratios:
        return 1.0
    return float(np.clip(np.median(ratios), 0.8, 2.5))
