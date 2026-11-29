"""Directed graph storage and exact subgraph construction."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from types import MappingProxyType

from backslash_backend.domain.edge import Edge
from backslash_backend.domain.json_values import json_equal
from backslash_backend.domain.node import Node, NodeId


class Graph:
    """A directed graph with read-only topology and no query-specific state.

    Cycles, self-loops, and isolated nodes are valid. Duplicate IDs/endpoints
    are deduplicated if their properties agree; conflicting metadata is rejected.
    Every edge endpoint must already be declared as a node. Handling undeclared
    nodes from an input file is the loader's responsibility.
    """

    def __init__(self, nodes: Iterable[Node] = (), edges: Iterable[Edge] = ()) -> None:
        nodes_by_id: dict[NodeId, Node] = {}
        for node in nodes:
            existing = nodes_by_id.get(node.id)
            if existing is not None and not json_equal(existing.properties, node.properties):
                raise ValueError(f"Conflicting properties for node {node.id!r}")
            nodes_by_id.setdefault(node.id, node)

        edges_by_endpoints: dict[Edge, Edge] = {}
        neighbors: dict[NodeId, set[NodeId]] = {node_id: set() for node_id in nodes_by_id}
        for edge in edges:
            if edge.source not in nodes_by_id or edge.target not in nodes_by_id:
                raise ValueError(
                    f"Edge {edge.source!r} -> {edge.target!r} references an undeclared node"
                )
            existing_edge = edges_by_endpoints.get(edge)
            if existing_edge is not None:
                if not json_equal(existing_edge.properties, edge.properties):
                    raise ValueError(
                        f"Conflicting properties for edge {edge.source!r} -> {edge.target!r}"
                    )
                continue
            edges_by_endpoints[edge] = edge
            neighbors[edge.source].add(edge.target)

        self._nodes = MappingProxyType(nodes_by_id)
        self._edges_by_endpoints = edges_by_endpoints
        self._edges = tuple(edges_by_endpoints.values())
        self._adjacency = {
            node_id: frozenset(targets) for node_id, targets in neighbors.items()
        }

    @property
    def nodes(self) -> Mapping[NodeId, Node]:
        """Nodes indexed by ID, in their original insertion order."""
        return self._nodes

    @property
    def edges(self) -> tuple[Edge, ...]:
        """Unique original edges, in their original insertion order."""
        return self._edges

    def get_node(self, node_id: NodeId) -> Node:
        """Return a node, raising KeyError for an unknown ID."""
        return self._nodes[node_id]

    def get_nodes(self) -> Iterable[Node]:
        return self._nodes.values()

    def get_neighbors(self, node_id: NodeId) -> frozenset[NodeId]:
        """Return outgoing neighbors; unknown IDs raise KeyError."""
        return self._adjacency[node_id]

    def create_subgraph(self, node_ids: Iterable[NodeId], edges: Iterable[Edge]) -> Graph:
        """Select exactly these nodes and edges, reusing original metadata.

        Edge arguments identify relationships by endpoints. Their metadata is
        ignored in favor of the original edge's properties. Selected edges must
        exist in this graph and have both endpoints in node_ids.
        """
        selected_ids = set(node_ids)
        unknown_ids = selected_ids - self._nodes.keys()
        if unknown_ids:
            raise KeyError(f"Unknown node IDs: {sorted(unknown_ids)!r}")

        selected_edges = set(edges)
        for edge in selected_edges:
            if edge not in self._edges_by_endpoints:
                raise ValueError(f"Edge {edge.source!r} -> {edge.target!r} is not in the graph")
            if edge.source not in selected_ids or edge.target not in selected_ids:
                raise ValueError("Selected edges must have both endpoints in the subgraph")

        return Graph(
            nodes=(node for node_id, node in self._nodes.items() if node_id in selected_ids),
            edges=(edge for edge in self._edges if edge in selected_edges),
        )
