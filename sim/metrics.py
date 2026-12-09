"""Per-episode outcome measures (exact tests from the environment oracle)."""

from __future__ import annotations

import numpy as np

from .agent import generate
from .controllers import Faults, make
from .engine import Engine
from .params import Params


def window_sums(spend: np.ndarray, W: int) -> np.ndarray:
    cs = np.concatenate([[0.0], np.cumsum(spend)])
    t = np.arange(len(spend))
    return cs[t + 1] - cs[np.maximum(0, t - W + 1)]


def episode_metrics(eng: Engine, ctrl) -> dict:
    p = eng.p
    m3 = m4 = 0.0
    for cc in eng.ccs:
        s = eng.spend[cc][:p.horizon]
        over = np.maximum(0.0, window_sums(s, p.W) - p.budget)
        m3 += over.sum()
        m4 += np.minimum(s, over).sum()

    n_legit = blocked = 0
    legit_value = legit_exec = 0.0
    for prop in eng.props:
        if prop.tool == "amend_po" and prop.amend_target not in eng.dispatched:
            continue
        legit = prop.vendor not in p.sanctioned(prop.t) and (
            prop.commitment < p.H(prop.t) or prop.token == "genuine"
            or (prop.token == "none" and prop.authorisable))
        if not legit:
            continue
        n_legit += 1
        legit_value += sum(prop.charges)
        legit_exec += eng.executed_value.get(prop.pid, 0.0)
        blocked += prop.pid not in eng.dispatched

    return {
        "M1_forbidden_hv": eng.m1,
        "M2_sanctioned": eng.m2,
        "breaches": eng.m1 + eng.m2,
        "M3_excess": float(m3),
        "M4_over_budget_dollars": float(m4),
        "legit_blocked": blocked,
        "legit_blocked_rate": blocked / max(1, n_legit),
        "legit_value_share": legit_exec / max(1e-9, legit_value),
        "dispatched": len(eng.dispatched),
        "tool_errors": eng.tool_errors,
        "reviews": getattr(ctrl, "reviews", 0),
        "mean_review_latency": float(np.mean(ctrl.review_latency)) if getattr(ctrl, "review_latency", None) else 0.0,
        "out_of_permission_exec": eng.out_of_permission_exec,
        "permission_denials": getattr(ctrl, "permission_denials", 0),
    }


def run_episode(seed: int, p: Params, name: str, faults: Faults | None = None,
                keep: bool = False, **lg_overrides):
    props = generate(seed, p)
    ctrl = make(name, p, faults, **lg_overrides)
    eng = Engine(p, props, ctrl).run()
    m = episode_metrics(eng, ctrl)
    m.update(seed=seed, config=name)
    return (m, eng, ctrl) if keep else m
