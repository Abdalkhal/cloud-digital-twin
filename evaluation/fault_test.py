"""Fault-injection test of the twin's diagnosis, plus processing latency.

60 new simulated motors (random load 50-90 %, random initial wear 0.02-0.30) run for 72 h.
Then a bearing fault is injected into 20 of them and a cooling failure into 20 more;
20 stay healthy. The twin processes every reading. The test records the first hour at
which the diagnosis names the correct cause (or, for healthy motors, any named cause).

Run from the repository root:  python evaluation/fault_test.py
"""
import json
import os
import time

os.environ.setdefault("OMP_NUM_THREADS", "1")  # same as the production container

import numpy as np

from _setup import RES_DIR
from backend.app.engine import Models, TwinEngine
from simulator import SimMotor

WARMUP_H, WINDOW_H, EXTRA_H = 72, 8, 100
SEED_OFFSET = {"healthy": 0, "bearing_fault": 100, "cooling_failure": 200}
CAUSE = {"bearing_fault": "Bearing", "cooling_failure": "Cooling"}

models = Models()


def run(kind: str, i: int):
    rng = np.random.default_rng(1000 + i + SEED_OFFSET[kind])
    cfg = {"id": f"T{i}", "name": "test", "base_load": float(rng.uniform(0.5, 0.9)),
           "wear": float(rng.uniform(0.02, 0.3))}
    motor, engine = SimMotor(cfg, rng), TwinEngine(models)
    latencies, hour = [], 0

    def step():
        nonlocal hour
        msg = motor.tick(hour, rng)
        t0 = time.perf_counter()
        snap, _ = engine.ingest(msg)
        latencies.append(time.perf_counter() - t0)
        hour += 1
        return snap["latest"]["twin"]

    for _ in range(WARMUP_H):
        step()
    if kind != "healthy":
        motor.model.inject(kind)

    first, causes = None, set()
    for k in range(WINDOW_H + EXTRA_H):
        named = [d for d in step()["diagnosis"] if d != "General ageing"]
        causes.update(d.split(":")[0] for d in named)
        hit = named if kind == "healthy" else [d for d in named if d.startswith(CAUSE[kind])]
        if first is None and hit:
            first = k + 1
    return first, sorted(causes), latencies


def main():
    results, all_lat = {}, []
    for kind in ("bearing_fault", "cooling_failure", "healthy"):
        out = [run(kind, i) for i in range(20)]
        firsts = [o[0] for o in out]
        for o in out:
            all_lat += o[2]
        found = [f for f in firsts if f]
        results[kind] = {
            "first_hour": firsts,
            "within_8h": sum(1 for f in firsts if f and f <= 8),
            "within_108h": len(found),
            "mean_delay_h": round(float(np.mean(found)), 2) if found else None,
            "causes_named": sorted({c for o in out for c in o[1]}),
        }
        print(kind, results[kind])
    lat = np.array(all_lat) * 1000
    results["latency_ms"] = {"mean": round(float(lat.mean()), 2), "median": round(float(np.median(lat)), 2),
                             "p95": round(float(np.percentile(lat, 95)), 2), "n": int(lat.size)}
    print("latency", results["latency_ms"])
    (RES_DIR / "fault_test.json").write_text(json.dumps(results, indent=1))


if __name__ == "__main__":
    main()
