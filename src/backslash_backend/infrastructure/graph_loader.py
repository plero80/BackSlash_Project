"""Create domain graphs from the supplied JSON format."""

import json
import logging
from pathlib import Path
from typing import Any

from backslash_backend.domain import Edge, Graph, Node


logger = logging.getLogger(__name__)


class GraphLoader:
    """Read a graph file, validate its structure, and normalize relationships.

    Undeclared edge endpoints become name-only placeholder nodes, with one
    warning per missing name. Loading does not register or cache the graph.
    """

    def create(self, file_path: str | Path) -> Graph:
        """Return a fresh graph; invalid data raises ValueError, I/O errors propagate."""
        with Path(file_path).open(encoding="utf-8-sig") as file:
            data = json.load(file)

        if not isinstance(data, dict):
            raise ValueError("Graph JSON must be an object")
        if not isinstance(data.get("nodes"), list):
            raise ValueError("Graph JSON must contain a 'nodes' array")
        if not isinstance(data.get("edges"), list):
            raise ValueError("Graph JSON must contain an 'edges' array")

        nodes: list[Node] = []
        for index, node_data in enumerate(data["nodes"]):
            try:
                nodes.append(self._create_node(node_data))
            except ValueError as exc:
                raise ValueError(f"Invalid nodes[{index}]: {exc}") from exc

        edges: list[Edge] = []
        for index, edge_data in enumerate(data["edges"]):
            try:
                edges.extend(self._create_edges(edge_data))
            except ValueError as exc:
                raise ValueError(f"Invalid edges[{index}]: {exc}") from exc

        self._add_missing_nodes(nodes, edges)
        return Graph(nodes=nodes, edges=edges)

    @staticmethod
    def _create_node(data: dict[str, Any]) -> Node:
        """Preserve the complete node record, including its original name."""
        if not isinstance(data, dict):
            raise ValueError("Each node must be an object")
        if "name" not in data:
            raise ValueError("Each node must have a 'name'")
        return Node(id=data["name"], properties=data)

    @staticmethod
    def _create_edges(data: dict[str, Any]) -> list[Edge]:
        """Expand grouped targets into directed edges and retain extra properties."""
        if not isinstance(data, dict):
            raise ValueError("Each edge entry must be an object")

        source = data.get("from")
        if not isinstance(source, str) or not source.strip():
            raise ValueError("Edge 'from' must be a nonblank string")

        targets = data.get("to")
        if isinstance(targets, str):
            targets = [targets]
        elif not isinstance(targets, list):
            raise ValueError("Edge 'to' must be a string or an array of strings")

        properties = {key: value for key, value in data.items() if key not in {"from", "to"}}
        return [Edge(source=source, target=target, properties=properties) for target in targets]

    @staticmethod
    def _add_missing_nodes(nodes: list[Node], edges: list[Edge]) -> None:
        """Preserve connections to undeclared nodes without inventing metadata."""
        known_ids = {node.id for node in nodes}
        for edge in edges:
            for node_id in (edge.source, edge.target):
                if node_id not in known_ids:
                    nodes.append(Node(node_id))
                    known_ids.add(node_id)
                    logger.warning("Created name-only placeholder for undeclared node %r", node_id)
