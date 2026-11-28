from copy import deepcopy
from dataclasses import dataclass, field

from fastapi.testclient import TestClient
import pytest

from backslash_backend.api.dependencies import GraphNotFoundError
from backslash_backend.api.schemas import FilterRequest, GraphResponse
from backslash_backend.main import create_app


@dataclass
class FakeFacade:
    result: GraphResponse = field(default_factory=lambda: GraphResponse(nodes=[], edges=[]))
    error: Exception | None = None
    calls: list[tuple[str, list[FilterRequest]]] = field(default_factory=list)

    def execute(self, graph_name: str, filters: list[FilterRequest]) -> GraphResponse:
        self.calls.append((graph_name, filters))
        if self.error is not None:
            raise self.error
        return self.result


def test_query_delegates_validated_filters_and_preserves_graph_metadata():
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
    facade = FakeFacade(result=GraphResponse.model_validate(graph))

    with TestClient(create_app(facade)) as client:
        response = client.post("/graphs/query", json={"graph_name": "train-ticket-be", "filters": filters})

    assert response.status_code == 200
    assert response.json() == original
    assert graph == original
    assert len(facade.calls) == 1
    graph_name, received = facade.calls[0]
    assert graph_name == "train-ticket-be"
    assert all(isinstance(item, FilterRequest) for item in received)
    assert [item.model_dump(exclude_unset=True) for item in received] == filters
    assert received[0].operator == "eq"
    assert received[0].value is True


def test_omitted_filters_and_empty_results():
    facade = FakeFacade()
    with TestClient(create_app(facade)) as client:
        response = client.post("/graphs/query", json={"graph_name": "train-ticket-be"})

    assert response.status_code == 200
    assert response.json() == {"nodes": [], "edges": []}
    assert facade.calls == [("train-ticket-be", [])]


@pytest.mark.parametrize("operator,value", [("eq", None), ("in", []), ("eq", {"custom": [True, 1]})])
def test_valid_operator_values_are_forwarded_without_coercion(operator, value):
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
    assert received.operator == operator
    assert received.value == value
    assert "value" in received.model_fields_set


@pytest.mark.parametrize(
    "filter_body",
    [
        {},
        {"type": "unknown", "field": "kind", "value": "rds"},
        {"type": "start", "field": "", "value": True},
        {"type": "start", "field": "   ", "value": True},
        {"type": "start", "field": 12, "value": True},
        {"type": "start", "field": "kind", "operator": "eval", "value": "rds"},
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
    assert models["FilterRequest"]["properties"]["operator"]["default"] == "eq"
    assert models["NodeResponse"]["additionalProperties"] is True
    assert "from" in models["EdgeResponse"]["properties"]
    assert "source" not in models["EdgeResponse"]["properties"]
