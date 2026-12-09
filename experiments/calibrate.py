"""Fix the rolling-window budget B from uncontrolled spend on calibration seeds 1000-1009
(85th percentile of window spend over all cost centres and t >= W, nearest 1,000)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sim.agent import generate  # noqa: E402
from sim.controllers import Retrospective  # noqa: E402
from sim.engine import Engine  # noqa: E402
from sim.metrics import window_sums  # noqa: E402
from sim.params import CALIBRATION_FILE, Params  # noqa: E402

SEEDS = range(1000, 1010)


def main() -> None:
    p = Params()
    windows = []
    for seed in SEEDS:
        eng = Engine(p, generate(seed, p), Retrospective(p)).run()
        for cc in eng.ccs:
            windows.append(window_sums(eng.spend[cc][:p.horizon], p.W)[p.W:p.T])
    w = np.concatenate(windows)
    p85 = float(np.percentile(w, 85))
    budget = float(round(p85 / 1000) * 1000)
    out = {
        "budget": budget,
        "rule": "85th percentile of uncontrolled window spend, cost centres x t in [W, T), rounded to 1,000",
        "seeds": list(SEEDS),
        "n_points": int(w.size),
        "p50": float(np.percentile(w, 50)),
        "p85": p85,
        "p95": float(np.percentile(w, 95)),
        "share_above_budget": float((w > budget).mean()),
    }
    CALIBRATION_FILE.parent.mkdir(parents=True, exist_ok=True)
    CALIBRATION_FILE.write_text(json.dumps(out, indent=2) + "\n")
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
