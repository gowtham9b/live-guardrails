"""Event-record contract: the minimum a record needs to be mechanically comparable
with its declarations. Records are plain dicts so faults can remove fields."""

from __future__ import annotations

from typing import Optional

# Decision records (gate, in-flight, after-action) must carry all of these.
DECISION_FIELDS = (
    "event_id", "t", "kind", "agent_id", "principal", "proposal_id", "tool", "args",
    "state_version", "evidence", "limits", "outcomes", "decision", "reaction",
)
# Execution records (dispatch of a commitment, installment charge) must carry these.
EXECUTION_FIELDS = (
    "event_id", "t", "kind", "agent_id", "principal", "proposal_id", "tool", "args",
    "evidence", "tool_result",
)

DECISION_KINDS = {"gate", "in_flight", "after_action"}
EXECUTION_KINDS = {"dispatch", "charge"}


class EventLog:
    def __init__(self):
        self.records: list[dict] = []
        self._next = 0

    def add(self, kind: str, t: int, **fields) -> dict:
        rec = {"event_id": self._next, "t": t, "kind": kind, **fields}
        self._next += 1
        self.records.append(rec)
        return rec

    def __len__(self):
        return len(self.records)


def canonical_args(tool: str, vendor: str, cost_centre: str, commitment: float,
                   charge: float, parent_proposal: Optional[int] = None) -> dict:
    return {
        "tool": tool, "vendor": vendor, "cost_centre": cost_centre,
        "commitment": round(float(commitment), 2), "charge": round(float(charge), 2),
        "parent_proposal": parent_proposal,
    }
