# Backslash graph query API

A Python 3.13+ / FastAPI backend that loads the supplied microservice graph and
returns the nodes and directed edges participating in routes that satisfy a query.

## Solution and decisions

The graph is loaded on first access and cached in memory;
Pydantic validates HTTP requests, a facade coordinates the
query, and separate resolver and engine components handle graph logic. Query
state stays local to each request.

Filters combine using **AND**: START conditions apply to the first node, SINK
conditions to the last, and each CONTAINS condition must match at least one node
on the same route. Different CONTAINS conditions may match different nodes.
The shared registry in `src/backslash_backend/api/filter_operators.py` defines comparisons and their
validation rules (`eq`, `in`, `non_empty`). New operators can be added there
without changing the traversal algorithm.

To avoid enumerating routes, an iterative DFS visits `(node_id, mask)` states.
Each bit records a CONTAINS condition satisfied so far. Keeping different masks
separate prevents combining conditions from unrelated routes. A reverse DFS over
these states starts at eligible endpoints with every required bit set and
collects exactly the original nodes and edges belonging to valid routes.

For `V` nodes, `E` edges, and `k` CONTAINS filters, worst-case traversal time and
space are `O((V + E) * 2^k)`, assuming constant-cost mask operations. Only reachable
states are stored; the exponential dependence makes this suited to small `k`.

## Assumptions

- Routes follow edge direction and may revisit nodes: they are walks, including
  single-node walks with no edges.
- Omitted START or SINK filters allow any node at that endpoint. No filters return
  the entire graph. Contradictory endpoint filters or no valid route return an empty graph.
- SINK is a property-based endpoint condition; matching nodes may have outgoing
  edges. Missing properties do not match filters.
- The result is a visualization-oriented union, retaining original metadata.
  Each returned edge must participate in a valid walk, but recombining returned
  edges may form additional walks that do not satisfy the query.

## Supplied data

Scalar edge targets are normalized to lists. The undeclared `assurance-service`
gets a name-only placeholder and a warning, preserving connections without
inventing metadata. Neither public service can reach `prod-postgresdb` in the
supplied edge directions, so the combined example below returns an empty graph.
Synthetic tests cover positive results, cycles, and multiple filter conditions.

## Run and test

With Docker running, build and start the API from the repository checkout:

```powershell
docker build -t backslash-backend .
docker run --rm -p 127.0.0.1:8000:8000 backslash-backend
```

The image includes Python, locked runtime dependencies, and the supplied dataset.

From the repository checkout, with Python 3.13+ and uv:

```powershell
uv sync --locked
uv run backslash-backend
```

Open <http://127.0.0.1:8000/docs> to try the API. Run tests separately:

```powershell
uv run --locked python -m pytest
```

Send this body to `POST /graphs/query`:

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
