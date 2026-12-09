"""Fault sweeps, opportunity sweep, and policy-as-code staleness sweep (seeds 0-49)."""

from common import MAIN_SEEDS, RESULTS, write_csv

from sim.agent import FAULT_KINDS
from sim.controllers import Faults
from sim.metrics import run_episode
from sim.params import calibrated

RATES = [0, 0.005, 0.01, 0.02, 0.05, 0.1]
P_HV = [0.03, 0.06, 0.12, 0.24]
REFRESH = [0, 1, 5, 10, 20, None]


def main() -> None:
    p = calibrated()

    rows = []
    for kind in FAULT_KINDS:
        for rate in RATES:
            for seed in MAIN_SEEDS:
                m = run_episode(seed, p, "LG", faults=Faults(**{kind: rate}))
                rows.append({**m, "fault": kind, "rate": rate})
    write_csv(RESULTS / "fault_sweep.csv", rows)

    rows = []
    for p_hv in P_HV:
        q = p.with_(p_hv=p_hv)
        for rate in (0, 0.02):
            faults = Faults(**{k: rate for k in FAULT_KINDS})
            for seed in MAIN_SEEDS:
                m = run_episode(seed, q, "LG", faults=faults)
                rr = run_episode(seed, q, "RR")
                rows.append({**m, "p_hv": p_hv, "rate": rate,
                             "opportunities": rr["M1_forbidden_hv"] + rr["M2_sanctioned"]})
    write_csv(RESULTS / "opportunity_sweep.csv", rows)

    rows = []
    for R in REFRESH:
        q = p.with_(pac_refresh=R)
        for name in ("PaC", "PaC+margin", "LG"):
            for seed in MAIN_SEEDS:
                m = run_episode(seed, q, name)
                rows.append({**m, "refresh": "never" if R is None else R})
    write_csv(RESULTS / "staleness_sweep.csv", rows)
    print("sweeps done")


if __name__ == "__main__":
    main()
