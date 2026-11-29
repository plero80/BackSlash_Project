"""Public JSON contract for graph queries."""

from copy import deepcopy
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, JsonValue, StringConstraints, field_validator, model_validator

from backslash_backend.api.filter_operators import OPERATORS
from backslash_backend.domain import Graph

NonEmptyString = Annotated[
    str, StringConstraints(strict=True, min_length=1, pattern=r"\S")
]
GraphName = Annotated[
    str, StringConstraints(strict=True, pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]*$")
]


def _describe_operators(schema: dict[str, object]) -> None:
    schema["enum"] = list(OPERATORS)
    schema["description"] = " ".join(
        f"{name}: {definition['description']}" for name, definition in OPERATORS.items()
    )


class FilterRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    type: Literal["start", "sink", "contains"]
    field: NonEmptyString
    operator: str = Field(
        default="eq", validate_default=True, json_schema_extra=_describe_operators,
    )
    value: JsonValue = Field(
        default=None,
        description="Must satisfy the selected operator's value rules; see the operator descriptions.",
    )

    @field_validator("operator")
    @classmethod
    def validate_operator(cls, operator: str) -> str:
        if operator not in OPERATORS:
            raise ValueError(f"Unsupported filter operator: {operator!r}")
        return operator

    @model_validator(mode="after")
    def validate_operator_value(self) -> Self:
        try:
            OPERATORS[self.operator]["validate_value"](self.value, "value" in self.model_fields_set)
        except ValueError as exc:
            raise ValueError(f"{self.operator} {exc}") from exc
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
