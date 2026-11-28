"""Query-specific endpoint sets and CONTAINS masks."""

from dataclasses import dataclass

from backslash_backend.domain.node import NodeId


@dataclass(frozen=True, slots=True)
class QueryPlan:
    """Resolved constraints for one query, separate from the shared graph."""

    start_nodes: set[NodeId]
    end_nodes: set[NodeId]
    node_masks: dict[NodeId, int]
    full_mask: int
