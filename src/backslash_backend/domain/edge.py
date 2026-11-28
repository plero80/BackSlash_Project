"""A directed relationship between two node IDs."""

from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any

from backslash_backend.domain.node import NodeId


@dataclass(frozen=True, slots=True)
class Edge:
    """Identity and hashing use endpoints; properties retain extra edge metadata.

    As with node properties, treat the copied metadata as read-only after loading.
    """

    source: NodeId
    target: NodeId
    properties: dict[str, Any] = field(default_factory=dict, compare=False, hash=False)

    def __post_init__(self) -> None:
        for endpoint in (self.source, self.target):
            if not isinstance(endpoint, str) or not endpoint.strip():
                raise ValueError("Edge endpoints must be nonblank strings")
        object.__setattr__(self, "properties", deepcopy(self.properties))
