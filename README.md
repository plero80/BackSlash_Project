# Backslash backend

Python 3.13 project managed with uv. The API stage provides request validation,
response schemas, and `POST /graphs/query`. Domain graph models are available.
Graph loading, the repository, filter execution, and the application facade are
pending. Until a facade is connected, valid queries return `503 Service Unavailable`.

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
`contains`. The application stage will combine filters using AND on the same
walk, restrict sinks to `rds`/`sql`, and treat missing properties as nonmatches.
For vulnerabilities, `non_empty` means a nonempty vulnerability list.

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
`ValueError`. Every edge endpoint must be declared. The future loader will handle
the supplied dataset's undeclared node before constructing a graph.

`get_node` and `get_neighbors` raise `KeyError` for unknown IDs. Subgraph creation
requires existing node IDs and existing edges whose endpoints are selected.
It includes exactly the requested edges, even when other edges connect the
selected nodes; requesting nodes with no edges preserves isolated vertices.
There is no traversal or filter state on these models.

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
