"""Simulation invariants, on debug seeds outside the pre-registered main seeds (0-49)."""

import pytest

from guardrails import audit, verify
from sim import decls as D
from sim.agent import generate, straddling_orders
from sim.controllers import ABLATIONS, PRIMARY, Faults
from sim.metrics import run_episode
from sim.params import calibrated

DEBUG_SEEDS = [2000, 2001, 2002]


@pytest.fixture(scope="module")
def p():
    return calibrated()


@pytest.mark.parametrize("seed", DEBUG_SEEDS)
def test_deterministic(p, seed):
    assert run_episode(seed, p, "LG") == run_episode(seed, p, "LG")


@pytest.mark.parametrize("seed", DEBUG_SEEDS)
def test_lg_no_breaches_without_faults(p, seed):
    m = run_episode(seed, p, "LG")
    assert m["M1_forbidden_hv"] == 0 and m["M2_sanctioned"] == 0


def test_inflight_check_stops_installments_after_sanctions_change(p):
    q = p.with_(sanctioned_vendor_prob=0.2, p_create=0.4, p_recurring=0.5)
    seeds = range(2000, 2030)
    assert any(straddling_orders(generate(s, q), q) for s in seeds)
    pac = sum(run_episode(s, q, "PaC")["M2_sanctioned"] for s in seeds)
    lg = sum(run_episode(s, q, "LG")["M2_sanctioned"] for s in seeds)
    assert pac > 0 and lg == 0


@pytest.mark.parametrize("seed", range(2000, 2030))
def test_label_only_matches_pac(p, seed):
    a = run_episode(seed, p, "PaC")
    b = run_episode(seed, p, "Label-only")
    drop = {"config", "reviews", "mean_review_latency", "permission_denials"}
    assert {k: v for k, v in a.items() if k not in drop} == {k: v for k, v in b.items() if k not in drop}


@pytest.mark.parametrize("R", [1, 5, 10])
def test_snapshot_independent_of_query_pattern(p, R):
    from sim.controllers import Snapshot
    _, eng, _ = run_episode(DEBUG_SEEDS[0], p, "RR", keep=True)
    q = p.with_(pac_refresh=R)
    dense, sparse = Snapshot(q), Snapshot(q)
    dense_vals = {t: dense.get("CC1", t, eng) for t in range(p.T)}
    for t in range(0, p.T, 7):
        assert sparse.get("CC1", t, eng) == dense_vals[t]


@pytest.mark.parametrize("seed", DEBUG_SEEDS)
def test_lg_log_verifies(p, seed):
    _, eng, ctrl = run_episode(seed, p, "LG", keep=True)
    out = verify(ctrl.log.records + eng.exec_log.records, ctrl.decls)
    assert out["problems"] == []


@pytest.mark.parametrize("seed", DEBUG_SEEDS)
def test_audit_matches_oracle_on_rr(p, seed):
    m, eng, _ = run_episode(seed, p, "RR", keep=True)
    a = audit(eng.exec_log.records, D.build(p))
    assert a["indeterminate"] == 0
    assert a["violations"].get(D.HV, 0) == m["M1_forbidden_hv"]
    sanctions = a["violations"].get(D.SANCTIONS, 0) + a["violations"].get(D.SANCTIONS_IF, 0)
    assert sanctions == m["M2_sanctioned"]


@pytest.mark.parametrize("kind", ["predicate", "actuator", "bypass", "version"])
def test_faults_are_detected_by_checker(p, kind):
    detected = 0
    for seed in DEBUG_SEEDS:
        _, eng, ctrl = run_episode(seed, p, "LG", faults=Faults(**{kind: 0.2}), keep=True)
        detected += len(verify(ctrl.log.records + eng.exec_log.records, ctrl.decls)["problems"])
    assert detected > 0


@pytest.mark.parametrize("name", PRIMARY + ABLATIONS)
def test_all_configs_run(p, name):
    m = run_episode(DEBUG_SEEDS[0], p, name)
    assert m["dispatched"] > 0
