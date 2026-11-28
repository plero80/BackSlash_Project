"""A named vertex with dynamic properties."""

from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any


NodeId = str


@dataclass(frozen=True, slots=True)
class Node:
    """Keep the original properties, including name; treat them as read-only.

    Properties are copied on construction, but remain ordinary dictionaries and
    lists so future predicates can inspect their original JSON types.
    """

    id: NodeId
    properties: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not isinstance(self.id, str) or not self.id.strip():
            raise ValueError("Node ID must be a nonblank string")
        if "name" in self.properties and self.properties["name"] != self.id:
            raise ValueError("Node name must match its ID")

        properties = deepcopy(self.properties)
        properties["name"] = self.id
        object.__setattr__(self, "properties", properties)
