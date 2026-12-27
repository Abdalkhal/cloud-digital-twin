"""Figures for the ML models on the 60 held-out motors.

Rebuilds the same dataset as ml/train.py (300 runs, seed 42, split by motor 240/60),
loads the trained models from models/ and draws:
  run_to_failure.png, wear_estimate.png, rul_error_by_life.png, feature_importance.png

Run from the repository root after training:  python evaluation/model_figures.py
"""
import json

import joblib
import numpy as np

from _setup import BLUE, FIG_DIR, INK, MUTED, ORANGE, RED, RES_DIR, ROOT, style
from ml.train import build_dataset, simulate_run
from twin.physics import TEMP_WARNING, VIB_CRITICAL, VIB_WARNING

plt = style()
M = ROOT / "models"


def main():
    d = build_dataset(300, 42)
    test = d["run"] >= 240
    wear_m, rul_m = (joblib.load(M / f"{n}_model.joblib") for n in ("wear", "rul"))
    X, wear, rul = d["X"][test], d["wear"][test], d["rul"][test]
    wear_p = wear_m.predict(X)
    rul_p = np.clip(rul_m.predict(X), 0, 1500)
    out = {}

    # wear: estimate vs truth
    fig, ax = plt.subplots(figsize=(5.2, 4.4))
    ax.scatter(wear, wear_p, s=3, alpha=.25, color=BLUE, linewidths=0)
    ax.plot([0, 1], [0, 1], color=INK, lw=1.2, ls="--", label="Perfect estimate")
    ax.set_xlabel("True wear (hidden state, 0 = new, 1 = failed)")
    ax.set_ylabel("Estimated wear")
    ax.set_title("Wear estimator on 60 unseen motors", loc="left", fontsize=11)
    ax.legend(frameon=False, loc="upper left")
    fig.savefig(FIG_DIR / "wear_estimate.png"); plt.close(fig)

    # RUL error grouped by true remaining life
    edges = [0, 100, 200, 300, 500, 750, 1000, 1500]
    labels, mae = [], []
    for lo, hi in zip(edges[:-1], edges[1:]):
        s = (rul >= lo) & (rul < hi)
        labels.append(f"{lo}–{hi}")
        mae.append(float(np.abs(rul_p[s] - rul[s]).mean()))
    out["rul_mae_by_true_rul_h"] = dict(zip(labels, [round(m, 1) for m in mae]))
    fig, ax = plt.subplots(figsize=(6.4, 3.6))
    bars = ax.bar(labels, mae, color=BLUE, width=0.7)
    for b, v in zip(bars, mae):
        ax.text(b.get_x() + b.get_width() / 2, v + 4, f"{v:.0f}", ha="center", fontsize=9, color=INK)
    ax.set_xlabel("True remaining useful life (hours)")
    ax.set_ylabel("Mean absolute error (hours)")
    ax.set_title("RUL error shrinks as the motor approaches failure", loc="left", fontsize=11)
    ax.grid(axis="x", visible=False)
    fig.savefig(FIG_DIR / "rul_error_by_life.png"); plt.close(fig)

    # feature importance (from the stored model report)
    fi = json.loads((M / "metrics.json").read_text())["feature_importance"][:8][::-1]
    fig, ax = plt.subplots(figsize=(6, 3.4))
    ax.barh([f["feature"] for f in fi], [f["importance"] for f in fi], color=BLUE, height=0.6)
    for i, f in enumerate(fi):
        ax.text(f["importance"] + 0.01, i, f"{f['importance']:.2f}", va="center", fontsize=9)
    ax.set_xlabel("Permutation importance (drop in R² when shuffled)")
    ax.set_title("What the RUL model relies on (top 8 of 14 features)", loc="left", fontsize=11)
    ax.grid(axis="y", visible=False)
    fig.savefig(FIG_DIR / "feature_importance.png"); plt.close(fig)

    # one motor from near-new to failure
    rng = np.random.default_rng(5)
    for _ in range(50):
        readings, w, faults, life = simulate_run(rng)
        if not any(faults) and 900 < life < 2500:
            break
    t = np.arange(life)
    fig, axs = plt.subplots(3, 1, figsize=(6.6, 6.2), sharex=True)
    axs[0].plot(t, w, color=BLUE, lw=1.5); axs[0].set_ylabel("Hidden wear")
    axs[1].plot(t, [r["vibration"] for r in readings], color=BLUE, lw=.6)
    axs[1].axhline(VIB_WARNING, color=ORANGE, ls="--", lw=1.2)
    axs[1].axhline(VIB_CRITICAL, color=RED, ls="--", lw=1.2)
    axs[1].text(5, VIB_WARNING + .15, "ISO warning 4.5", fontsize=8, color=MUTED)
    axs[1].text(5, VIB_CRITICAL + .15, "ISO critical 7.1", fontsize=8, color=MUTED)
    axs[1].set_ylabel("Vibration (mm/s)")
    axs[2].plot(t, [r["temperature"] for r in readings], color=BLUE, lw=.6)
    axs[2].axhline(TEMP_WARNING, color=ORANGE, ls="--", lw=1.2)
    axs[2].text(5, TEMP_WARNING + 1, "Warning 85 °C", fontsize=8, color=MUTED)
    axs[2].set_ylabel("Temperature (°C)"); axs[2].set_xlabel("Operating hours")
    axs[0].set_title(f"One simulated motor from near-new to failure ({life} h)", loc="left", fontsize=11)
    fig.savefig(FIG_DIR / "run_to_failure.png"); plt.close(fig)

    # life distribution of the 300 training runs
    rng = np.random.default_rng(42)
    lives = [simulate_run(rng)[3] for _ in range(300)]
    out["life_h"] = {"min": int(min(lives)), "median": int(np.median(lives)), "max": int(max(lives))}
    (RES_DIR / "model_figures.json").write_text(json.dumps(out, indent=1))
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
