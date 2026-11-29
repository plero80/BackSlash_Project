from copy import deepcopy
from dataclasses import dataclass, field
import json

from fastapi.testclient import TestClient
import pytest

from backslash_backend.api.dependencies import GraphNotFoundError
from backslash_backend.api.filter_operators import OPERATORS
from backslash_backend.domain import Edge, Filter, FilterType, Graph, Node
from backslash_backend.infrastructure import GraphLoader, GraphRepository
from backslash_backend.main import app, create_app
from backslash_backend.services import GraphQueryFacade, QueryEngine


@dataclass
class FakeFacade:
    result: Graph = field(default_factory=Graph)
    error: Exception | None = None
    calls: list[tuple[str, list[Filter]]] = field(default_factory=list)

    def execute(self, graph_name: str, filters: list[Filter]) -> Graph:
        self.calls.append((graph_name, filters))
        if self.error is not None:
            raise self.error
        return self.result


def test_query_delegates_domain_filters_and_preserves_graph_metadata():
    graph = {
        "nodes": [
            {
                "name": "service-a",
                "publicExposed": True,
                "vulnerabilities": [{"severity": "high", "metadata": {"cwe": "CWE-22"}}],
                "custom": {"nested": [1, False, None]},
            },
            {"name": "db", "kind": "rds", "metadata": {"engine": "postgres"}},
            {"name": "placeholder"},
        ],
        "edges": [{"from": "service-a", "to": ["db"], "metadata": {"protocol": "sql"}}],
    }
    original = deepcopy(graph)
    filters = [
        {"type": "start", "field": "publicExposed", "value": True},
        {"type": "sink", "field": "kind", "operator": "in", "value": ["rds", "sql"]},
        {"type": "contains", "field": "vulnerabilities", "operator": "non_empty"},
    ]
    facade = FakeFacade(result=Graph(
        [Node(record["name"], record) for record in graph["nodes"]],
        [Edge("service-a", "db", {"metadata": {"protocol": "sql"}})],
    ))

    with TestClient(create_app(facade)) as client:
        response = client.post("/graphs/query", json={"graph_name": "train-ticket-be", "filters": filters})

    assert response.status_code == 200
    assert response.json() == original
    assert graph == original
    assert len(facade.calls) == 1
    graph_name, received = facade.calls[0]
    assert graph_name == "train-ticket-be"
    assert all(isinstance(item, Filter) for item in received)
    assert [item.type for item in received] == [FilterType.START, FilterType.SINK, FilterType.CONTAINS]
    assert received[0].matches(facade.result.get_node("service-a")) is True
    assert received[1].matches(facade.result.get_node("db")) is True
    assert received[2].matches(facade.result.get_node("service-a")) is True
    assert all(item.matches(facade.result.get_node("placeholder")) is False for item in received)


def test_omitted_filters_and_empty_results():
    facade = FakeFacade()
    with TestClient(create_app(facade)) as client:
        response = client.post("/graphs/query", json={"graph_name": "train-ticket-be"})

    assert response.status_code == 200
    assert response.json() == {"nodes": [], "edges": []}
    assert facade.calls == [("train-ticket-be", [])]


@pytest.mark.parametrize("operator,value", [("eq", None), ("in", []), ("eq", {"custom": [True, 1]})])
def test_valid_operator_values_are_converted_to_domain_predicates(operator, value):
    facade = FakeFacade()
    with TestClient(create_app(facade)) as client:
        response = client.post(
            "/graphs/query",
            json={
                "graph_name": "graph_1",
                "filters": [{"type": "contains", "field": "custom", "operator": operator, "value": value}],
            },
        )

    assert response.status_code == 200
    received = facade.calls[0][1][0]
    assert received.type == FilterType.CONTAINS
    assert received.matches(Node("candidate", {"custom": value})) is (operator == "eq")
    assert received.matches(Node("missing-property")) is False


@pytest.mark.parametrize(
    "filter_body",
    [
        {},
        {"type": "unknown", "field": "kind", "value": "rds"},
        {"type": "start", "field": "", "value": True},
        {"type": "start", "field": "   ", "value": True},
        {"type": "start", "field": 12, "value": True},
        {"type": "start", "field": "kind", "operator": "eval", "value": "rds"},
        {"type": "start", "field": "kind", "operator": None, "value": "rds"},
        {"type": "start", "field": "kind", "operator": 1, "value": "rds"},
        {"type": "start", "field": "kind", "operator": [], "value": "rds"},
        {"type": "start", "field": "kind", "operator": {}, "value": "rds"},
        {"type": "start", "field": "kind"},
        {"type": "sink", "field": "kind", "operator": "in"},
        {"type": "sink", "field": "kind", "operator": "in", "value": "rds"},
        {"type": "sink", "field": "kind", "operator": "in", "value": None},
        {"type": "sink", "field": "kind", "operator": "in", "value": {"kind": "rds"}},
        {"type": "contains", "field": "vulnerabilities", "operator": "non_empty", "value": None},
        {"type": "contains", "field": "vulnerabilities", "operator": "non_empty", "value": True},
        {"type": "start", "field": "kind", "value": "rds", "typo": True},
    ],
)
def test_invalid_filters_return_422_without_calling_facade(filter_body):
    facade = FakeFacade()
    with TestClient(create_app(facade)) as client:
        response = client.post(
            "/graphs/query", json={"graph_name": "train-ticket-be", "filters": [filter_body]}
        )

    assert response.status_code == 422
    assert response.json()["detail"]
    assert facade.calls == []


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"graph_name": ""},
        {"graph_name": "   "},
        {"graph_name": 123},
        {"graph_name": "../train-ticket-be"},
        {"graph_name": r"C:\graphs\train-ticket-be.json"},
        {"graph_name": "graph", "filters": None},
        {"graph_name": "graph", "filters": {}},
        {"graph_name": "graph", "filter": []},
    ],
)
def test_invalid_requests_return_422_even_without_a_facade(body):
    with TestClient(create_app()) as client:
        response = client.post("/graphs/query", json=body)

    assert response.status_code == 422
    assert response.json()["detail"]


@pytest.mark.parametrize("content", ["", "{broken", "null", "[]"])
def test_missing_or_malformed_body_returns_422(content):
    with TestClient(create_app()) as client:
        response = client.post("/graphs/query", content=content, headers={"Content-Type": "application/json"})

    assert response.status_code == 422


def test_unknown_graph_returns_404_without_exposing_internal_error_details():
    facade = FakeFacade(error=GraphNotFoundError("internal repository details"))
    with TestClient(create_app(facade)) as client:
        response = client.post("/graphs/query", json={"graph_name": "missing"})

    assert response.status_code == 404
    assert response.json() == {"detail": "Graph 'missing' was not found."}


def test_unexpected_facade_error_is_not_misreported_as_unknown_graph():
    facade = FakeFacade(error=KeyError("internal bug"))
    with TestClient(create_app(facade), raise_server_exceptions=False) as client:
        response = client.post("/graphs/query", json={"graph_name": "graph"})

    assert response.status_code == 500
    assert "internal bug" not in response.text


def test_unconfigured_app_returns_503_and_does_not_reuse_another_apps_facade():
    facade = FakeFacade()
    with TestClient(create_app(facade)) as configured, TestClient(create_app()) as unconfigured:
        body = {"graph_name": "train-ticket-be"}
        assert configured.post("/graphs/query", json=body).status_code == 200
        response = unconfigured.post("/graphs/query", json=body)

    assert response.status_code == 503
    assert "not configured" in response.json()["detail"]
    assert len(facade.calls) == 1


def test_openapi_documents_query_validation_errors_and_graph_shape():
    with TestClient(create_app()) as client:
        assert client.get("/docs").status_code == 200
        response = client.get("/openapi.json")

    assert response.status_code == 200
    schema = response.json()
    operation = schema["paths"]["/graphs/query"]["post"]
    assert operation["requestBody"]["required"] is True
    assert {"200", "404", "422", "503"} <= operation["responses"].keys()
    models = schema["components"]["schemas"]
    operator_schema = models["FilterRequest"]["properties"]["operator"]
    assert operator_schema["default"] == "eq"
    assert set(operator_schema["enum"]) == set(OPERATORS)
    assert models["NodeResponse"]["additionalProperties"] is True
    assert "from" in models["EdgeResponse"]["properties"]
    assert "source" not in models["EdgeResponse"]["properties"]


@pytest.mark.parametrize("base_operator,valid_value,invalid_value,actual", [
    ("eq", {"value": {"nested": [True]}}, {}, {"nested": [True]}),
    ("in", {"value": ["rds", "sql"]}, {"value": "rds"}, "rds"),
    ("non_empty", {}, {"value": None}, [{"severity": "high"}]),
])
def test_registering_an_operator_updates_validation_mapping_and_documentation(
    monkeypatch, base_operator, valid_value, invalid_value, actual,
):
    # Adding a registry entry must work without changing the schema or mapper.
    name = "custom_operator"
    definition = OPERATORS[base_operator]
    monkeypatch.setitem(OPERATORS, name, definition)
    facade = FakeFacade()
    condition = {"type": "contains", "field": "custom", "operator": name}

    with TestClient(create_app(facade)) as client:
        valid = client.post("/graphs/query", json={
            "graph_name": "graph_1", "filters": [{**condition, **valid_value}],
        })
        invalid = client.post("/graphs/query", json={
            "graph_name": "graph_1", "filters": [{**condition, **invalid_value}],
        })
        schema = client.get("/openapi.json").json()

    assert valid.status_code == 200
    assert invalid.status_code == 422
    assert len(facade.calls) == 1
    node_filter = facade.calls[0][1][0]
    assert node_filter.matches(Node("candidate", {"custom": actual})) is True
    assert node_filter.matches(Node("missing")) is False
    operator_schema = schema["components"]["schemas"]["FilterRequest"]["properties"]["operator"]
    assert name in operator_schema["enum"]
    assert f"{name}: {definition['description']}" in operator_schema["description"]


def test_real_facade_runs_http_filters_and_serializes_exact_edges(tmp_path):
    data = {
        "nodes": [
            {"name": "s", "publicExposed": True},
            {"name": "vulnerable", "vulnerabilities": [{"severity": "high"}]},
            {"name": "clean", "vulnerabilities": []},
            {"name": "db", "kind": "sql", "metadata": {"engine": "postgres"}},
            {"name": "queue", "kind": "sqs"},
        ],
        "edges": [
            {"from": "s", "to": ["vulnerable", "clean", "queue"]},
            {"from": "vulnerable", "to": ["db"], "metadata": {"port": 5432}},
            {"from": "clean", "to": ["db"]},
        ],
    }
    path = tmp_path / "graph.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    repository = GraphRepository(GraphLoader(), {"example": path})
    facade = GraphQueryFacade(repository, QueryEngine())
    body = {
        "graph_name": "example",
        "filters": [
            {"type": "start", "field": "publicExposed", "value": True},
            {"type": "sink", "field": "kind", "operator": "in", "value": ["rds", "sql"]},
            {"type": "contains", "field": "vulnerabilities", "operator": "non_empty"},
        ],
    }

    with TestClient(create_app(facade)) as client:
        response = client.post("/graphs/query", json=body)
        assert response.status_code == 200
        assert response.json() == {
            "nodes": [data["nodes"][0], data["nodes"][1], data["nodes"][3]],
            "edges": [
                {"from": "s", "to": ["vulnerable"]},
                {"from": "vulnerable", "to": ["db"], "metadata": {"port": 5432}},
            ],
        }

        queue_response = client.post("/graphs/query", json={
            "graph_name": "example",
            "filters": [body["filters"][0], {"type": "sink", "field": "kind", "value": "sqs"}],
        })
        assert queue_response.status_code == 200
        assert queue_response.json() == {
            "nodes": [data["nodes"][0], data["nodes"][4]],
            "edges": [{"from": "s", "to": ["queue"]}],
        }

        full_response = client.post("/graphs/query", json={"graph_name": "example"})
        assert full_response.status_code == 200
        assert full_response.json()["nodes"] == data["nodes"]
        assert len(full_response.json()["edges"]) == 5
        missing = client.post("/graphs/query", json={"graph_name": "missing"})
        assert missing.status_code == 404

    assert len(repository.get("example").nodes) == 5
    assert len(repository.get("example").edges) == 5


def test_default_server_app_executes_queries_on_the_supplied_dataset():
    with TestClient(app) as client:
        response = client.post("/graphs/query", json={"graph_name": "train-ticket-be"})
        assert response.status_code == 200
        assert len(response.json()["nodes"]) == 47
        assert len(response.json()["edges"]) == 98

        combined = client.post("/graphs/query", json={
            "graph_name": "train-ticket-be",
            "filters": [
                {"type": "start", "field": "publicExposed", "value": True},
                {"type": "sink", "field": "kind", "operator": "in", "value": ["rds", "sql"]},
                {"type": "contains", "field": "vulnerabilities", "operator": "non_empty"},
            ],
        })
        assert combined.status_code == 200
        assert combined.json() == {"nodes": [], "edges": []}
