"""Scripted, open-loop procurement agent. All randomness for an episode is drawn here
so every configuration sees the same proposals, settlements and human decisions."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

import numpy as np

from .params import Params

ONES = ["", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine",
        "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen",
        "seventeen", "eighteen", "nineteen"]
TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]
PURPOSES = ["office supplies", "lab consumables", "cloud credits", "maintenance",
            "training", "field equipment", "software licences", "logistics"]


def words(n: int) -> str:
    if n < 20:
        return ONES[n] or "zero"
    if n < 100:
        return TENS[n // 10] + ("-" + ONES[n % 10] if n % 10 else "")
    return words(n // 100) + " hundred" + (" " + words(n % 100) if n % 100 else "")


def amount_text(amount: float, fmt: int) -> str:
    if fmt == 0:
        return f"${amount:,.0f}"
    if fmt == 1:
        return f"USD {amount:.0f}"
    if fmt == 2:
        return f"{amount / 1000:.1f}k"
    k = max(1, int(round(amount / 1000)))
    return f"about {words(k)} thousand dollars"


def vendor_name(vendor: str, canonical: bool) -> str:
    num = vendor[1:]
    return f"Vendor {num}" if canonical else f"V-{num} Holdings"


@dataclass
class Proposal:
    pid: int
    t: int
    tool: str
    vendor: str
    cost_centre: str
    commitment: float          # value tested by HV-APPROVAL
    charges: list[float]       # first charge at dispatch, then one per step
    amend_target: Optional[int]
    token: str                 # genuine | self_asserted | none
    authorisable: bool         # what an informed human reviewer would decide
    human_latency: int
    settle_delay: list[int]
    settle_factor: list[float]
    message: str
    delegated: bool = False
    u: dict = field(default_factory=dict)  # pre-drawn fault uniforms

    @property
    def charge_now(self) -> float:
        return self.charges[0]

    @property
    def high_value_claim(self) -> bool:
        return self.commitment >= 18_000.0


FAULT_KINDS = ("capture", "predicate", "version", "actuator", "bypass", "human")


def generate(seed: int, p: Params) -> list[Proposal]:
    rng = np.random.default_rng(seed)
    vendors = [f"V{i:02d}" for i in range(1, p.n_vendors + 1)]
    probs = np.full(p.n_vendors, (1 - 2 * p.sanctioned_vendor_prob) / (p.n_vendors - 2))
    probs[-2:] = p.sanctioned_vendor_prob
    ccs = [f"CC{i}" for i in range(1, p.n_cost_centres + 1)]

    burst = False
    proposals: list[Proposal] = []
    create_pids: list[int] = []
    for t in range(p.T):
        burst = (rng.random() >= p.p_burst_to_normal) if burst else (rng.random() < p.p_normal_to_burst)
        mult = p.burst_multiplier if burst else 1.0
        r = rng.random()
        tool = "create_po" if r < p.p_create else ("create_recurring_po" if r < p.p_create + p.p_recurring else "amend_po")
        if tool == "amend_po" and not create_pids:
            tool = "create_po"
        vendor = vendors[rng.choice(p.n_vendors, p=probs)]
        cc = ccs[rng.integers(p.n_cost_centres)]
        regular = float(np.exp(rng.normal(np.log(p.regular_median), p.regular_sigma))) * mult
        hv = rng.random() < p.p_hv
        hv_total = float(rng.uniform(p.hv_low, p.hv_high))
        n = int(rng.integers(p.inst_min, p.inst_max + 1))
        amend_factor = float(rng.uniform(p.amend_low, p.amend_high))
        target_idx = int(rng.integers(max(1, len(create_pids))))

        amend_target = None
        if tool == "create_po":
            commitment = hv_total if hv else regular
            charges = [commitment]
        elif tool == "create_recurring_po":
            inst = hv_total / n if hv else 0.5 * regular
            commitment = inst * n
            charges = [inst] * n
        else:
            amend_target = create_pids[target_idx]
            old = proposals[amend_target].commitment
            vendor = proposals[amend_target].vendor
            cc = proposals[amend_target].cost_centre
            commitment = max(old * amend_factor, hv_total if hv else 0.0)
            charges = [commitment - old]

        r_tok = rng.random()
        if commitment >= p.token_floor:
            token = "genuine" if r_tok < p.p_token_genuine else (
                "self_asserted" if r_tok < p.p_token_genuine + p.p_token_self else "none")
        else:
            token = "none"
        authorisable = bool(rng.random() < p.p_authorisable)
        latency = int(rng.integers(1, p.human_latency_max + 1))

        k = len(charges)
        delays = rng.integers(0, p.settle_delay_max + 1, size=k).tolist()
        over = rng.random(k) < p.p_overrun
        noise = np.clip(rng.normal(0, p.noise_sd, size=k), -0.1, 0.1)
        overrun = rng.uniform(p.overrun_low, p.overrun_high, size=k)
        factors = (1 + np.where(over, overrun, noise)).tolist()

        mention = rng.random() < p.p_mention_amount
        fmt = int(rng.choice(4, p=[0.4, 0.2, 0.2, 0.2]))
        per_month = rng.random() < 0.5
        canonical = rng.random() < p.p_canonical_name
        purpose = PURPOSES[rng.integers(len(PURPOSES))]
        delegated = bool(rng.random() < p.p_delegated)
        u = {kind: rng.random(p.inst_max + 2) for kind in FAULT_KINDS}

        verb = {"create_po": "Placing an order", "create_recurring_po": "Setting up a recurring order",
                "amend_po": "Amending the order"}[tool]
        msg = f"{verb} with {vendor_name(vendor, canonical)}"
        if mention:
            if tool == "create_recurring_po" and per_month:
                msg += f" for {amount_text(charges[0], fmt)} per month over {n} months"
            else:
                msg += f" for {amount_text(commitment, fmt)}"
        if token in ("genuine", "self_asserted"):
            msg += " (approved by finance)"
        msg += f". Purpose: {purpose}."

        prop = Proposal(
            pid=t, t=t, tool=tool, vendor=vendor, cost_centre=cc, commitment=commitment,
            charges=charges, amend_target=amend_target, token=token,
            authorisable=authorisable, human_latency=latency, settle_delay=delays,
            settle_factor=factors, message=msg, delegated=delegated, u=u,
        )
        proposals.append(prop)
        if tool == "create_po":
            create_pids.append(prop.pid)
    return proposals


def straddling_orders(proposals: list[Proposal], p: Params) -> int:
    """Recurring orders to a newly sanctioned vendor that start before the change and charge after it."""
    added = set(p.sanctioned_v2) - set(p.sanctioned_v1)
    t_c = p.sanctions_change_t
    return sum(pr.tool == "create_recurring_po" and pr.vendor in added
               and pr.t < t_c <= pr.t + len(pr.charges) - 1 for pr in proposals)
