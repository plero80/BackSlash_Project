from concurrent.futures import ThreadPoolExecutor, TimeoutError
import json
from pathlib import Path
from threading import Event
from unittest.mock import Mock, call

import pytest

from backslash_backend.domain import Edge, Graph, Node
from backslash_backend.domain.errors import GraphNotFoundError
from backslash_backend.infrastructure import GraphLoader, GraphRepository


def test_first_get_uses_injected_loader_and_repeated_gets_preserve_graph_identity():
    node = Node("service-a", {"custom": {"tags": ["public"]}})
    edge = Edge("service-a", "db", {"protocol": "sql"})
    graph = Graph([node, Node("db", {"kind": "rds"})], [edge])
    loader = Mock(spec=GraphLoader)
    loader.create.return_value = graph
    path = Path("data/actual-filename.json")
    repository = GraphRepository(loader, {"train-ticket-be": path})
    loader.create.assert_not_called()

    for _ in range(2):
        retrieved = repository.get("train-ticket-be")
        assert retrieved is graph
        assert retrieved.get_node("service-a") is node
        assert retrieved.get_node("service-a").properties["custom"] == {"tags": ["public"]}
        assert retrieved.edges[0] is edge
        assert retrieved.edges[0].properties == {"protocol": "sql"}
        assert retrieved.get_neighbors("service-a") == {"db"}
    loader.create.assert_called_once_with(path)


def test_only_requested_graphs_are_loaded_and_empty_graphs_are_cached():
    populated = Graph([Node("a")])
    empty = Graph()
    loader = Mock(spec=GraphLoader)
    loader.create.side_effect = [populated, empty]
    repository = GraphRepository(loader, {"populated": "one.json", "empty": "two.json"})

    assert repository.get("populated") is populated
    assert repository.get("populated") is populated
    loader.create.assert_called_once_with(Path("one.json"))
    assert repository.get("empty") is empty
    assert repository.get("empty") is empty
    assert loader.create.call_args_list == [call(Path("one.json")), call(Path("two.json"))]


def test_unknown_names_never_reach_loader_and_do_not_affect_known_graphs():
    loader = Mock(spec=GraphLoader)
    loader.create.return_value = Graph()
    repository = GraphRepository(loader, {"known": "actual-filename.json"})
    for name in ("missing", "actual-filename"):
        with pytest.raises(GraphNotFoundError, match=name):
            repository.get(name)
    loader.create.assert_not_called()
    assert repository.get("known") is loader.create.return_value


def test_constructor_copies_configuration_so_external_changes_do_not_redirect_loading():
    loader = Mock(spec=GraphLoader)
    paths = {"graph": "original.json"}
    repository = GraphRepository(loader, paths)
    paths["graph"] = "replacement.json"
    paths["extra"] = "extra.json"

    repository.get("graph")
    loader.create.assert_called_once_with(Path("original.json"))
    with pytest.raises(GraphNotFoundError):
        repository.get("extra")


def test_repository_instances_have_independent_caches():
    first_graph = Graph([Node("a")])
    second_graph = Graph([Node("b")])
    loader = Mock(spec=GraphLoader)
    loader.create.side_effect = [first_graph, second_graph]
    first = GraphRepository(loader, {"graph": "graph.json"})
    second = GraphRepository(loader, {"graph": "graph.json"})

    assert first.get("graph") is first_graph
    assert second.get("graph") is second_graph
    assert first.get("graph") is first_graph
    assert loader.create.call_count == 2


@pytest.mark.parametrize("name", ["train-ticket-be", "graph_1", "123", "Graph"])
def test_api_compatible_names_are_accepted(name):
    loader = Mock(spec=GraphLoader)
    loader.create.return_value = Graph()
    repository = GraphRepository(loader, {name: "graph.json"})
    assert repository.get(name) is loader.create.return_value


def test_graph_names_are_case_sensitive():
    loader = Mock(spec=GraphLoader)
    repository = GraphRepository(loader, {"Graph": "graph.json"})
    with pytest.raises(GraphNotFoundError):
        repository.get("graph")
    loader.create.assert_not_called()


@pytest.mark.parametrize("name", ["", "  ", " graph", "graph\n", "../graph", r"C:\graph.json", None, 12])
def test_invalid_names_are_rejected_for_configuration_and_lookup(name):
    loader = Mock(spec=GraphLoader)
    with pytest.raises(ValueError, match="Graph names"):
        GraphRepository(loader, {name: "graph.json"})
    repository = GraphRepository(loader, {})
    with pytest.raises(ValueError, match="Graph names"):
        repository.get(name)
    loader.create.assert_not_called()


@pytest.mark.parametrize("failure", [FileNotFoundError("missing file"), ValueError("invalid graph")])
def test_failed_loads_propagate_and_can_be_retried(failure):
    graph = Graph([Node("a")])
    loader = Mock(spec=GraphLoader)
    loader.create.side_effect = [failure, graph]
    repository = GraphRepository(loader, {"graph": "graph.json"})

    with pytest.raises(type(failure)) as caught:
        repository.get("graph")
    assert caught.value is failure
    assert repository.get("graph") is graph
    assert repository.get("graph") is graph
    assert loader.create.call_count == 2


def test_loader_key_error_is_not_misreported_as_unknown_graph():
    loader = Mock(spec=GraphLoader)
    error = KeyError("loader bug")
    loader.create.side_effect = error
    repository = GraphRepository(loader, {"graph": "graph.json"})
    with pytest.raises(KeyError) as caught:
        repository.get("graph")
    assert caught.value is error


def test_real_file_can_be_fixed_after_failed_load_and_is_then_cached(tmp_path):
    path = tmp_path / "graph.json"
    loader = Mock(wraps=GraphLoader(), spec=GraphLoader)
    repository = GraphRepository(loader, {"graph": path})
    with pytest.raises(FileNotFoundError):
        repository.get("graph")

    path.write_text("{broken", encoding="utf-8")
    with pytest.raises(json.JSONDecodeError):
        repository.get("graph")

    path.write_text('{"nodes": [{"name": "a"}], "edges": []}', encoding="utf-8")
    graph = repository.get("graph")
    assert list(graph.nodes) == ["a"]
    path.unlink()
    assert repository.get("graph") is graph
    assert loader.create.call_count == 3


def test_concurrent_requests_share_one_load_and_one_graph():
    graph = Graph([Node("a")])
    load_started = Event()
    finish_load = Event()
    second_requested = Event()

    def load(path):
        load_started.set()
        assert finish_load.wait(timeout=5)
        return graph

    loader = Mock(spec=GraphLoader)
    loader.create.side_effect = load
    repository = GraphRepository(loader, {"graph": "graph.json"})

    def second_get():
        second_requested.set()
        return repository.get("graph")

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(repository.get, "graph")
        try:
            assert load_started.wait(timeout=5)
            second = pool.submit(second_get)
            assert second_requested.wait(timeout=5)
            with pytest.raises(TimeoutError):
                second.result(timeout=0.1)
        finally:
            finish_load.set()
        assert first.result(timeout=5) is graph
        assert second.result(timeout=5) is graph
    loader.create.assert_called_once_with(Path("graph.json"))


def test_supplied_dataset_can_be_loaded_through_repository():
    path = Path(__file__).resolve().parents[1] / "data" / "train-ticket-be.json"
    repository = GraphRepository(GraphLoader(), {"train-ticket-be": path})
    graph = repository.get("train-ticket-be")
    assert len(graph.nodes) == 47
    assert len(graph.edges) == 98
    assert repository.get("train-ticket-be") is graph
