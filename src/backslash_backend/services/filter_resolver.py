from backslash_backend.domain import Filter, FilterType, Graph, NodeId, QueryPlan


class FilterResolver:
    """Resolve domain filters into endpoint sets and masks for one graph."""

    def __init__(self, filters: list[Filter], graph: Graph) -> None:
        self._filters = list(filters)
        self._graph = graph

    def resolve(self) -> QueryPlan:
        """Build a fresh query plan without changing the graph."""
        start_nodes = self.build_start_set()
        end_nodes = self.build_sink_set()
        node_masks, full_mask = self.build_contains_masks()
        return QueryPlan(
            start_nodes=start_nodes,
            end_nodes=end_nodes,
            node_masks=node_masks,
            full_mask=full_mask,
        )

    def build_start_set(self) -> set[NodeId]:
        """Match every START predicate, or allow all nodes when none are supplied."""
        start_filters = [
            node_filter
            for node_filter in self._filters
            if node_filter.type == FilterType.START
        ]
        return {
            node.id
            for node in self._graph.get_nodes()
            if all(node_filter.matches(node) for node_filter in start_filters)
        }

    def build_sink_set(self) -> set[NodeId]:
        """Match every SINK predicate, or allow all nodes when none are supplied."""
        sink_filters = [
            node_filter
            for node_filter in self._filters
            if node_filter.type == FilterType.SINK
        ]
        return {
            node.id
            for node in self._graph.get_nodes()
            if all(node_filter.matches(node) for node_filter in sink_filters)
        }

    def build_contains_masks(self) -> tuple[dict[NodeId, int], int]:
        """Return node masks and the full mask using only CONTAINS filters.

        Bits follow the CONTAINS filters' input order. Results are new on every
        call; the graph and its node properties remain unchanged.
        """
        contains_filters = [
            node_filter
            for node_filter in self._filters
            if node_filter.type == FilterType.CONTAINS
        ]
        node_masks = {node.id: 0 for node in self._graph.get_nodes()}

        for index, node_filter in enumerate(contains_filters):
            bit = 1 << index
            for node in self._graph.get_nodes():
                if node_filter.matches(node):
                    node_masks[node.id] |= bit

        full_mask = (1 << len(contains_filters)) - 1
        return node_masks, full_mask
