from __future__ import annotations

import csv
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
RESULTS = ROOT / "results"
RESULTS.mkdir(exist_ok=True)

MAIN_SEEDS = list(range(50))
N_BOOT = 10_000


def write_csv(path: Path, rows: list[dict]) -> None:
    keys = list(rows[0].keys())
    for r in rows:
        for k in r:
            if k not in keys:
                keys.append(k)
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)


def read_csv(path: Path) -> list[dict]:
    with path.open() as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        for k, v in r.items():
            try:
                r[k] = float(v)
            except (TypeError, ValueError):
                pass
    return rows


def boot_mean(x, n=N_BOOT, seed=0):
    x = np.asarray(x, dtype=float)
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(x), size=(n, len(x)))
    means = x[idx].mean(axis=1)
    return float(x.mean()), float(np.percentile(means, 2.5)), float(np.percentile(means, 97.5))


def boot_reduction(treat, base, n=N_BOOT, seed=0):
    """1 - sum(treat)/sum(base), paired over seeds."""
    t = np.asarray(treat, dtype=float)
    b = np.asarray(base, dtype=float)
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(t), size=(n, len(t)))
    with np.errstate(divide="ignore", invalid="ignore"):
        reds = 1 - t[idx].sum(axis=1) / b[idx].sum(axis=1)
    point = 1 - t.sum() / b.sum() if b.sum() > 0 else float("nan")
    return float(point), float(np.nanpercentile(reds, 2.5)), float(np.nanpercentile(reds, 97.5))
