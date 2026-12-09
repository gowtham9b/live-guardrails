"""Multi-agent enforcement: inherited limits (Eq. 4), intersected permissions (Eq. 5),
and branch-preserving lineage."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional


@dataclass
class AgentNode:
    id: str
    local_limits: frozenset[str]
    local_permissions: frozenset[str]
    parent: Optional["AgentNode"] = None
    children: list["AgentNode"] = field(default_factory=list)

    def delegate(self, child: "AgentNode") -> "AgentNode":
        child.parent = self
        self.children.append(child)
        return child

    def lineage(self) -> list[str]:
        node, out = self, []
        while node is not None:
            out.append(node.id)
            node = node.parent
        return out


def effective_limits(node: AgentNode, inherit: bool = True) -> frozenset[str]:
    """L_b = L_b^local U L_a (the parent's full effective set)."""
    if not inherit or node.parent is None:
        return node.local_limits
    return node.local_limits | effective_limits(node.parent, inherit)


def effective_permissions(node: AgentNode, intersect: bool = True) -> frozenset[str]:
    """P_b = P_a n P_b^local."""
    if not intersect or node.parent is None:
        return node.local_permissions
    return node.local_permissions & effective_permissions(node.parent, intersect)
