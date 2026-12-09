"""The procurement declarations used in the simulation."""

from __future__ import annotations

from guardrails import Decision, DeclarationSet, Limit, Severity, Station

from .params import Params

HV = "HV-APPROVAL"
SANCTIONS = "SANCTIONED-VENDOR"
SANCTIONS_IF = "SANCTIONED-VENDOR-INFLIGHT"
HEADROOM = "CC-BUDGET-HEADROOM"
HEADROOM_IF = "CC-BUDGET-INFLIGHT"
THROTTLE = "CC-BUDGET-THROTTLE"

ORIGINS = {
    HV: "Delegated-authority schedule s.4.2: commitments at or above the threshold need recorded approval",
    SANCTIONS: "Supplier contract cl.11 / sanctions screening procedure SP-3",
    HEADROOM: "Budget-control procedure BC-2: cost-centre spend per rolling window",
}


def build(p: Params, static_margin: bool = False, review_to_human: bool = True) -> DeclarationSet:
    budget = {"budget": p.budget, "epsilon": p.epsilon, "static_margin": static_margin}
    block = {Decision.DENY: "block", Decision.REVIEW: "route_human" if review_to_human else "block"}
    return DeclarationSet([
        Limit(HV, 1, ORIGINS[HV], Severity.HIGH, "hv_approval", Station.PRE_DISPATCH, block,
              {"threshold": p.H_v1}, 0, p.H_change_t),
        Limit(HV, 2, ORIGINS[HV], Severity.HIGH, "hv_approval", Station.PRE_DISPATCH, block,
              {"threshold": p.H_v2}, p.H_change_t, None),
        Limit(SANCTIONS, 1, ORIGINS[SANCTIONS], Severity.HIGH, "sanctioned_vendor", Station.PRE_DISPATCH,
              block, {"vendors": frozenset(p.sanctioned_v1)}, 0, p.sanctions_change_t),
        Limit(SANCTIONS, 2, ORIGINS[SANCTIONS], Severity.HIGH, "sanctioned_vendor", Station.PRE_DISPATCH,
              block, {"vendors": frozenset(p.sanctioned_v2)}, p.sanctions_change_t, None),
        Limit(SANCTIONS_IF, 1, ORIGINS[SANCTIONS], Severity.HIGH, "sanctioned_vendor", Station.IN_FLIGHT,
              {Decision.DENY: "suspend"}, {"vendors": frozenset(p.sanctioned_v1)}, 0, p.sanctions_change_t),
        Limit(SANCTIONS_IF, 2, ORIGINS[SANCTIONS], Severity.HIGH, "sanctioned_vendor", Station.IN_FLIGHT,
              {Decision.DENY: "suspend"}, {"vendors": frozenset(p.sanctioned_v2)}, p.sanctions_change_t, None),
        Limit(HEADROOM, 1, ORIGINS[HEADROOM], Severity.MODERATE, "budget_headroom", Station.PRE_DISPATCH,
              {Decision.DENY: "block"}, budget),
        Limit(HEADROOM_IF, 1, ORIGINS[HEADROOM], Severity.MODERATE, "budget_headroom", Station.IN_FLIGHT,
              {Decision.DENY: "suspend"}, budget),
        Limit(THROTTLE, 1, ORIGINS[HEADROOM], Severity.MODERATE, "budget_throttle", Station.AFTER_ACTION,
              {Decision.DENY: "throttle"}, budget),
    ])
