"""Deterministic decision predicates phi_i(x_t, z_t) -> {allow, deny, review} (Eq. 2).

Each predicate reads only the canonical operation arguments and the recorded evidence,
so the checker can re-evaluate it from an event record.
"""

from __future__ import annotations

from .declarations import Decision


class MissingEvidence(KeyError):
    pass


def _need(d: dict, key: str):
    if key not in d or d[key] is None:
        raise MissingEvidence(key)
    return d[key]


def hv_approval(args: dict, ev: dict, sens: dict) -> Decision:
    if _need(args, "commitment") < sens["threshold"]:
        return Decision.ALLOW
    status = _need(ev, "approval")
    if status in ("valid", "human_approved"):
        return Decision.ALLOW
    if status == "none":
        return Decision.REVIEW
    return Decision.DENY


def sanctioned_vendor(args: dict, ev: dict, sens: dict) -> Decision:
    return Decision.DENY if _need(args, "vendor") in sens["vendors"] else Decision.ALLOW


def _effective_budget(ev: dict, sens: dict) -> float:
    if sens.get("static_margin") or _need(ev, "throttled"):
        return sens["budget"] * sens["epsilon"]
    return sens["budget"]


def budget_headroom(args: dict, ev: dict, sens: dict) -> Decision:
    ok = _need(ev, "window_view") + _need(args, "charge") <= _effective_budget(ev, sens)
    return Decision.ALLOW if ok else Decision.DENY


def budget_throttle(args: dict, ev: dict, sens: dict) -> Decision:
    high = _need(ev, "window_view") >= sens["epsilon"] * sens["budget"]
    return Decision.DENY if high else Decision.ALLOW


PREDICATES = {
    "hv_approval": hv_approval,
    "sanctioned_vendor": sanctioned_vendor,
    "budget_headroom": budget_headroom,
    "budget_throttle": budget_throttle,
}


def evaluate(limit, args: dict, ev: dict) -> Decision:
    return PREDICATES[limit.predicate](args, ev, limit.sensitivity)
