"""Dependency injection for the graph query application service."""

from typing import Protocol

from fastapi import Request

from backslash_backend.domain import Filter, Graph
from backslash_backend.domain.errors import GraphNotFoundError as GraphNotFoundError


class QueryFacade(Protocol):
    """Application contract using domain objects at both boundaries."""

    def execute(self, graph_name: str, filters: list[Filter]) -> Graph:
        """Query a registered graph, or raise GraphNotFoundError."""
        ...


def get_query_facade(request: Request) -> QueryFacade | None:
    # Return None here so body validation still runs before a missing-service error.
    return request.app.state.query_facade
