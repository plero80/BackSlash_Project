"""Load named graphs on demand and cache them in memory."""

from collections.abc import Mapping
from pathlib import Path
import re
from threading import Lock

from backslash_backend.domain.errors import GraphNotFoundError
from backslash_backend.domain.graph import Graph
from backslash_backend.infrastructure.graph_loader import GraphLoader


class GraphRepository:
    """Use an injected loader to create each configured graph on first access.

    Configure names and file paths at startup. Names are case-sensitive API
    identifiers, never caller-supplied file paths. Cached graphs are shared by
    reference and should be treated as read-only.
    """

    def __init__(self, loader: GraphLoader, graph_paths: Mapping[str, str | Path]) -> None:
        self._loader = loader
        self._graph_paths: dict[str, Path] = {}
        for graph_name, file_path in graph_paths.items():
            self._validate_name(graph_name)
            self._graph_paths[graph_name] = Path(file_path)
        self._graphs: dict[str, Graph] = {}
        self._lock = Lock()

    def get(self, graph_name: str) -> Graph:
        """Load and cache a configured graph, or return its existing cached object.

        Unknown names raise GraphNotFoundError. Loader errors propagate and leave
        the cache unchanged, so a later request can retry after the file is fixed.
        """
        self._validate_name(graph_name)
        try:
            file_path = self._graph_paths[graph_name]
        except KeyError:
            raise GraphNotFoundError(f"Graph {graph_name!r} was not found.") from None

        # Synchronous API requests can run concurrently in worker threads.
        with self._lock:
            if graph_name not in self._graphs:
                self._graphs[graph_name] = self._loader.create(file_path)
            return self._graphs[graph_name]

    @staticmethod
    def _validate_name(graph_name: str) -> None:
        if not isinstance(graph_name, str) or re.fullmatch(
            r"[A-Za-z0-9][A-Za-z0-9_-]*", graph_name
        ) is None:
            raise ValueError(
                "Graph names must start with an ASCII letter or digit and contain "
                "only ASCII letters, digits, hyphens, and underscores"
            )
