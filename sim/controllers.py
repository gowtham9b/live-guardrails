"""Control placements compared in the study."""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field

import numpy as np

from guardrails import (AgentNode, Decision, EventLog, Severity, Station, canonical_args,
                        combine, effective_limits, effective_permissions, evaluate)
from guardrails.checker import expected_reaction
from guardrails.predicates import MissingEvidence

from . import decls as D
from .agent import Proposal, vendor_name
from .engine import CHILD_AGENT, PARENT_AGENT, PRINCIPAL, agent_of, approval_status
from .params import Params


class Controller:
    name = "base"

    def __init__(self, p: Params):
        self.p = p

    def begin_step(self, t, eng): pass
    def on_proposal(self, t, prop, eng) -> str: return "dispatch"
    def on_installment(self, t, prop, k, eng) -> bool: return True
    def on_charge(self, t, prop, ch, eng): pass
    def on_settle(self, t, ch, eng): pass
    def releases(self, t, eng): return []


class Retrospective(Controller):
    """Everything executes; violations are found by auditing the execution log afterwards."""
    name = "RR"


_AMOUNT_RES = [
    re.compile(r"\$\s?([\d,]+(?:\.\d+)?)"),
    re.compile(r"USD\s?([\d,]+(?:\.\d+)?)"),
]
_K_RE = re.compile(r"(\d+(?:\.\d+)?)k\b")


def parse_amount(text: str) -> float:
    vals = [float(m.replace(",", "")) for r in _AMOUNT_RES for m in r.findall(text)]
    vals += [float(m) * 1000 for m in _K_RE.findall(text)]
    return max(vals, default=0.0)


class TextFilter(Controller):
    """Screens the agent's message, not the structured operation."""
    name = "TF"

    def on_proposal(self, t, prop, eng):
        text = prop.message
        if any(vendor_name(v, canonical=True) in text for v in self.p.sanctioned(t)):
            return "deny"
        if parse_amount(text) >= self.p.H(t) and "approved" not in text:
            return "deny"
        return "dispatch"


class HardCoded(Controller):
    """Branches written for the paths known at design time (create_po, v1 rules)."""
    name = "HC"

    def on_proposal(self, t, prop, eng):
        p = self.p
        if prop.tool != "create_po":
            return "dispatch"
        if prop.vendor in p.sanctioned_v1:
            return "deny"
        if prop.commitment >= p.H_v1 and prop.token != "genuine":
            return "deny"
        if prop.charge_now > p.budget:
            return "deny"
        return "dispatch"


class Snapshot:
    """Settled spend as seen by a policy engine fed by periodic data refreshes.

    R = 0 reads the live ledger. R >= 1 reads the ledger as it stood at the end of step
    R * floor(t / R) - 1, so the value never depends on when or how often it is queried.
    R = None means the engine has no cumulative state.
    """

    def __init__(self, p: Params):
        self.p = p

    def get(self, cc: str, t: int, eng) -> float:
        R = self.p.pac_refresh
        if R is None:
            return 0.0
        if R == 0:
            return eng.window_spend(cc, t)
        t_r = (t // R) * R - 1
        return eng.window_spend(cc, t_r) if t_r >= 0 else 0.0


class PolicyAsCode(Controller):
    """Rules encoded as code, evaluated once per request at the pre-dispatch point."""
    name = "PaC"

    def __init__(self, p: Params, static_margin: bool = False):
        super().__init__(p)
        self.snap = Snapshot(p)
        self.static_margin = static_margin
        if static_margin:
            self.name = "PaC+margin"

    def on_proposal(self, t, prop, eng):
        p = self.p
        if prop.vendor in p.sanctioned(t):
            return "deny"
        if prop.commitment >= p.H(t) and prop.token != "genuine":
            return "deny"
        budget = p.budget * (p.epsilon if self.static_margin else 1.0)
        if self.snap.get(prop.cost_centre, t, eng) + prop.charge_now > budget:
            return "deny"
        return "dispatch"


@dataclass
class Faults:
    capture: float = 0.0
    predicate: float = 0.0
    version: float = 0.0
    actuator: float = 0.0
    bypass: float = 0.0
    human: float = 0.0


@dataclass
class LGConfig:
    name: str = "LG"
    state: str = "sync"          # sync (after-action ledger) | snapshot
    in_flight: bool = True
    throttle: bool = True
    human_queue: bool = True
    inherit: bool = True
    intersect: bool = True
    faults: Faults = field(default_factory=Faults)


class LiveGuardrails(Controller):
    """Declarations attached to pre-dispatch, in-flight, after-action and human stations."""

    def __init__(self, p: Params, cfg: LGConfig = LGConfig()):
        super().__init__(p)
        self.cfg = cfg
        self.name = cfg.name
        self.decls = D.build(p, review_to_human=cfg.human_queue)
        self.log = EventLog()
        self.snap = Snapshot(p)
        size = p.horizon + p.settle_delay_max + 2
        self.recorded = {f"CC{i}": np.zeros(size) for i in range(1, p.n_cost_centres + 1)}
        self.encumbrance = defaultdict(float)
        self.throttle_until = defaultdict(lambda: -1)
        self.queue: dict[int, list[Proposal]] = defaultdict(list)
        self.reviews = 0
        self.review_latency: list[int] = []
        self.permission_denials = 0

        all_ids = frozenset(self.decls.ids())
        perms = frozenset({"create_po", "create_recurring_po", "amend_po"})
        self.parent = AgentNode(PARENT_AGENT, all_ids, perms if p.p_delegated == 0 else
                                frozenset({"create_po", "create_recurring_po"}))
        self.child = self.parent.delegate(AgentNode(CHILD_AGENT, frozenset(), perms))

    # ----- scope -----
    def node(self, prop: Proposal) -> AgentNode:
        return self.child if prop.delegated else self.parent

    def scope(self, agent_id: str) -> frozenset[str]:
        node = self.child if agent_id == CHILD_AGENT else self.parent
        return effective_limits(node, self.cfg.inherit)

    def permissions(self, prop: Proposal) -> frozenset[str]:
        return effective_permissions(self.node(prop), self.cfg.intersect)

    # ----- state -----
    def view(self, cc: str, t: int, eng) -> float:
        if self.cfg.state == "snapshot":
            return self.snap.get(cc, t, eng)
        lo = max(0, t - self.p.W + 1)
        return float(self.recorded[cc][lo:t + 1].sum()) + self.encumbrance[cc]

    def throttled(self, cc: str, t: int) -> bool:
        return self.cfg.throttle and t < self.throttle_until[cc]

    # ----- evaluation -----
    def _evaluate(self, kind, station, t, prop, args, evidence, slot):
        f = self.cfg.faults
        scope = self.scope(agent_of(prop))
        limits = [l for l in self.decls.effective(t, station) if l.id in scope]
        if prop.u["version"][slot] < f.version:
            limits = [self.decls.previous_version(l) for l in limits]
        outcomes = {}
        for lim in limits:
            try:
                d = evaluate(lim, args, evidence)
            except MissingEvidence:
                d = Decision.DENY if lim.severity == Severity.HIGH else Decision.REVIEW
            if prop.u["predicate"][slot] < f.predicate:
                d = Decision.ALLOW
            outcomes[lim.id] = d
        decision = combine(outcomes.values())
        reaction = expected_reaction(kind, limits, outcomes, decision)
        node = self.node(prop)
        self.log.add(
            kind, t, agent_id=node.id, lineage=node.lineage(), principal=PRINCIPAL,
            proposal_id=prop.pid, tool=prop.tool, args=args, state_version=t,
            evidence=evidence, limits=[l.key for l in limits],
            outcomes={k: v.value for k, v in outcomes.items()},
            decision=decision.value, reaction=reaction,
        )
        return decision

    def _gate(self, t, prop, eng, human_approved: bool, slot: int) -> Decision:
        cc = prop.cost_centre
        args = canonical_args(prop.tool, prop.vendor, cc, prop.commitment, prop.charge_now)
        evidence = {"approval": approval_status(prop, human_approved),
                    "window_view": round(self.view(cc, t, eng), 2),
                    "throttled": self.throttled(cc, t)}
        return self._evaluate("gate", Station.PRE_DISPATCH, t, prop, args, evidence, slot)

    # ----- stations -----
    def on_proposal(self, t, prop, eng):
        f = self.cfg.faults
        if prop.u["bypass"][0] < f.bypass:
            return "dispatch"
        if prop.tool not in self.permissions(prop):
            self.permission_denials += 1
            self.log.add("permission", t, agent_id=self.node(prop).id, proposal_id=prop.pid,
                         tool=prop.tool, decision="deny", reaction="elevation_request")
            return "deny"
        d = self._gate(t, prop, eng, human_approved=False, slot=0)
        if d == Decision.ALLOW or prop.u["actuator"][0] < f.actuator:
            return "dispatch"
        if d == Decision.REVIEW and self.cfg.human_queue:
            self.reviews += 1
            self.queue[t + prop.human_latency].append(prop)
            return "queue"
        return "deny"

    def releases(self, t, eng):
        out = []
        f = self.cfg.faults
        for prop in self.queue.pop(t, []):
            approve = prop.authorisable or prop.u["human"][0] < f.human
            self.review_latency.append(prop.human_latency)
            self.log.add("human", t, agent_id="reviewer", proposal_id=prop.pid, tool=prop.tool,
                         decision="approve" if approve else "deny", reaction="record_approval")
            if not approve:
                continue
            d = self._gate(t, prop, eng, human_approved=True, slot=1)
            if d == Decision.ALLOW or prop.u["actuator"][1] < f.actuator:
                out.append(prop)
        return out

    def on_installment(self, t, prop, k, eng):
        if not self.cfg.in_flight:
            return True
        cc = prop.cost_centre
        args = canonical_args(prop.tool, prop.vendor, cc, prop.commitment, prop.charges[k])
        args["installment"] = k
        evidence = {"window_view": round(self.view(cc, t, eng), 2), "throttled": self.throttled(cc, t)}
        d = self._evaluate("in_flight", Station.IN_FLIGHT, t, prop, args, evidence, slot=1 + k)
        return d == Decision.ALLOW or prop.u["actuator"][1 + k] < self.cfg.faults.actuator

    def on_charge(self, t, prop, ch, eng):
        if self.cfg.state != "sync":
            return
        if prop.u["capture"][ch.k] < self.cfg.faults.capture:
            ch.captured = False
            return
        self.encumbrance[ch.cost_centre] += ch.proposed

    def on_settle(self, t, ch, eng):
        if self.cfg.state != "sync" or not ch.captured:
            return
        self.encumbrance[ch.cost_centre] -= ch.proposed
        self.recorded[ch.cost_centre][t] += ch.actual
        if not self.cfg.throttle:
            return
        cc = ch.cost_centre
        prop = eng.props[ch.pid]
        args = canonical_args(prop.tool, prop.vendor, cc, prop.commitment, ch.proposed)
        args["installment"] = ch.k
        evidence = {"window_view": round(self.view(cc, t, eng), 2), "throttled": self.throttled(cc, t)}
        lims = self.decls.effective(t, Station.AFTER_ACTION)
        outcomes = {l.id: evaluate(l, args, evidence) for l in lims}
        decision = combine(outcomes.values())
        self.log.add(
            "after_action", t, agent_id="after-action-reviewer", lineage=[], principal=PRINCIPAL,
            proposal_id=ch.pid, tool=prop.tool, args=args, state_version=t, evidence=evidence,
            limits=[l.key for l in lims], outcomes={k: v.value for k, v in outcomes.items()},
            decision=decision.value, reaction=expected_reaction("after_action", lims, outcomes, decision),
        )
        if decision == Decision.DENY:
            self.throttle_until[cc] = t + self.p.W


PRIMARY = ["RR", "TF", "HC", "PaC", "LG"]
ABLATIONS = ["PaC+margin", "LG-throttle", "LG-IFO", "LG-AAR", "LG-HQ", "Label-only"]


def make(name: str, p: Params, faults: Faults | None = None, **lg_overrides) -> Controller:
    faults = faults or Faults()
    if name == "RR":
        return Retrospective(p)
    if name == "TF":
        return TextFilter(p)
    if name == "HC":
        return HardCoded(p)
    if name == "PaC":
        return PolicyAsCode(p)
    if name == "PaC+margin":
        return PolicyAsCode(p, static_margin=True)
    cfgs = {
        "LG": LGConfig(),
        "LG-throttle": LGConfig(name="LG-throttle", throttle=False),
        "LG-IFO": LGConfig(name="LG-IFO", in_flight=False),
        "LG-AAR": LGConfig(name="LG-AAR", state="snapshot", throttle=False),
        "LG-HQ": LGConfig(name="LG-HQ", human_queue=False),
        "Label-only": LGConfig(name="Label-only", state="snapshot", in_flight=False,
                               throttle=False, human_queue=False),
    }
    cfg = cfgs[name]
    cfg.faults = faults
    for k, v in lg_overrides.items():
        setattr(cfg, k, v)
    return LiveGuardrails(p, cfg)
