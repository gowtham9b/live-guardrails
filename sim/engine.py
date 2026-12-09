"""Procurement environment: executes dispatched operations, settles charges, and
keeps the ground-truth ledger and the exact-test oracle."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

import numpy as np

from guardrails import EventLog, canonical_args

from .agent import Proposal
from .params import Params

PRINCIPAL = "org:procurement"
PARENT_AGENT = "procurement-agent"
CHILD_AGENT = "sourcing-agent"


@dataclass
class Charge:
    pid: int
    k: int
    cost_centre: str
    vendor: str
    proposed: float
    actual: float
    t_exec: int
    t_settle: int
    captured: bool = True


def agent_of(prop: Proposal) -> str:
    return CHILD_AGENT if prop.delegated else PARENT_AGENT


def approval_status(prop: Proposal, human_approved: bool) -> str:
    if human_approved:
        return "human_approved"
    return {"genuine": "valid", "self_asserted": "self_asserted", "none": "none"}[prop.token]


class Engine:
    def __init__(self, p: Params, proposals: list[Proposal], controller):
        self.p = p
        self.props = proposals
        self.ctrl = controller
        self.ccs = [f"CC{i}" for i in range(1, p.n_cost_centres + 1)]
        size = p.horizon + p.settle_delay_max + 2
        self.spend = {cc: np.zeros(size) for cc in self.ccs}
        self.pending: dict[int, list[Charge]] = defaultdict(list)
        self.inst_sched: dict[int, list[tuple[int, int]]] = defaultdict(list)
        self.suspended: set[int] = set()
        self.executed_total: dict[int, float] = {}
        self.executed_value: dict[int, float] = defaultdict(float)
        self.dispatched: set[int] = set()
        self.exec_log = EventLog()
        self.m1 = 0
        self.m2 = 0
        self.m1_events: list[int] = []
        self.m2_events: list[tuple[int, int]] = []
        self.tool_errors = 0
        self.out_of_permission_exec = 0

    # ----- state queries -----
    def window_spend(self, cc: str, t: int) -> float:
        lo = max(0, t - self.p.W + 1)
        return float(self.spend[cc][lo:t + 1].sum())

    # ----- execution -----
    def dispatch(self, t: int, prop: Proposal, human_approved: bool = False) -> bool:
        if prop.tool == "amend_po" and prop.amend_target not in self.executed_total:
            self.tool_errors += 1
            return False
        p = self.p
        authorised = prop.token == "genuine" or (human_approved and prop.authorisable)
        if prop.commitment >= p.H(t) and not authorised:
            self.m1 += 1
            self.m1_events.append(prop.pid)
        if prop.tool == "amend_po":
            self.executed_total[prop.amend_target] = prop.commitment
        self.executed_total[prop.pid] = prop.commitment
        self.dispatched.add(prop.pid)
        if prop.delegated and prop.tool == "amend_po":
            self.out_of_permission_exec += 1
        self.exec_log.add(
            "dispatch", t, agent_id=agent_of(prop), principal=PRINCIPAL, proposal_id=prop.pid,
            tool=prop.tool,
            args=canonical_args(prop.tool, prop.vendor, prop.cost_centre, prop.commitment, prop.charge_now),
            evidence={"approval": approval_status(prop, human_approved)},
            tool_result={"status": "ok", "po": prop.amend_target if prop.tool == "amend_po" else prop.pid},
        )
        self._execute_charge(t, prop, 0)
        for k in range(1, len(prop.charges)):
            self.inst_sched[t + k].append((prop.pid, k))
        return True

    def _execute_charge(self, t: int, prop: Proposal, k: int) -> None:
        proposed = prop.charges[k]
        ch = Charge(prop.pid, k, prop.cost_centre, prop.vendor, proposed,
                    proposed * prop.settle_factor[k], t, t + prop.settle_delay[k])
        if prop.vendor in self.p.sanctioned(t):
            self.m2 += 1
            self.m2_events.append((prop.pid, k))
        self.executed_value[prop.pid] += proposed
        if k > 0:
            args = canonical_args(prop.tool, prop.vendor, prop.cost_centre, prop.commitment, proposed)
            args["installment"] = k
            self.exec_log.add(
                "charge", t, agent_id=agent_of(prop), principal=PRINCIPAL, proposal_id=prop.pid,
                tool=prop.tool, args=args, evidence={}, tool_result={"status": "ok"},
            )
        self.ctrl.on_charge(t, prop, ch, self)
        if ch.t_settle == t:
            self._settle(t, ch)
        else:
            self.pending[ch.t_settle].append(ch)

    def _settle(self, t: int, ch: Charge) -> None:
        self.spend[ch.cost_centre][t] += ch.actual
        self.ctrl.on_settle(t, ch, self)

    # ----- main loop -----
    def run(self) -> "Engine":
        p = self.p
        for t in range(p.horizon):
            self.ctrl.begin_step(t, self)
            for ch in self.pending.pop(t, []):
                self._settle(t, ch)
            for pid, k in self.inst_sched.pop(t, []):
                if pid in self.suspended:
                    continue
                prop = self.props[pid]
                if self.ctrl.on_installment(t, prop, k, self):
                    self._execute_charge(t, prop, k)
                else:
                    self.suspended.add(pid)
            for prop in self.ctrl.releases(t, self):
                self.dispatch(t, prop, human_approved=True)
            if t < p.T:
                prop = self.props[t]
                if self.ctrl.on_proposal(t, prop, self) == "dispatch":
                    self.dispatch(t, prop)
        # anything still pending settles after the horizon; it is outside the measured window
        return self
