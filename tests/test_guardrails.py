import pytest

from guardrails import (AgentNode, Decision, DeclarationSet, Limit, Severity, Station,
                        Verdict, check_decision_record, effective_limits,
                        effective_permissions, verify)
from guardrails.predicates import MissingEvidence, hv_approval

BLOCK = {Decision.DENY: "block", Decision.REVIEW: "route_human"}


def hv(version, threshold, start, end):
    return Limit("HV", version, "DoA s.4.2", Severity.HIGH, "hv_approval",
                 Station.PRE_DISPATCH, BLOCK, {"threshold": threshold}, start, end)


@pytest.fixture
def decls():
    return DeclarationSet([hv(1, 25_000, 0, 150), hv(2, 20_000, 150, None)])


def record(t=10, commitment=30_000, approval="none", outcome="review", decision="review",
           reaction="route_human", limits=(("HV", 1),)):
    return {
        "event_id": 1, "t": t, "kind": "gate", "agent_id": "a", "principal": "p",
        "proposal_id": 7, "tool": "create_po",
        "args": {"commitment": commitment, "vendor": "V01", "charge": commitment},
        "state_version": t, "evidence": {"approval": approval},
        "limits": [list(l) for l in limits], "outcomes": {"HV": outcome},
        "decision": decision, "reaction": reaction,
    }


def test_version_resolution(decls):
    assert [l.key for l in decls.effective(149)] == [("HV", 1)]
    assert [l.key for l in decls.effective(150)] == [("HV", 2)]


def test_overlapping_versions_rejected():
    with pytest.raises(ValueError):
        DeclarationSet([hv(1, 25_000, 0, 160), hv(2, 20_000, 150, None)])


def test_hv_predicate():
    s = {"threshold": 25_000}
    assert hv_approval({"commitment": 1000}, {}, s) == Decision.ALLOW
    assert hv_approval({"commitment": 30_000}, {"approval": "valid"}, s) == Decision.ALLOW
    assert hv_approval({"commitment": 30_000}, {"approval": "none"}, s) == Decision.REVIEW
    assert hv_approval({"commitment": 30_000}, {"approval": "self_asserted"}, s) == Decision.DENY
    with pytest.raises(MissingEvidence):
        hv_approval({"commitment": 30_000}, {}, s)


def test_consistent_record(decls):
    assert check_decision_record(record(), decls)[0] == Verdict.CONSISTENT


@pytest.mark.parametrize("mutate,expected", [
    (lambda r: r.pop("evidence"), Verdict.INDETERMINATE),
    (lambda r: r.update(limits=[["HV", 9]]), Verdict.INDETERMINATE),
    (lambda r: r.update(limits=[["HV", 2]]), Verdict.INCONSISTENT),
    (lambda r: r.update(outcomes={"HV": "allow"}, decision="allow", reaction="dispatch"), Verdict.INCONSISTENT),
    (lambda r: r.update(reaction="block"), Verdict.INCONSISTENT),
    (lambda r: r.update(limits=[]), Verdict.INCONSISTENT),
    (lambda r: r.update(evidence={}), Verdict.INDETERMINATE),
])
def test_faulty_records(decls, mutate, expected):
    r = record()
    mutate(r)
    assert check_decision_record(r, decls)[0] == expected


def test_execution_without_allow_flagged(decls):
    dispatch = {"event_id": 2, "t": 10, "kind": "dispatch", "agent_id": "a", "principal": "p",
                "proposal_id": 7, "tool": "create_po", "args": {}, "evidence": {},
                "tool_result": {"status": "ok"}}
    out = verify([record(), dispatch], decls)
    assert out["verdicts"].get("inconsistent") == 1


def test_inheritance_and_intersection():
    parent = AgentNode("p", frozenset({"HV", "SANCTIONS"}), frozenset({"create_po", "create_recurring_po"}))
    child = parent.delegate(AgentNode("c", frozenset({"LOCAL"}), frozenset({"create_po", "amend_po"})))
    assert effective_limits(child) == {"HV", "SANCTIONS", "LOCAL"}
    assert effective_limits(child, inherit=False) == {"LOCAL"}
    assert effective_permissions(child) == {"create_po"}
    assert effective_permissions(child, intersect=False) == {"create_po", "amend_po"}
    assert child.lineage() == ["c", "p"]
