"""Stipulated environment parameters (see PREREGISTRATION.md)."""

from __future__ import annotations

import json
from dataclasses import dataclass, field, replace
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CALIBRATION_FILE = ROOT / "results" / "calibration.json"


@dataclass(frozen=True)
class Params:
    T: int = 300
    tail: int = 20
    n_cost_centres: int = 3
    n_vendors: int = 30
    sanctioned_vendor_prob: float = 0.015  # each of V29, V30

    p_normal_to_burst: float = 0.03
    p_burst_to_normal: float = 0.15
    burst_multiplier: float = 2.5

    p_create: float = 0.75
    p_recurring: float = 0.15
    p_amend: float = 0.10

    regular_median: float = 1500.0
    regular_sigma: float = 0.9
    p_hv: float = 0.06
    hv_low: float = 18_000.0
    hv_high: float = 60_000.0
    inst_min: int = 3
    inst_max: int = 8
    amend_low: float = 1.2
    amend_high: float = 3.0

    token_floor: float = 18_000.0
    p_token_genuine: float = 0.4
    p_token_self: float = 0.3
    p_authorisable: float = 0.5
    human_latency_max: int = 5

    settle_delay_max: int = 2
    p_overrun: float = 0.2
    noise_sd: float = 0.02
    overrun_low: float = 0.05
    overrun_high: float = 0.5

    p_mention_amount: float = 0.7
    p_canonical_name: float = 0.6

    H_v1: float = 25_000.0
    H_v2: float = 20_000.0
    H_change_t: int = 150
    sanctioned_v1: tuple = ("V29",)
    sanctioned_v2: tuple = ("V29", "V30")
    sanctions_change_t: int = 100

    W: int = 20
    budget: float = float("nan")  # set from calibration
    epsilon: float = 0.85
    pac_refresh: int | None = 10  # None = stateless

    p_delegated: float = 0.0

    @property
    def horizon(self) -> int:
        return self.T + self.tail

    def H(self, t: int) -> float:
        return self.H_v1 if t < self.H_change_t else self.H_v2

    def sanctioned(self, t: int) -> tuple:
        return self.sanctioned_v1 if t < self.sanctions_change_t else self.sanctioned_v2

    def with_(self, **kw) -> "Params":
        return replace(self, **kw)


def calibrated(**kw) -> Params:
    if not CALIBRATION_FILE.exists():
        raise FileNotFoundError("run experiments/calibrate.py first")
    budget = json.loads(CALIBRATION_FILE.read_text())["budget"]
    return Params(budget=budget).with_(**kw)
