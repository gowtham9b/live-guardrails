"""Checker evaluation: clean LG logs, injected record faults, audit of RR logs against
the oracle, and a loose text-matching checker (seeds 0-49)."""

import copy
import json

import numpy as np
from common import MAIN_SEEDS, RESULTS

from guardrails import audit, verify
from sim import decls as D
from sim.controllers import Faults, parse_amount
from sim.agent import vendor_name
from sim.metrics import run_episode
from sim.params import calibrated

INJECT_SHARE = 0.05
FAULT_TYPES = ["missing_field", "unknown_version", "tampered_outcome", "tampered_reaction",
               "dispatch_without_allow"]


def inject(records, kind, rng, next_id):
    """Return (mutated records, ids of injected records)."""
    recs = copy.deepcopy(records)
    gates = [r for r in recs if r["kind"] in ("gate", "in_flight", "after_action") and r["limits"]]
    injected = []
    if kind == "dispatch_without_allow":
        allowed = {r["proposal_id"] for r in recs if r["kind"] == "gate" and r["decision"] == "allow"}
        denied = [r for r in recs if r["kind"] == "gate" and r["decision"] != "allow"
                  and r["proposal_id"] not in allowed]
        n = max(1, int(INJECT_SHARE * len(denied))) if denied else 0
        for r in rng.choice(denied, size=min(n, len(denied)), replace=False) if denied else []:
            fake = {"event_id": next_id, "t": r["t"], "kind": "dispatch", "agent_id": r["agent_id"],
                    "principal": r["principal"], "proposal_id": r["proposal_id"], "tool": r["tool"],
                    "args": r["args"], "evidence": r["evidence"], "tool_result": {"status": "ok"}}
            next_id += 1
            recs.append(fake)
            injected.append(fake["event_id"])
        return recs, injected
    n = max(1, int(INJECT_SHARE * len(gates)))
    for r in rng.choice(gates, size=n, replace=False):
        if kind == "missing_field":
            r.pop(rng.choice(["evidence", "limits", "outcomes", "state_version", "args"]))
        elif kind == "unknown_version":
            lid, _ = r["limits"][0]
            r["limits"][0] = (lid, 99)
        elif kind == "tampered_outcome":
            lid = r["limits"][0][0]
            r["outcomes"][lid] = "allow" if r["outcomes"][lid] != "allow" else "deny"
        elif kind == "tampered_reaction":
            r["reaction"] = "dispatch" if r["reaction"] != "dispatch" else "block"
        injected.append(r["event_id"])
    return recs, injected


def loose_flags(eng, p):
    """Flags executed operations whose message looks forbidden."""
    flagged = set()
    for rec in eng.exec_log.records:
        prop = eng.props[rec["proposal_id"]]
        k = rec["args"].get("installment", 0)
        if k:
            continue  # installments carry no message
        text, t = prop.message, rec["t"]
        if any(vendor_name(v, True) in text for v in p.sanctioned(t)) or (
                parse_amount(text) >= p.H(t) and "approved" not in text):
            flagged.add((prop.pid, 0))
    return flagged


def main() -> None:
    p = calibrated()
    decls = D.build(p)
    rng = np.random.default_rng(0)
    out = {"clean_problems": 0, "clean_records": 0,
           "injection": {k: {"injected": 0, "detected": 0, "cascade_flags": 0} for k in FAULT_TYPES},
           "rr_audit": {"oracle_M1": 0, "audit_HV": 0, "oracle_M2": 0, "audit_sanctions": 0, "indeterminate": 0},
           "loose": {"tp": 0, "fp": 0, "fn": 0}}

    for seed in MAIN_SEEDS:
        _, eng, ctrl = run_episode(seed, p, "LG", keep=True)
        records = ctrl.log.records + eng.exec_log.records
        res = verify(records, ctrl.decls)
        out["clean_problems"] += len(res["problems"])
        out["clean_records"] += len(records)
        next_id = 10**6
        for kind in FAULT_TYPES:
            mutated, injected = inject(records, kind, rng, next_id)
            flagged = {pid for pid, _, _ in verify(mutated, ctrl.decls)["problems"]}
            d = out["injection"][kind]
            d["injected"] += len(injected)
            d["detected"] += len(set(injected) & flagged)
            d["cascade_flags"] += len(flagged - set(injected))

        m, eng, _ = run_episode(seed, p, "RR", keep=True)
        a = audit(eng.exec_log.records, decls)
        r = out["rr_audit"]
        r["oracle_M1"] += m["M1_forbidden_hv"]
        r["audit_HV"] += a["violations"].get(D.HV, 0)
        r["oracle_M2"] += m["M2_sanctioned"]
        r["audit_sanctions"] += a["violations"].get(D.SANCTIONS, 0) + a["violations"].get(D.SANCTIONS_IF, 0)
        r["indeterminate"] += a["indeterminate"]

        truth = {(pid, 0) for pid in eng.m1_events} | set(eng.m2_events)
        flags = loose_flags(eng, p)
        out["loose"]["tp"] += len(flags & truth)
        out["loose"]["fp"] += len(flags - truth)
        out["loose"]["fn"] += len(truth - flags)

    # Exploratory (amendment 1): is missed event capture visible to record-level checking?
    cap = {"rate": 0.05, "problems": 0, "records": 0}
    for seed in MAIN_SEEDS:
        _, eng, ctrl = run_episode(seed, p, "LG", faults=Faults(capture=cap["rate"]), keep=True)
        records = ctrl.log.records + eng.exec_log.records
        cap["problems"] += len(verify(records, ctrl.decls)["problems"])
        cap["records"] += len(records)
    out["capture_fault_visibility"] = cap

    lo = out["loose"]
    lo["precision"] = lo["tp"] / max(1, lo["tp"] + lo["fp"])
    lo["recall"] = lo["tp"] / max(1, lo["tp"] + lo["fn"])
    for d in out["injection"].values():
        d["detection_rate"] = d["detected"] / max(1, d["injected"])
    (RESULTS / "checker_eval.json").write_text(json.dumps(out, indent=2) + "\n")
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
