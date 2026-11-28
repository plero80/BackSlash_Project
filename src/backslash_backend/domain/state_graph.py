"""Temporary traversal state for a single graph query."""

from dataclasses import dataclass, field

from backslash_backend.domain.node import NodeId


# The mask is accumulated along a walk, not just the current node's own mask.
State = tuple[NodeId, int]


@dataclass(slots=True)
class StateGraph:
    """Keep discovered states, reverse transitions, and accepting states.

    Create a new instance for each query. The query engine manages visited and
    accepting membership; this container does not perform traversal or decide
    whether a state satisfies a query plan.
    """

    visited: set[State] = field(default_factory=set)
    reverse_adj: dict[State, set[State]] = field(default_factory=dict)
    accepting: set[State] = field(default_factory=set)

    def add_transition(self, source: State, target: State) -> None:
        """Record source -> target as a predecessor of target.

        Always record the transition, including when target is already visited.
        Repeated transitions are deduplicated. Traversal status is unchanged.
        """
        self.reverse_adj.setdefault(target, set()).add(source)
