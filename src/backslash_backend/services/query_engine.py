"""Find the union of nodes and edges on walks satisfying a query plan."""

from backslash_backend.domain import Edge, Graph, NodeId, QueryPlan, State, StateGraph


class QueryEngine:
    """Execute resolved queries with fresh traversal state on every call."""

    def execute(self, graph: Graph, plan: QueryPlan) -> Graph:
        """Return the exact subgraph for a plan resolved against this graph."""
        if not plan.start_nodes or not plan.end_nodes:
            return Graph()

        if plan.full_mask:
            available_mask = 0
            for node_mask in plan.node_masks.values():
                available_mask |= node_mask
            # Global matches are necessary, but only traversal can prove they
            # occur on the same walk.
            if available_mask & plan.full_mask != plan.full_mask:
                return Graph()

        state_graph = self.forward_dfs(graph, plan)
        node_ids, edges = self.reverse_dfs(state_graph)
        return graph.create_subgraph(node_ids, edges)

    def forward_dfs(self, graph: Graph, plan: QueryPlan) -> StateGraph:
        """Discover reachable (node, mask) states and record their predecessors."""
        state_graph = StateGraph()
        stack: list[State] = []

        for start_id in plan.start_nodes:
            state = (start_id, plan.node_masks[start_id])
            state_graph.visited.add(state)
            stack.append(state)

        while stack:
            state = stack.pop()
            node_id, current_mask = state

            if node_id in plan.end_nodes and current_mask == plan.full_mask:
                state_graph.accepting.add(state)

            # Accepting states can still lead to more valid walks.
            for neighbor_id in graph.get_neighbors(node_id):
                next_mask = current_mask | plan.node_masks[neighbor_id]
                next_state = (neighbor_id, next_mask)

                # Keep every route into a state, even after it was discovered.
                state_graph.add_transition(state, next_state)
                if next_state not in state_graph.visited:
                    state_graph.visited.add(next_state)
                    stack.append(next_state)

        return state_graph

    def reverse_dfs(self, state_graph: StateGraph) -> tuple[set[NodeId], set[Edge]]:
        """Collect original node IDs and edge identities leading to acceptance.

        Edges identify the original direction by endpoints. Graph.create_subgraph
        retrieves the original objects and their metadata when projecting them.
        """
        node_ids: set[NodeId] = set()
        edges: set[Edge] = set()
        seen = set(state_graph.accepting)
        stack = list(state_graph.accepting)

        while stack:
            state = stack.pop()
            node_id, _ = state
            node_ids.add(node_id)

            for predecessor in state_graph.reverse_adj.get(state, ()):
                previous_id, _ = predecessor
                # Record the edge even if its predecessor is already scheduled.
                edges.add(Edge(source=previous_id, target=node_id))
                if predecessor not in seen:
                    seen.add(predecessor)
                    stack.append(predecessor)

        return node_ids, edges
