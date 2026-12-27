"""What-if example: run the 3-motor fleet for 48 h, then ask the twin what happens to the
Air Compressor (MTR-103) at 120 % load in a 35 °C room, with and without a repair first.

Run from the repository root:  python evaluation/what_if.py
"""
import json

import numpy as np

from _setup import BLUE, FIG_DIR, GREEN, MUTED, ORANGE, RES_DIR, style
from backend.app.engine import Models, TwinEngine
from simulator import FLEET, SimMotor

plt = style()


def main():
    rng = np.random.default_rng(7)
    motors = [SimMotor(c, rng) for c in FLEET]
    engine = TwinEngine(Models())
    for h in range(48):
        for m in motors:
            engine.ingest(m.tick(h, rng))

    state = {m.id: {"true_wear": round(m.model.s.wear, 3),
                    "estimated_wear": round(engine.twins[m.id].latest["twin"]["wear_est"], 3)} for m in motors}
    base = engine.what_if("MTR-103", 1.2, 35.0, 2000, False)
    repair = engine.what_if("MTR-103", 1.2, 35.0, 2000, True)
    res = {"state_after_48h": state, "start": base["start"],
           "current_conditions_ttf_h": base["baseline"]["time_to_failure_hours"],
           "scenario_ttf_h": base["scenario"]["time_to_failure_hours"],
           "scenario_peak_temp_c": base["scenario"]["peak_temperature"],
           "scenario_after_repair_ttf_h": repair["scenario"]["time_to_failure_hours"]}
    print(json.dumps(res, indent=1, default=str))
    (RES_DIR / "what_if.json").write_text(json.dumps(res, indent=1, default=str))

    fig, ax = plt.subplots(figsize=(6.4, 3.6))
    start = base["start"]
    for run, color, label in [
        (base["baseline"], BLUE, f"Current conditions ({start['load'] * 100:.0f}% load, {start['ambient']:.0f} °C)"),
        (base["scenario"], ORANGE, "Scenario: 120% load, 35 °C"),
        (repair["scenario"], GREEN, "Same scenario after repair"),
    ]:
        ax.plot([p["hour"] for p in run["points"]], [p["wear"] for p in run["points"]], color=color, lw=2, label=label)
    ax.axhline(1, color=MUTED, ls=":", lw=1)
    ax.text(10, 1.01, "Failure (wear = 1)", fontsize=8, color=MUTED)
    ax.set_xlabel("Hours from now"); ax.set_ylabel("Simulated wear"); ax.set_ylim(0, 1.08)
    ax.set_title("What-if simulation for the Air Compressor (MTR-103)", loc="left", fontsize=11)
    ax.legend(frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.18), ncol=2, fontsize=8.5)
    fig.savefig(FIG_DIR / "what_if.png"); plt.close(fig)


if __name__ == "__main__":
    main()
