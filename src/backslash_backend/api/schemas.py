"""Public JSON contract for graph queries."""

from copy import deepcopy
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, JsonValue, StringConstraints, model_validator

from backslash_backend.domain import Graph

NonEmptyString = Annotated[
    str, StringConstraints(strict=True, min_length=1, pattern=r"\S")
]
GraphName = Annotated[
    str, StringConstraints(strict=True, pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]*$")
]


class FilterRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    type: Literal["start", "sink", "contains"]
    field: NonEmptyString
    operator: Literal["eq", "in", "non_empty"] = Field(
        default="eq", description="eq compares values, in checks membership, non_empty requires a nonempty array."
    )
    value: JsonValue = Field(
        default=None,
        description="Required for eq and in; omit for non_empty. in requires an array.",
    )

    @model_validator(mode="after")
    def validate_operator_value(self) -> Self:
        supplied = "value" in self.model_fields_set
        if self.operator == "non_empty":
            if supplied:
                raise ValueError("non_empty does not accept a value")
        elif not supplied:
            raise ValueError(f"{self.operator} requires a value")
        elif self.operator == "in" and not isinstance(self.value, list):
            raise ValueError("in requires an array value")
        return self


class GraphQueryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    graph_name: GraphName = Field(description="Registered graph name, not a file path.")
    filters: list[FilterRequest] = Field(
        default_factory=list, description="Filters combine using AND on the same walk."
    )


class NodeResponse(BaseModel):
    # Nodes have different fields; retain all original properties in the response.
    model_config = ConfigDict(extra="allow", strict=True)

    name: NonEmptyString


class EdgeResponse(BaseModel):
    model_config = ConfigDict(extra="allow", strict=True, populate_by_name=True)

    source: NonEmptyString = Field(alias="from")
    to: list[NonEmptyString]


class GraphResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    nodes: list[NodeResponse]
    edges: list[EdgeResponse]

    @classmethod
    def from_graph(cls, graph: Graph) -> Self:
        """Serialize original properties and one target per directed edge."""
        return cls(
            nodes=[NodeResponse.model_validate(deepcopy(node.properties)) for node in graph.get_nodes()],
            edges=[
                EdgeResponse.model_validate({
                    **deepcopy(edge.properties),
                    "from": edge.source,
                    "to": [edge.target],
                })
                for edge in graph.edges
            ],
        )


class ErrorResponse(BaseModel):
    detail: str
