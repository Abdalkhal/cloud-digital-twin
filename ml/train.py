"""Train the digital twin's AI models on simulated run-to-failure histories.

Produces, in models/:
  wear_model.joblib     estimates the hidden wear level (state estimation)
  rul_model.joblib      predicts Remaining Useful Life in operating hours
  anomaly_model.joblib  Isolation Forest trained on healthy behaviour
  metrics.json          accuracy on held-out motors + feature importances

Run:  python -m ml.train [--runs 300]
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import joblib
import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor, IsolationForest
from sklearn.inspection import permutation_importance
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score

from twin.features import ANOMALY_FEATURES, ANOMALY_IDX, FEATURE_NAMES, WINDOW, compute_features
from twin.physics import MotorModel, MotorParams, MotorState

RUL_CAP = 1500     # hours; beyond this a motor is simply "healthy"
SAMPLE_EVERY = 3   # keep every n-th hour to limit dataset size
MODELS_DIR = Path(__file__).resolve().parent.parent / "models"


def simulate_run(rng: np.random.Generator) -> tuple[list[dict], list[float], list[bool], int]:
    """Run one motor from (nearly) new until failure under a random duty profile."""
    model = MotorModel(MotorParams().varied(rng), MotorState(wear=rng.uniform(0, 0.1)))
    base_load = rng.uniform(0.45, 1.0)
    fault_at = {}
    if rng.random() < 0.2:
        fault_at[int(rng.uniform(100, 1200))] = "bearing_fault"
    if rng.random() < 0.2:
        fault_at[int(rng.uniform(100, 1200))] = "cooling_failure"

    readings, wear, faulty = [], [], []
    t = 0
    while not model.s.failed and t < 8000:
        if t in fault_at:
            model.inject(fault_at[t])
        load = float(np.clip(base_load + 0.15 * np.sin(2 * np.pi * t / 24) + rng.normal(0, 0.03), 0.05, 1.3))
        ambient = 25 + 5 * np.sin(2 * np.pi * (t - 6) / 24) + rng.normal(0, 0.5)
        readings.append(model.step(load, ambient, rng))
        wear.append(model.s.wear)
        faulty.append(bool(model.s.faults))
        t += 1
    return readings, wear, faulty, t


def build_dataset(n_runs: int, seed: int) -> dict[str, np.ndarray]:
    rng = np.random.default_rng(seed)
    X, wear_y, rul_y, faulty_y, run_id = [], [], [], [], []
    for r in range(n_runs):
        readings, wear, faulty, life = simulate_run(rng)
        for t in range(WINDOW - 1, len(readings), SAMPLE_EVERY):
            X.append(compute_features(readings[t - WINDOW + 1: t + 1]))
            wear_y.append(wear[t])
            rul_y.append(min(life - t, RUL_CAP))
            faulty_y.append(faulty[t])
            run_id.append(r)
    return {k: np.array(v) for k, v in
            dict(X=X, wear=wear_y, rul=rul_y, faulty=faulty_y, run=run_id).items()}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=300)
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()
    t0 = time.time()

    print(f"Simulating {args.runs} run-to-failure histories...")
    d = build_dataset(args.runs, args.seed)
    test = d["run"] >= int(args.runs * 0.8)  # hold out whole motors, not random rows
    train = ~test
    print(f"  {len(d['X'])} samples ({train.sum()} train / {test.sum()} test)")

    print("Training wear estimator...")
    wear_model = HistGradientBoostingRegressor(max_iter=300, learning_rate=0.08, random_state=0)
    wear_model.fit(d["X"][train], d["wear"][train])
    wear_pred = wear_model.predict(d["X"][test])

    print("Training RUL predictor...")
    rul_model = HistGradientBoostingRegressor(max_iter=400, learning_rate=0.06, random_state=0)
    rul_model.fit(d["X"][train], d["rul"][train])
    rul_pred = np.clip(rul_model.predict(d["X"][test]), 0, RUL_CAP)

    print("Training anomaly detector...")
    healthy = train & (d["wear"] < 0.25) & ~d["faulty"]
    # Physics residuals only: on all 14 features a fresh fault on a young motor is diluted
    # by the many features that still look normal (47% vs 77% of new faults caught).
    anomaly_model = IsolationForest(n_estimators=200, contamination=0.01, random_state=0)
    anomaly_model.fit(d["X"][healthy][:, ANOMALY_IDX])
    flags = anomaly_model.predict(d["X"][test][:, ANOMALY_IDX]) == -1
    healthy_test = (d["wear"][test] < 0.25) & ~d["faulty"][test]
    degraded_test = (d["wear"][test] > 0.6) | d["faulty"][test]
    new_fault_test = d["faulty"][test] & (d["wear"][test] < 0.5)

    print("Computing feature importances...")
    rng = np.random.default_rng(0)
    idx = rng.choice(np.flatnonzero(test), size=min(4000, test.sum()), replace=False)
    imp = permutation_importance(rul_model, d["X"][idx], d["rul"][idx], n_repeats=3, random_state=0)
    importances = sorted(zip(FEATURE_NAMES, imp.importances_mean.tolist()), key=lambda x: -x[1])

    # Error by remaining life: predictions matter most close to failure.
    near = d["rul"][test] < 300
    metrics = {
        "trained_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "training_runs": args.runs,
        "samples": {"train": int(train.sum()), "test": int(test.sum())},
        "rul_cap_hours": RUL_CAP,
        "wear": {
            "mae": float(mean_absolute_error(d["wear"][test], wear_pred)),
            "r2": float(r2_score(d["wear"][test], wear_pred)),
        },
        "rul": {
            "mae_hours": float(mean_absolute_error(d["rul"][test], rul_pred)),
            "rmse_hours": float(np.sqrt(mean_squared_error(d["rul"][test], rul_pred))),
            "r2": float(r2_score(d["rul"][test], rul_pred)),
            "mae_hours_last_300h": float(mean_absolute_error(d["rul"][test][near], rul_pred[near])),
        },
        "anomaly": {
            "false_alarm_rate": float(flags[healthy_test].mean()),
            "detection_rate_degraded": float(flags[degraded_test].mean()),
            "detection_rate_new_faults": float(flags[new_fault_test].mean()),
            "features": ANOMALY_FEATURES,
        },
        "feature_importance": [{"feature": f, "importance": round(v, 2)} for f, v in importances],
        "features": FEATURE_NAMES,
        "window_hours": WINDOW,
    }

    MODELS_DIR.mkdir(exist_ok=True)
    joblib.dump(wear_model, MODELS_DIR / "wear_model.joblib")
    joblib.dump(rul_model, MODELS_DIR / "rul_model.joblib")
    joblib.dump(anomaly_model, MODELS_DIR / "anomaly_model.joblib")
    (MODELS_DIR / "metrics.json").write_text(json.dumps(metrics, indent=2))

    print(json.dumps({k: metrics[k] for k in ("wear", "rul", "anomaly")}, indent=2))
    print(f"Done in {time.time() - t0:.0f}s -> {MODELS_DIR}")


if __name__ == "__main__":
    main()
