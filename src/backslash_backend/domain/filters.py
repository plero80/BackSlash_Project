"""Filter categories and predicates for matching individual nodes."""

from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum

from backslash_backend.domain.node import Node


class FilterType(str, Enum):
    """Where a node condition applies along a route."""

    START = "start"
    SINK = "sink"
    CONTAINS = "contains"


@dataclass(frozen=True, slots=True)
class Filter:
    """A position category paired with a node predicate.

    Predicates must return a boolean and should not mutate the node. The resolver
    interprets the category and combines filters; this object evaluates one node.
    """

    type: FilterType
    predicate: Callable[[Node], bool]

    def matches(self, node: Node) -> bool:
        """Evaluate the predicate, allowing predicate errors to propagate."""
        return self.predicate(node)
