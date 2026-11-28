"""Connection point for the application stage's query facade."""

from typing import Protocol

from fastapi import Request

from backslash_backend.api.schemas import FilterRequest, GraphResponse


class GraphNotFoundError(LookupError):
    """The requested graph is not registered in the repository."""


class GraphQueryFacade(Protocol):
    """API-facing contract; adapt domain results to GraphResponse when wiring it."""

    def execute(self, graph_name: str, filters: list[FilterRequest]) -> GraphResponse:
        """Query a registered graph, or raise GraphNotFoundError."""
        ...


def get_query_facade(request: Request) -> GraphQueryFacade | None:
    # Return None here so body validation still runs before a missing-service error.
    return request.app.state.query_facade
