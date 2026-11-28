# Backslash backend

Python 3.13 project managed with uv. The API stage provides request validation,
response schemas, and `POST /graphs/query`. Domain graph and filter models, query
planning, a JSON graph loader, and an in-memory graph repository are available.
Route traversal and the application facade are pending. Until a facade is connected, valid queries return
`503 Service Unavailable`.

## Run

```powershell
uv sync --locked
uv run backslash-backend
```

Open http://127.0.0.1:8000/docs for interactive API documentation. The OpenAPI
schema is available at `/openapi.json`. For automatic reload during development:

```powershell
uv run uvicorn backslash_backend.main:app --reload
```

## Query contract

Send JSON to `POST /graphs/query`:

```json
{
  "graph_name": "train-ticket-be",
  "filters": [
    {"type": "start", "field": "publicExposed", "value": true},
    {"type": "sink", "field": "kind", "operator": "in", "value": ["rds", "sql"]},
    {"type": "contains", "field": "vulnerabilities", "operator": "non_empty"}
  ]
}
```

Graph names are registered identifiers containing ASCII letters, digits,
hyphens, and underscores, starting with a letter or digit. File paths are
rejected. Field names are nonblank strings and are not restricted to a fixed
set of node properties. Unknown request keys are rejected to catch typos.

| Operator | Value |
| --- | --- |
| `eq` (default) | Required; any JSON value, including explicit `null` |
| `in` | Required JSON array; an empty array is valid and matches nothing |
| `non_empty` | Omit `value`, including `null`; tests for a nonempty collection |

`filters` defaults to an empty list. Categories are `start`, `sink`, and
`contains`. Filters must combine using AND on the same walk. Query planning
combines endpoint predicates; the requested predicates define which kinds or
other properties qualify as endpoints. The `rds`/`sql` condition above is an
example, and additional kinds can be supplied in its `value` array. The future
engine will enforce all CONTAINS conditions along the walk. API predicate
conversion is pending and must treat missing properties as nonmatches. For
vulnerabilities, `non_empty` means a nonempty vulnerability list.

A successful response has this shape (illustrative data):

```json
{
  "nodes": [{"name": "service-a", "publicExposed": true}, {"name": "db", "kind": "rds"}],
  "edges": [{"from": "service-a", "to": ["db"]}]
}
```

Node and edge metadata is preserved. Edge targets are always arrays. An empty
result is `200 OK` with `{"nodes": [], "edges": []}`. Invalid requests return
`422`, an unregistered graph reported by the facade returns `404`, and a missing
facade returns `503`. Request validation also works before a facade is configured.

## Graph models

`backslash_backend.domain` exports `Node`, `Edge`, and `Graph`. These models use
only the standard library and do not depend on the API or file storage.

```python
from backslash_backend.domain import Edge, Graph, Node

graph = Graph(
    nodes=[Node("service-a", {"publicExposed": True}), Node("db", {"kind": "rds"})],
    edges=[Edge("service-a", "db")],
)
neighbors = graph.get_neighbors("service-a")  # frozenset({"db"})
subgraph = graph.create_subgraph({"service-a", "db"}, {Edge("service-a", "db")})
```

`Node.id` is the original node name. Its dynamic `properties` dictionary always
contains the matching `name` and preserves all supplied fields and nested values.
A node with no other properties is valid. `Edge` stores a directed source/target
pair and optional extra properties; edge equality and hashing use the endpoints.

Graph topology is read-only through its public interface. Node IDs and edge
endpoints are frozen. Metadata is copied when creating a node or edge and remains
ordinary Python data; treat it as read-only after construction. Subgraphs reuse
original node and edge objects, retaining their metadata and insertion order.

Cycles, self-loops, isolated nodes, and empty graphs are supported. Matching
duplicate nodes and edges are deduplicated; conflicting properties raise
`ValueError`. Every edge endpoint must be declared. The loader handles
undeclared nodes before constructing a graph, as described below.

`get_node` and `get_neighbors` raise `KeyError` for unknown IDs. Subgraph creation
requires existing node IDs and existing edges whose endpoints are selected.
It includes exactly the requested edges, even when other edges connect the
selected nodes; requesting nodes with no edges preserves isolated vertices.
There is no traversal or filter state on these models.

## Domain filters

`backslash_backend.domain` also exports `FilterType` and `Filter`.
`FilterType` has three string values: `START` (`"start"`), `SINK` (`"sink"`), and
`CONTAINS` (`"contains"`). A `Filter` pairs one of these categories with a callable
that accepts a `Node` and returns a boolean:

```python
from backslash_backend.domain import Filter, FilterType, Node

public_start = Filter(
    type=FilterType.START,
    predicate=lambda node: node.properties.get("publicExposed") is True,
)
assert public_start.matches(Node("gateway", {"publicExposed": True}))
assert not public_start.matches(Node("internal"))
```

`Filter` is frozen, so its category and predicate cannot be reassigned. Predicates
should inspect nodes without modifying them. `matches` evaluates the predicate
for the given node and propagates any error it raises.

The category describes where the condition applies along a route. The resolver
uses it to build the query plan. Translating API requests into predicates and
executing walks remain part of the future application stage.

## Filter resolver and query plan

For an existing graph and list of domain filters:

```python
from backslash_backend.services.filter_resolver import FilterResolver

resolver = FilterResolver(filters, graph)
plan = resolver.resolve()
```

`resolve()` calls `build_start_set()`, `build_sink_set()`, and
`build_contains_masks()` and returns a `QueryPlan` containing:

- `start_nodes`: IDs matching all START predicates.
- `end_nodes`: IDs matching all SINK predicates.
- `node_masks`: a mask for each node describing which CONTAINS predicates it matches.
- `full_mask`: the mask with every required CONTAINS bit set.

If a START or SINK category is absent, every node is eligible for that position.
If its supplied predicates have no common matches, the corresponding set stays
empty. SINK predicates fully determine endpoint eligibility; the resolver has no
hardcoded kinds or properties. Nodes with outgoing edges can be eligible ends;
node degree is not used to identify sinks. For example, a predicate can select
`rds`/`sql` databases, include `sqs` queues, or match another property entirely.
Each CONTAINS filter receives one bit in input order,
including filters matching no nodes. With no CONTAINS filters, all masks are zero.

Every call creates new sets and a new mask dictionary. These belong to the query
plan and do not modify the cached graph or node properties. The future facade
will pass the graph and plan to the query engine for traversal.

## State graph

`backslash_backend.domain` exports `State` and `StateGraph` for the future query
engine. A `State` is `(node_id, accumulated_mask)`: the mask records CONTAINS
conditions satisfied along the walk so far. For example, `("service-a", 0)` and
`("service-a", 1)` are different states even though they refer to the same node.

Each query creates its own `StateGraph` with three initially empty collections:

- `visited`: states already discovered by forward traversal.
- `reverse_adj`: each destination state mapped to its predecessor states.
- `accepting`: states the engine has checked against the endpoint set and full mask.

`add_transition(source, target)` stores the forward transition as
`reverse_adj[target].add(source)`. It retains every predecessor, even if the
target is already visited, and deduplicates repeated transitions. It leaves
visited and accepting membership to the engine. Isolated accepting states are
valid even when they have no reverse transitions.

The container does not perform DFS, evaluate filters, or modify the original
graph. Reverse traversal will use its predecessor mapping to recover the
original nodes and directed edges participating in valid walks.

## Graph loader

`GraphLoader.create(file_path)` reads a UTF-8 JSON file (with an optional BOM),
converts its records to `Node` and `Edge` objects, and returns a fresh `Graph`.
Use it from the project directory with the supplied dataset:

```python
from backslash_backend.infrastructure import GraphLoader

loader = GraphLoader()
graph = loader.create("data/train-ticket-be.json")
```

The root must be an object containing `nodes` and `edges` arrays. Each node must
have a nonblank string `name`; other fields remain dynamic and are preserved.
Each edge entry must have a nonblank string `from` and a `to` containing either
one nonblank string or an array of them. An empty target array creates no edges.
Grouped targets produce individual directed edges, each preserving the entry's
extra metadata. Empty graphs, isolated nodes, and cycles are valid.

The loader creates a name-only placeholder for each undeclared edge endpoint and
logs one warning per missing name per load. This is an explicit application
policy: it retains supplied connections without inventing node attributes.
Identical duplicates are deduplicated by `Graph`; conflicting duplicates fail.
Malformed structures raise `ValueError` with the record's array index when
applicable. JSON syntax errors raise `json.JSONDecodeError` (a `ValueError`), and
file errors such as `FileNotFoundError` propagate to the caller.

`data/train-ticket-be.json` is copied byte-for-byte from the supplied ZIP. It has
46 declared nodes and 98 unique directed edges. Loading produces 47 nodes after
adding the undeclared `assurance-service`. The scalar target on
`consign-service` is normalized to one edge. Source data is never rewritten.

## Graph repository

`backslash_backend.infrastructure.GraphRepository` receives a loader and a mapping
of graph names to trusted file paths at application startup:

```python
from backslash_backend.infrastructure import GraphLoader, GraphRepository

repository = GraphRepository(
    loader=GraphLoader(),
    graph_paths={"train-ticket-be": "data/train-ticket-be.json"},
)
graph = repository.get("train-ticket-be")  # Loads the JSON on first access.
assert repository.get("train-ticket-be") is graph
```

Construction validates and copies the mapping without reading graph files.
`get` checks the configured name, calls `loader.create(file_path)` on the first
request, and caches the result. Later requests return the same graph object,
preserving its nodes, edges, and metadata. Callers should treat that graph as
read-only. Each repository instance has its own configuration and cache.

A lock prevents concurrent requests from loading the same graph twice. Loader
errors propagate without being cached, allowing a later request to retry after
the file is fixed. Successful graphs remain cached for the repository's lifetime;
file changes do not automatically reload them. Manual `register()` calls are
replaced by the constructor's `graph_paths` mapping.

Names follow the API's identifier format, are case-sensitive, and do not represent
file paths. Invalid names raise `ValueError`. Unknown valid names raise the shared
`backslash_backend.domain.errors.GraphNotFoundError`, which the API maps to `404`.
File parsing belongs to `GraphLoader`.

The future facade will receive this repository and only call
`repository.get(graph_name)`. Application startup constructs and connects the
loader, repository, and facade.

## Connect the application stage

`backslash_backend.main.create_app(query_facade=...)` accepts an object with an
`execute(graph_name, filters)` method matching the protocol in
`api/dependencies.py`. It receives validated `FilterRequest` objects and returns
a `GraphResponse`. The application adapter should convert these API models to
domain filters and convert the resulting domain graph back to the response.
Raise `GraphNotFoundError` for an unregistered graph. The API does not interpret
graph names as paths or perform traversal.

The facade is attached to each app instance, so tests and future application
wiring can supply their own implementation without changing the HTTP route.

## Tests

```powershell
uv run --locked python -m pytest
```

API tests use a fake facade to exercise delegation, validation, HTTP errors,
metadata serialization, and OpenAPI documentation. They do not claim to test
graph algorithms, which have not been implemented. The HTTP tests use
[FastAPI's TestClient](https://fastapi.tiangolo.com/tutorial/testing/).

Graph model tests cover direction, cycles, isolated vertices, metadata
preservation, duplicate handling, invalid references, and exact subgraph selection.

Domain filter tests cover node predicates for the three categories, custom node
properties, and propagation of predicate errors.

Resolver tests cover endpoint intersections and defaults, extensible sink predicates,
CONTAINS masks, empty graphs, and isolation between query plans.

State graph tests cover distinct masks on the same node, converging transitions,
cycles, self-loops, isolated accepting states, and isolation between queries.

Repository tests cover loading on demand, repeated and concurrent lookups,
independent caches, configuration isolation, name validation, and failed-load retries.

Loader tests cover JSON validation, scalar and grouped targets, dynamic metadata,
placeholder warnings, duplicates, repeated loads, and the supplied dataset.
