# AGENTS.md — Backslash Backend Graph Query Engine

## 1. Project goal and scope

This repository implements the Backslash backend home assignment in Python. The input is a JSON representation of the Train Ticket microservices and their directed relationships. Build a small REST API that loads this graph and supports composable route filters, returning a graph structure suitable for client-side rendering.

The assignment requires:
- Routes starting at publicly exposed services (`publicExposed: true`).
- Routes ending at a sink (`rds` or `sql`).
- Routes containing at least one vulnerable node.
- An extensible filtering mechanism, a REST API, and a README explaining the solution and its assumptions.

The interviewer clarified that filters combine using **AND**, and that extensibility is primarily about adding new conditions on existing fields/values within the existing filter categories: start, end (sink in our implementation), and contains. Arbitrary new route constraints (such as length bounds or excluded vertices) are not required.

Use Python (3.11+ recommended), FastAPI, Pydantic and pytest. Prefer straightforward, typed, testable Python and the standard library for the graph algorithms. TypeScript was preferred but not required by the assignment; Python is the chosen language.

This is a small take-home assignment. Prioritize correctness, readable code, clean separation of concerns, and meaningful tests. Do not add a database, complex frameworks, Tarjan/SCC condensation, topological sorting, or explicit enumeration of routes. Inspect the existing repository before implementing; preserve useful existing work and follow the user's requested scope. This file is context and design guidance, not permission to implement unrelated features or overwrite existing files.

## 2. Graph and query semantics

The original graph is directed: `G = (V, E)`. A route follows directed edges. Our design permits repeated vertices/edges (a walk in graph-theoretic terminology), so cyclic graphs must work. This is a design assumption, not an explicit requirement confirmed by the interviewer.

For a query, resolve:

- `S`: the intersection of the node sets matching all START filters.
- `T`: the intersection of the node sets matching all SINK filters.
- `C_0, ..., C_(k-1)`: one set of matching nodes for each CONTAINS filter.

A walk `P = (v_0, ..., v_m)` is valid exactly when:

1. `v_0 in S`.
2. `v_m in T`.
3. For every contains set `C_i`, at least one vertex of `P` belongs to `C_i`.

Each contains filter may be satisfied by a different vertex; a single vertex may satisfy several filters. Their order is unrestricted. All filters must hold on the same walk, not across unrelated walks.

### Result contract

Return the union of **all original vertices and directed edges that participate in at least one valid walk**. Do not enumerate walks (there may be infinitely many). Do not return an induced subgraph based only on valid vertex IDs: an edge must independently participate in a valid walk. Deduplicate nodes and edges, preserve their original direction and metadata, and do not expose internal masks/state nodes in the API result.

The projected result graph may contain additional walks formed by recombining edges from different valid walks. This is expected: the response is a visualization-oriented union, not an encoding that guarantees every possible walk in it is valid. Explain this in the README.

### Defaults and edge cases (proposed application decisions)

- If no START filter is supplied, all original vertices are eligible starts. If START filters are supplied but their intersection is empty, return an empty graph; never fall back to a default.
- If no SINK filter is supplied, all original vertices are eligible ends. If SINK filters are supplied but their intersection is empty, return an empty graph.
- SINK filters constrain the final vertex using their supplied predicates. Following the user's extensibility clarification, do not hardcode allowed kinds in `FilterResolver`: the assignment's database example is expressed by a predicate matching `kind` in `rds`/`sql`. Additional kinds or conditions on other properties must work without resolver changes. Do not infer endpoint eligibility solely from zero out-degree. Treat the sink condition as an endpoint predicate rather than traversal history. A nonterminal vertex matching the sink predicate may be an endpoint; do not silently remove outgoing edges.
- A CONTAINS filter matching no vertices implies an empty result.
- No valid accepting states implies an empty result (`200 OK`, empty nodes and edges).
- Allow zero-edge walks (a single vertex), when that vertex satisfies all constraints. This also means an unfiltered query can return the entire graph, including isolated vertices.
- Evaluate start/end and contains predicates at the initial and final vertices as appropriate.

The defaults, endpoint interpretation, zero-edge behavior, and response contract are explicit design assumptions to document, not interviewer-confirmed facts.

## 3. Architecture and responsibilities

The HTTP layer is thin. A facade orchestrates query planning and execution. Graph data is immutable by convention after loading; all query-specific state stays local to a request.

| Layer | Class / component | Responsibility |
|---|---|---|
| API | FastAPI endpoint (`routes.py`) | Receive HTTP JSON, invoke facade, return status and serialized graph |
| API | `GraphQueryRequest`, `FilterRequest`, `GraphResponse` | Pydantic request/response validation and serialization |
| Application | `GraphQueryFacade` | Retrieve graph, resolve filters, invoke engine |
| Application | `FilterResolver` | Group filters, resolve matching sets, compute masks and build `QueryPlan` |
| Application | `QueryEngine` | Forward DFS, reverse DFS, and projection onto original graph |
| Domain | `Graph` | Original nodes and directed adjacency; neighbor lookup; construct exact subgraphs |
| Domain | `Node`, `Edge` | Node properties and directed relationships |
| Domain | `FilterType`, `Filter` | Position category and node predicate |
| Domain | `QueryPlan` | Per-request start/end sets, node masks, full mask |
| Domain / internal | `StateGraph`, `State` | Temporary reverse adjacency, visited and accepting states |
| Infrastructure | `GraphLoader` | Parse, normalize and validate the supplied JSON |
| Infrastructure | `GraphRepository` | Cache and retrieve graphs by name |

Use a simple in-memory repository. A small helper/registry can translate validated filter requests to `Filter` predicates; do not create a new class per field or operator. `StateGraph` can be a small dataclass or local containers inside the query engine if that is simpler. Do not add abstractions without a concrete need.

### Proposed project structure

```text
project/
├── AGENTS.md
├── README.md
├── pyproject.toml             # or requirements.txt, follow existing conventions
├── app/
│   ├── main.py
│   ├── api/
│   │   ├── routes.py
│   │   └── schemas.py
│   ├── domain/
│   │   ├── graph.py
│   │   ├── node.py
│   │   ├── edge.py
│   │   ├── filters.py
│   │   ├── query_plan.py
│   │   └── state_graph.py
│   ├── services/
│   │   ├── query_facade.py
│   │   ├── filter_resolver.py
│   │   └── query_engine.py
│   └── infrastructure/
│       ├── graph_loader.py
│       └── graph_repository.py
├── data/
│   └── train-ticket-be.json
└── tests/
    ├── test_graph_loader.py
    ├── test_filter_resolver.py
    ├── test_query_engine.py
    └── test_api.py
```

Adapt filenames to the existing repository instead of reorganizing working code unnecessarily. Add package initialization files where needed.

### Core interfaces (illustrative, not full implementation)

```python
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from typing import Any

NodeId = str
State = tuple[NodeId, int]

@dataclass
class Node:
    id: NodeId
    properties: dict[str, Any]

@dataclass(frozen=True)
class Edge:
    source: NodeId
    target: NodeId

class FilterType(str, Enum):
    START = "start"
    SINK = "sink"
    CONTAINS = "contains"

@dataclass
class Filter:
    type: FilterType
    predicate: Callable[[Node], bool]

    def matches(self, node: Node) -> bool:
        return self.predicate(node)

@dataclass
class QueryPlan:
    start_nodes: set[NodeId]
    end_nodes: set[NodeId]
    node_masks: dict[NodeId, int]
    full_mask: int
```

Key methods:

- `Graph.get_node(node_id) -> Node`
- `Graph.get_neighbors(node_id) -> set[NodeId]`
- `Graph.get_nodes() -> Iterable[Node]`
- `Graph.create_subgraph(node_ids, edges) -> Graph` (use exactly the supplied edges)
- `GraphLoader.load(file_path) -> Graph`
- `GraphRepository.get(graph_name) -> Graph`
- `FilterResolver.get_matching_nodes(graph, filter) -> set[NodeId]`
- `FilterResolver.resolve(graph, filters) -> QueryPlan`
- `QueryEngine.forward_dfs(graph, plan) -> StateGraph`
- `QueryEngine.reverse_dfs(state_graph) -> tuple[set[NodeId], set[Edge]]`
- `QueryEngine.execute(graph, plan) -> Graph`
- `GraphQueryFacade.execute(graph_name, filters) -> Graph`

The facade should remain essentially:

```python
graph = repository.get(graph_name)
plan = resolver.resolve(graph, filters)
return engine.execute(graph, plan)
```

Load and register the original graph once at server startup (or cache it on first access). Do not recreate/mutate original nodes or edges per request. `node_masks`, traversal state, reverse adjacency and accepting states must never be shared mutable query state between requests.

## 4. Request lifecycle

| Stage | Operation | Owner |
|---|---|---|
| 1 | Receive and validate HTTP JSON | API / request schemas |
| 2 | Retrieve graph by name | Facade / repository / loader |
| 3 | Separate filters by category | FilterResolver |
| 4 | Resolve matching node sets; intersect START and SINK sets | FilterResolver |
| 5 | Assign bits, calculate node masks and full mask | FilterResolver / QueryPlan |
| 6 | Forward DFS from matching starts; build reverse state adjacency | QueryEngine / StateGraph |
| 7 | Reverse DFS from accepting states; collect original nodes and edges | QueryEngine / StateGraph |
| 8 | Build exact result subgraph, with original edge directions | Graph / QueryEngine |
| 9 | Serialize and return HTTP response | API / GraphResponse |

## 5. Query algorithm: product-state DFS with bitmasks

### Planning

Assign one bit per CONTAINS filter, using Python's arbitrary-precision `int`. START and SINK need no history bits: START is enforced when initializing the DFS; SINK is enforced when identifying accepting states. This also works if an endpoint has outgoing edges and avoids accidentally satisfying a start condition halfway through a route.

```python
full_mask = (1 << len(contains_filters)) - 1
node_masks = {node_id: 0 for node_id in graph.nodes}
for i, matching_nodes in enumerate(contains_sets):
    bit = 1 << i
    for node_id in matching_nodes:
        node_masks[node_id] |= bit
```

The `node_masks` dictionary is query-local, not a field on the original `Node`. A node's own mask is distinct from the cumulative mask of a traversal state. Python integers have no fixed 32/64-bit limit, but the number of reachable combinations can still be exponential. Do not allocate all possible masks/states upfront.

### Forward DFS

A state is the tuple `(node_id, satisfied_mask)`, not just a node ID. State equality must include both parts. Initialize each start state with its own node mask, not always zero. Use an iterative stack and a set of visited states. Record every reachable state transition in reverse adjacency, even when its destination was already discovered.

Reference pseudocode:

```python
from collections import defaultdict

visited = set()
reverse_adj = defaultdict(set)
accepting = set()
stack = []

for start in plan.start_nodes:
    state = (start, plan.node_masks[start])
    visited.add(state)
    stack.append(state)

while stack:
    state = stack.pop()
    node, mask = state

    if node in plan.end_nodes and mask == plan.full_mask:
        accepting.add(state)

    # Do not stop just because a state is accepting: later endpoints or
    # walks through cycles may contribute additional valid edges.
    for neighbor in graph.get_neighbors(node):
        next_state = (neighbor, mask | plan.node_masks[neighbor])
        reverse_adj[next_state].add(state)  # before visited check
        if next_state not in visited:
            visited.add(next_state)
            stack.append(next_state)
```

This builds only the reachable portion of the state graph, and stores its reverse edges directly. It terminates even with cycles, since the number of distinct states is finite. Do not combine masks from different routes by OR-ing them at a common vertex; that would incorrectly treat separate walks as one.

### Reverse DFS and projection

Start from every accepting state. Traverse the reverse **state graph**, not the reverse original graph. Collect each predecessor transition, convert it back to the original edge direction, and deduplicate original nodes/edges. Handle accepted isolated states as well.

```python
result_nodes = set()
result_edges = set()
seen = set(accepting)
stack = list(accepting)

while stack:
    state = stack.pop()
    node, _ = state
    result_nodes.add(node)

    for predecessor in reverse_adj.get(state, ()):
        prev_node, _ = predecessor
        result_edges.add(Edge(source=prev_node, target=node))
        if predecessor not in seen:
            seen.add(predecessor)
            stack.append(predecessor)

return graph.create_subgraph(result_nodes, result_edges)
```

### Correctness intuition

The forward traversal guarantees every recorded state is reachable from an eligible start with exactly its accumulated filter mask. The reverse traversal guarantees every selected state and transition can reach an eligible end with the full mask. Concatenate the corresponding prefix, transition (when selecting an edge), and suffix to obtain a valid walk. Conversely, every valid walk maps to a sequence of reachable states ending at an accepting state; all of its states/transitions are recovered by the reverse traversal. Repeated vertices are allowed, so concatenation is legal. This algorithm would not guarantee simple paths on arbitrary cyclic graphs.

Example: `S -> A -> X -> T` and `S -> B -> X -> T`, where only A satisfies the contains filter. With T as the required sink, `(X, 1)` and `(X, 0)` are different states; only `(T, 1)` is accepting. Reverse DFS must recover S, A, X, T and their edges, not B.

### Complexity

Let `n = |V|`, `m = |E|`, `k = number of CONTAINS filters`. The reachable state graph has at most `n * 2**k` states and `m * 2**k` transitions. Forward and reverse DFS together take `O((n+m) * 2**k)` time and space in the worst case, assuming constant-time masks and hash operations. Filter resolution adds its own cost (typically `O(n*f)` predicate evaluations for `f` filters). Arbitrarily large Python masks introduce extra bit-operation cost. In practice the implementation stores only reachable states. Do not claim the algorithm is polynomial in the filter count.

## 6. Extensible filter API

Suggested API contract (not specified exactly by the interviewer): `POST /graphs/query`. Use `graph_name` plus a list of filter requests with a category (`start`, `sink`, `contains`), a node field and a safe operator/value. Keep the API schema simple. If the repository already has a compatible contract, keep it.

Example request:

```json
{
  "graph_name": "train-ticket-be",
  "filters": [
    {"type": "start", "field": "publicExposed", "operator": "eq", "value": true},
    {"type": "sink", "field": "kind", "operator": "in", "value": ["rds", "sql"]},
    {"type": "contains", "field": "vulnerabilities", "operator": "non_empty"}
  ]
}
```

Support the conditions required by the assignment. A small predicate registry (e.g. `eq`, `in`, `non_empty`) is sufficient; default `eq` if omitted, and reject invalid operators/value shapes with validation errors. Missing node properties do not match these predicates. `non_empty` for vulnerabilities means a nonempty vulnerability list. SINK determines endpoint position only; kind restrictions must come from the requested field/operator/value and its predicate, with no implicit database-only restriction. Do not use `eval` or execute user-supplied code. Adding a field predicate should not require changing `QueryEngine`.

Response shape should be renderable as JSON, preferably compatible with the input format:

```json
{
  "nodes": [{"name": "service-a", "kind": "service"}, {"name": "db", "kind": "rds"}],
  "edges": [{"from": "service-a", "to": ["db"]}]
}
```

Preserve original node properties; the example above is synthetic. Return `{"nodes": [], "edges": []}` for a valid query with no matching walks. Unknown graph names should return `404`; malformed or unsupported filter requests should return a clear `4xx` response (Pydantic validation normally returns `422`). Do not allow graph names to become arbitrary filesystem paths.

## 7. Supplied dataset and loading decisions

Source file: `train-ticket-be.json` (the supplied attachment may have a download suffix). Nodes use `name` as their unique identifier; properties include `kind`, `language`, `path`, `publicExposed`, `vulnerabilities` and `metadata`, not all present on every node. Edges are grouped by `from` and `to`.

Verified observations from the supplied JSON:

- 46 declared nodes, 98 distinct directed edges after normalizing the input.
- `consign-service` has a scalar `to: "consign-price-service"` instead of an array. Normalize string targets to a one-element list before constructing edges.
- `assurance-service` is referenced by edges but is missing from the nodes array. Proposed policy: preserve topology by creating a name-only placeholder node and log a warning; never invent metadata. Document the policy and test it. If a different policy is chosen, document it and do not silently discard the anomaly.
- With that placeholder, the graph has 47 vertices and is already a DAG. Nevertheless, implement the general cyclic-graph algorithm and test it on synthetic cycles.
- The public services are `frontend` and `gateway-service`. The latter has no outgoing edges in this data. The only database sink (`rds`/`sql`) is `prod-postgresdb`. The vulnerable services are `auth-service` and `order-service`.
- Neither public service can reach the database in the supplied directed edge list. Therefore the query combining all three assignment examples returns an empty graph. Do not invent missing edges or change data to force a nonempty result. Use synthetic fixtures and individual filters for positive tests.

Validate malformed inputs, preserve direction, include isolated nodes, and deduplicate edges. A repository may use the registered name `train-ticket-be` independently of the actual filename.

## 8. Tests and acceptance criteria

Use small synthetic graphs to test the algorithm independently of FastAPI. Then add loader and API tests.

Required cases:

- One contains filter with a valid and invalid branch converging at a common node (distinct masks must not merge).
- Multiple contains filters satisfied by different vertices; one vertex satisfying multiple filters; filters with no match.
- Two separate branches collectively satisfying all filters but neither satisfying all on one walk (empty result).
- Multiple compatible START/SINK predicates; contradictory START/SINK predicates; missing categories and defaults.
- Multiple valid starts and ends; include the matching masks of start/end vertices themselves.
- A cycle where revisiting an original vertex with a different mask is necessary; also a cycle with an unchanged mask (termination).
- A state reached from multiple predecessors: preserve every reverse transition, even after the destination state was visited.
- Full-mask state at an invalid endpoint or dead end must not be accepted; a nonterminal eligible endpoint must not prevent exploring other valid continuations.
- Nodes participating in valid walks but an edge between them that does not (no induced-subgraph shortcut).
- Single-vertex valid walk, isolated vertices, no filters, and no accepting states.
- Repeated queries with different filters against the same graph: no mutation or cross-query leakage.
- JSON loader normalization of scalar targets and handling of the undeclared vertex; actual supplied dataset with the combined filters returns empty.
- API validation, unknown graph name, successful result shape, empty result and preservation of metadata.

Run `python -m pytest` after implementation, adapting to the repository's tooling. Never claim tests pass without running them. Avoid overengineering; the assignment is complete when the requirements, documented assumptions, and tests are satisfied.

## 9. README and implementation order

Implement in small steps: graph models and loader; filters and QueryPlan; forward/reverse DFS; facade and repository; FastAPI endpoint; tests and README. Work only on the stage the user requests, rather than assuming permission to implement everything at once.

The README should explain setup/run/test commands, example API requests, architecture, filter AND semantics, default and sink behavior, state-graph algorithm and complexity, repeated-vertex assumption, result union semantics and the supplied JSON inconsistencies. Mention SCC compression only as an optional future optimization, if useful; it is not required for this solution.

Keep implementation decisions aligned with this file unless the user explicitly changes them. If a requirement is ambiguous or conflicts with the repository, explain the issue and distinguish facts from proposed decisions. Do not commit, push or deploy unless asked.
