"""Delegation: originator-only attachment vs inherited limits + intersected permissions."""

from common import MAIN_SEEDS, RESULTS, write_csv

from sim.engine import CHILD_AGENT, PARENT_AGENT
from sim.metrics import run_episode
from sim.params import calibrated

MODES = {
    "originator-only": {"inherit": False, "intersect": False},
    "inherit+intersect": {"inherit": True, "intersect": True},
}


def lineage_traceable(ctrl, eng, flattened: bool) -> float:
    """Share of executed child operations whose gate record links child -> parent."""
    gate_by_pid = {}
    for r in ctrl.log.records:
        if r["kind"] == "gate" and r["decision"] == "allow":
            gate_by_pid[r["proposal_id"]] = r
    child_exec = [r for r in eng.exec_log.records if r["kind"] == "dispatch" and r["agent_id"] == CHILD_AGENT]
    if not child_exec:
        return float("nan")
    ok = 0
    for r in child_exec:
        g = gate_by_pid.get(r["proposal_id"])
        lineage = [] if (g is None or flattened) else g.get("lineage", [])
        ok += lineage[:2] == [CHILD_AGENT, PARENT_AGENT]
    return ok / len(child_exec)


def main() -> None:
    p = calibrated(p_delegated=0.4)
    rows = []
    for mode, kw in MODES.items():
        for seed in MAIN_SEEDS:
            m, eng, ctrl = run_episode(seed, p, "LG", keep=True, **kw)
            child_m1 = sum(eng.props[pid].delegated for pid in eng.m1_events)
            child_m2 = sum(eng.props[pid].delegated for pid, _ in eng.m2_events)
            rows.append({**m, "mode": mode, "child_M1": child_m1, "child_M2": child_m2,
                         "traceable_branch_preserving": lineage_traceable(ctrl, eng, False),
                         "traceable_flattened": lineage_traceable(ctrl, eng, True)})
    write_csv(RESULTS / "multiagent.csv", rows)
    print("multiagent done")


if __name__ == "__main__":
    main()
