"""Exploratory (Amendment 2): payments to a vendor sanctioned while a recurring order is in
progress, PaC vs LG, on seeds outside the main, calibration and test ranges."""

from common import RESULTS, write_csv

from sim.agent import generate, straddling_orders
from sim.metrics import run_episode
from sim.params import calibrated

EXPLORATORY_SEEDS = list(range(3000, 4000))


def main() -> None:
    p = calibrated()
    rows = []
    for seed in EXPLORATORY_SEEDS:
        n = straddling_orders(generate(seed, p), p)
        for name in ("PaC", "LG"):
            m = run_episode(seed, p, name)
            rows.append({**m, "seed": seed, "straddling_orders": n})
    write_csv(RESULTS / "exploratory_inflight_sanctions.csv", rows)
    print("exploratory in-flight sanctions done")


if __name__ == "__main__":
    main()
