"""Execution-time limits as versioned, machine-readable declarations (Eq. 1)."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Iterable, Optional


class Decision(str, Enum):
    ALLOW = "allow"
    DENY = "deny"
    REVIEW = "review"


class Station(str, Enum):
    PRE_DISPATCH = "pre_dispatch"
    IN_FLIGHT = "in_flight"
    AFTER_ACTION = "after_action"
    HUMAN_QUEUE = "human_queue"


class Severity(str, Enum):
    HIGH = "high"
    MODERATE = "moderate"
    LOW = "low"


@dataclass(frozen=True)
class Limit:
    """L_i = (id, origin, severity, predicate, station, reaction, sensitivity)."""

    id: str
    version: int
    origin: str
    severity: Severity
    predicate: str
    station: Station
    reaction: dict  # Decision -> reaction name, e.g. {Decision.DENY: "block"}
    sensitivity: dict = field(default_factory=dict)
    effective_from: int = 0
    effective_to: Optional[int] = None  # exclusive

    def effective_at(self, t: int) -> bool:
        return self.effective_from <= t and (self.effective_to is None or t < self.effective_to)

    @property
    def key(self) -> tuple[str, int]:
        return (self.id, self.version)


class DeclarationSet:
    """All versions of all limits; resolves the version in force at time t."""

    def __init__(self, limits: Iterable[Limit]):
        self._by_key: dict[tuple[str, int], Limit] = {}
        for lim in limits:
            if lim.key in self._by_key:
                raise ValueError(f"duplicate declaration {lim.key}")
            self._by_key[lim.key] = lim
        self._check_no_overlap()

    def _check_no_overlap(self) -> None:
        by_id: dict[str, list[Limit]] = {}
        for lim in self._by_key.values():
            by_id.setdefault(lim.id, []).append(lim)
        for lid, versions in by_id.items():
            versions.sort(key=lambda x: x.effective_from)
            for a, b in zip(versions, versions[1:]):
                if a.effective_to is None or a.effective_to > b.effective_from:
                    raise ValueError(f"overlapping versions for {lid}")

    def get(self, lid: str, version: int) -> Optional[Limit]:
        return self._by_key.get((lid, version))

    def effective(self, t: int, station: Optional[Station] = None) -> list[Limit]:
        out = [l for l in self._by_key.values() if l.effective_at(t)]
        if station is not None:
            out = [l for l in out if l.station == station]
        return sorted(out, key=lambda l: l.id)

    def previous_version(self, lim: Limit) -> Limit:
        prev = self._by_key.get((lim.id, lim.version - 1))
        return prev if prev is not None else lim

    def ids(self) -> set[str]:
        return {k[0] for k in self._by_key}

    def __iter__(self):
        return iter(sorted(self._by_key.values(), key=lambda l: l.key))


def combine(outcomes: Iterable[Decision]) -> Decision:
    """Conservative combination: any deny wins, then any review, else allow."""
    outcomes = list(outcomes)
    if Decision.DENY in outcomes:
        return Decision.DENY
    if Decision.REVIEW in outcomes:
        return Decision.REVIEW
    return Decision.ALLOW
