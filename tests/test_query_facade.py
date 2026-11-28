import json
from unittest.mock import Mock

import pytest

from backslash_backend.domain import Edge, Filter, FilterType, Graph, Node, QueryPlan
from backslash_backend.domain.errors import GraphNotFoundError
from backslash_backend.infrastructure import GraphLoader, GraphRepository
from backslash_backend.services import GraphQueryFacade, QueryEngine


def test_facade_retrieves_graph_builds_plan_and_returns_engine_graph():
    graph = Graph([Node("s"), Node("t")], [Edge("s", "t")])
    result = Graph([graph.get_node("t")])
    repository = Mock(spec=GraphRepository)
    repository.get.return_value = graph
    engine = Mock(spec=QueryEngine)
    engine.execute.return_value = result
    filters = [
        Filter(FilterType.START, lambda node: node.id == "s"),
        Filter(FilterType.SINK, lambda node: node.id == "t"),
        Filter(FilterType.CONTAINS, lambda node: node.id == "s"),
    ]

    returned = GraphQueryFacade(repository, engine).execute("registered", filters)

    assert returned is result
    repository.get.assert_called_once_with("registered")
    engine.execute.assert_called_once_with(graph, QueryPlan(
        start_nodes={"s"}, end_nodes={"t"}, node_masks={"s": 1, "t": 0}, full_mask=1,
    ))


def test_unknown_graph_error_propagates_without_running_engine():
    error = GraphNotFoundError("unknown graph")
    repository = Mock(spec=GraphRepository)
    repository.get.side_effect = error
    engine = Mock(spec=QueryEngine)

    with pytest.raises(GraphNotFoundError) as caught:
        GraphQueryFacade(repository, engine).execute("unknown", [])

    assert caught.value is error
    engine.execute.assert_not_called()


def test_engine_errors_propagate_to_the_caller():
    repository = Mock(spec=GraphRepository)
    repository.get.return_value = Graph()
    engine = Mock(spec=QueryEngine)
    error = RuntimeError("engine failure")
    engine.execute.side_effect = error

    with pytest.raises(RuntimeError) as caught:
        GraphQueryFacade(repository, engine).execute("registered", [])

    assert caught.value is error


def test_real_facade_caches_original_graph_and_keeps_query_results_independent(tmp_path):
    path = tmp_path / "graph.json"
    path.write_text(json.dumps({
        "nodes": [{"name": "s", "publicExposed": True}, {"name": "t", "kind": "sql"}],
        "edges": [{"from": "s", "to": ["t"], "port": 5432}],
    }), encoding="utf-8")
    loader = Mock(wraps=GraphLoader())
    repository = GraphRepository(loader, {"example": path})
    facade = GraphQueryFacade(repository, QueryEngine())

    full = facade.execute("example", [])
    only_sink = facade.execute("example", [Filter(FilterType.START, lambda node: node.id == "t")])
    empty = facade.execute("example", [Filter(FilterType.CONTAINS, lambda node: False)])

    assert isinstance(full, Graph)
    assert set(full.nodes) == {"s", "t"}
    assert set(only_sink.nodes) == {"t"}
    assert only_sink.edges == ()
    assert dict(empty.nodes) == {}
    assert empty.edges == ()
    cached = repository.get("example")
    assert set(cached.nodes) == {"s", "t"}
    assert full.get_node("s") is cached.get_node("s")
    assert full.edges[0] is cached.edges[0]
    assert full.edges[0].properties == {"port": 5432}
    loader.create.assert_called_once_with(path)
