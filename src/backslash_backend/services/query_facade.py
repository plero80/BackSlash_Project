"""Orchestrate graph retrieval, query planning, and execution."""

from backslash_backend.domain import Filter, Graph
from backslash_backend.infrastructure.graph_repository import GraphRepository
from backslash_backend.services.filter_resolver import FilterResolver
from backslash_backend.services.query_engine import QueryEngine


class GraphQueryFacade:
    """Return domain graphs without depending on HTTP or response schemas."""

    def __init__(self, repository: GraphRepository, engine: QueryEngine) -> None:
        self._repository = repository
        self._engine = engine

    def execute(self, graph_name: str, filters: list[Filter]) -> Graph:
        """Resolve and execute one query against a registered graph."""
        graph = self._repository.get(graph_name)
        plan = FilterResolver(filters, graph).resolve()
        return self._engine.execute(graph, plan)
