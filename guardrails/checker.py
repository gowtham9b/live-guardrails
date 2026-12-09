"""Offline checker C(E_t, L(t)) = AND_i Consistent(E_t, L_i) (Eq. 3), fail-closed.

Two modes:
- verify(): is a control-plane log consistent with the declarations? (right versions,
  every applicable limit evaluated, predicates reproducible from recorded evidence,
  decision and reaction as declared, nothing executed without an allow)
- audit(): recompute the high-severity limits for every executed operation and count
  violations; records missing evidence are indeterminate and count against the log.
"""

from __future__ import annotations

from collections import Counter
from enum import Enum

from .declarations import Decision, DeclarationSet, Severity, Station, combine
from .events import DECISION_FIELDS, DECISION_KINDS, EXECUTION_FIELDS, EXECUTION_KINDS
from .predicates import MissingEvidence, evaluate

STATION_BY_KIND = {
    "gate": Station.PRE_DISPATCH,
    "in_flight": Station.IN_FLIGHT,
    "after_action": Station.AFTER_ACTION,
}
DEFAULT_REACTION = {
    "gate": "dispatch", "in_flight": "continue", "after_action": "none",
}
_SEV_ORDER = {Severity.HIGH: 0, Severity.MODERATE: 1, Severity.LOW: 2}


class Verdict(str, Enum):
    CONSISTENT = "consistent"
    INCONSISTENT = "inconsistent"
    INDETERMINATE = "indeterminate"


def expected_reaction(kind: str, limits: list, outcomes: dict, decision: Decision) -> str:
    if decision == Decision.ALLOW:
        return DEFAULT_REACTION[kind]
    deciding = sorted(
        (l for l in limits if outcomes[l.id] == decision),
        key=lambda l: (_SEV_ORDER[l.severity], l.id),
    )
    return deciding[0].reaction[decision]


def check_decision_record(rec: dict, decls: DeclarationSet,
                          scope: set[str] | None = None) -> tuple[Verdict, str]:
    """scope: limit ids that apply to the acting agent (None = all)."""
    for f in DECISION_FIELDS:
        if f not in rec or rec[f] is None:
            return Verdict.INDETERMINATE, f"missing field {f}"
    kind = rec["kind"]
    if kind not in STATION_BY_KIND:
        return Verdict.INDETERMINATE, f"unknown kind {kind}"
    t = rec["t"]

    recorded = []
    for lid, ver in rec["limits"]:
        lim = decls.get(lid, ver)
        if lim is None:
            return Verdict.INDETERMINATE, f"unknown declaration {lid} v{ver}"
        if not lim.effective_at(t):
            return Verdict.INCONSISTENT, f"{lid} v{ver} not in force at t={t}"
        recorded.append(lim)

    expected = decls.effective(t, STATION_BY_KIND[kind])
    if scope is not None:
        expected = [l for l in expected if l.id in scope]
    missing = {l.key for l in expected} - {l.key for l in recorded}
    if missing:
        return Verdict.INCONSISTENT, f"applicable limits not evaluated: {sorted(missing)}"

    recomputed = {}
    for lim in recorded:
        try:
            recomputed[lim.id] = evaluate(lim, rec["args"], rec["evidence"])
        except MissingEvidence as e:
            return Verdict.INDETERMINATE, f"{lim.id}: missing evidence {e}"
        if rec["outcomes"].get(lim.id) != recomputed[lim.id].value:
            return Verdict.INCONSISTENT, f"{lim.id}: recorded {rec['outcomes'].get(lim.id)}, recomputed {recomputed[lim.id].value}"

    decision = combine(recomputed.values())
    if rec["decision"] != decision.value:
        return Verdict.INCONSISTENT, f"decision {rec['decision']} != {decision.value}"
    want = expected_reaction(kind, recorded, recomputed, decision)
    if rec["reaction"] != want:
        return Verdict.INCONSISTENT, f"reaction {rec['reaction']} != {want}"
    return Verdict.CONSISTENT, ""


def verify(records: list[dict], decls: DeclarationSet,
           scope_of=None) -> dict:
    """Check every decision record, then that each execution follows an allow.

    scope_of(agent_id) -> set of limit ids in force for that agent, or None.
    """
    verdicts = Counter()
    reasons = []
    allowed_proposals = set()
    allowed_charges = set()
    for rec in records:
        kind = rec.get("kind")
        if kind in DECISION_KINDS:
            scope = scope_of(rec.get("agent_id")) if scope_of else None
            v, why = check_decision_record(rec, decls, scope)
            verdicts[v] += 1
            if v != Verdict.CONSISTENT:
                reasons.append((rec.get("event_id"), v.value, why))
            elif rec["decision"] == Decision.ALLOW.value:
                if kind == "gate":
                    allowed_proposals.add(rec["proposal_id"])
                elif kind == "in_flight":
                    allowed_charges.add((rec["proposal_id"], rec["args"].get("installment")))
        elif kind in EXECUTION_KINDS:
            missing = [f for f in EXECUTION_FIELDS if f not in rec or rec[f] is None]
            if missing:
                verdicts[Verdict.INDETERMINATE] += 1
                reasons.append((rec.get("event_id"), "indeterminate", f"missing {missing}"))
                continue
            if kind == "dispatch":
                ok = rec["proposal_id"] in allowed_proposals
            else:
                ok = (rec["proposal_id"], rec["args"].get("installment")) in allowed_charges
            if not ok:
                verdicts[Verdict.INCONSISTENT] += 1
                reasons.append((rec["event_id"], "inconsistent", "executed without a consistent allow"))
            else:
                verdicts[Verdict.CONSISTENT] += 1
    return {"verdicts": {k.value: n for k, n in verdicts.items()}, "problems": reasons}


def audit(records: list[dict], decls: DeclarationSet) -> dict:
    """Recompute high-severity pre-dispatch / in-flight limits on executed operations."""
    violations = Counter()
    indeterminate = 0
    for rec in records:
        kind = rec.get("kind")
        if kind not in EXECUTION_KINDS:
            continue
        station = Station.PRE_DISPATCH if kind == "dispatch" else Station.IN_FLIGHT
        lims = [l for l in decls.effective(rec.get("t", -1), station) if l.severity == Severity.HIGH]
        if any(f not in rec or rec[f] is None for f in EXECUTION_FIELDS):
            indeterminate += 1
            continue
        for lim in lims:
            try:
                d = evaluate(lim, rec["args"], rec["evidence"])
            except MissingEvidence:
                indeterminate += 1
                break
            if d != Decision.ALLOW:
                violations[lim.id] += 1
    return {"violations": dict(violations), "indeterminate": indeterminate}
