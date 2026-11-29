import json
import logging
from pathlib import Path

import pytest

from backslash_backend.domain import Edge
from backslash_backend.infrastructure import GraphLoader


@pytest.fixture
def write_graph(tmp_path):
    def write(data):
        path = tmp_path / "graph.json"
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        return path

    return write


def test_create_preserves_properties_direction_and_isolated_nodes(write_graph):
    data = {
        "nodes": [
            {
                "name": "service-a",
                "publicExposed": True,
                "vulnerabilities": [{"severity": "high", "metadata": {"cwe": "CWE-22"}}],
                "custom": {"nested": [None, 1, False, "שלום"]},
            },
            {"name": "db", "kind": "rds"},
            {"name": "queue", "kind": "sqs"},
            {"name": "isolated"},
        ],
        "edges": [
            {"from": "service-a", "to": ["db", "queue"], "metadata": {"protocol": "tcp"}},
            {"from": "db", "to": "queue"},
        ],
    }
    path = write_graph(data)
    before = path.read_bytes()
    graph = GraphLoader().create(str(path))

    assert list(graph.nodes) == ["service-a", "db", "queue", "isolated"]
    for record in data["nodes"]:
        assert graph.get_node(record["name"]).properties == record
    assert graph.get_neighbors("service-a") == {"db", "queue"}
    assert graph.get_neighbors("db") == {"queue"}
    assert graph.get_neighbors("queue") == frozenset()
    assert graph.get_neighbors("isolated") == frozenset()
    assert graph.edges == (Edge("service-a", "db"), Edge("service-a", "queue"), Edge("db", "queue"))
    assert graph.edges[0].properties == {"metadata": {"protocol": "tcp"}}
    assert graph.edges[1].properties == graph.edges[0].properties
    assert graph.edges[0].properties["metadata"] is not graph.edges[1].properties["metadata"]
    assert path.read_bytes() == before


def test_empty_graph_and_empty_target_arrays_are_valid(write_graph):
    loader = GraphLoader()
    empty = loader.create(write_graph({"nodes": [], "edges": []}))
    assert dict(empty.nodes) == {}
    assert empty.edges == ()

    graph = loader.create(write_graph({"nodes": [{"name": "a"}], "edges": [{"from": "a", "to": []}]}))
    assert list(graph.nodes) == ["a"]
    assert graph.edges == ()


def test_cycles_self_loops_and_duplicate_records_are_preserved_or_deduplicated(write_graph):
    graph = GraphLoader().create(write_graph({
        "nodes": [{"name": "a"}, {"name": "b"}, {"name": "a"}],
        "edges": [
            {"from": "a", "to": ["a", "b", "b"], "metadata": {"protocol": "http"}},
            {"from": "a", "to": "b", "metadata": {"protocol": "http"}},
            {"from": "b", "to": "a"},
        ],
    }))

    assert list(graph.nodes) == ["a", "b"]
    assert len(graph.edges) == 3
    assert graph.get_neighbors("a") == {"a", "b"}
    assert graph.get_neighbors("b") == {"a"}


def test_undeclared_sources_and_targets_get_one_placeholder_and_warning(write_graph, caplog):
    path = write_graph({
        "nodes": [{"name": "declared", "kind": "service"}],
        "edges": [
            {"from": "missing-source", "to": ["declared", "missing-target", "missing-target"]},
            {"from": "declared", "to": "missing-target"},
        ],
    })
    with caplog.at_level(logging.WARNING, logger="backslash_backend.infrastructure.graph_loader"):
        graph = GraphLoader().create(path)

    assert list(graph.nodes) == ["declared", "missing-source", "missing-target"]
    assert graph.get_node("missing-source").properties == {"name": "missing-source"}
    assert graph.get_node("missing-target").properties == {"name": "missing-target"}
    assert graph.get_neighbors("missing-source") == {"declared", "missing-target"}
    assert graph.get_neighbors("declared") == {"missing-target"}
    assert len(caplog.records) == 2
    assert all("placeholder" in record.message for record in caplog.records)


@pytest.mark.parametrize("data", [
    None, [], "graph", {}, {"nodes": []}, {"edges": []},
    {"nodes": {}, "edges": []}, {"nodes": [], "edges": None},
])
def test_invalid_root_structure_is_rejected(write_graph, data):
    with pytest.raises(ValueError, match="Graph JSON"):
        GraphLoader().create(write_graph(data))


@pytest.mark.parametrize("node", [None, "a", [], {}, {"name": ""}, {"name": "  "}, {"name": None}, {"name": 12}])
def test_invalid_node_records_include_array_index(write_graph, node):
    path = write_graph({"nodes": [{"name": "valid"}, node], "edges": []})
    with pytest.raises(ValueError, match=r"Invalid nodes\[1\]"):
        GraphLoader().create(path)


@pytest.mark.parametrize("edge", [
    None, "a", [], {},
    {"from": "a"}, {"to": "b"},
    {"from": "", "to": []}, {"from": 12, "to": []},
    {"from": "a", "to": None}, {"from": "a", "to": 12},
    {"from": "a", "to": {}}, {"from": "a", "to": ""},
    {"from": "a", "to": ["b", "  "]},
    {"from": "a", "to": ["b", None]},
    {"from": "a", "to": ["b", 12]},
    {"from": "a", "to": ["b", {}]},
])
def test_invalid_edge_records_include_array_index(write_graph, edge):
    path = write_graph({"nodes": [{"name": "a"}, {"name": "b"}], "edges": [{"from": "a", "to": []}, edge]})
    with pytest.raises(ValueError, match=r"Invalid edges\[1\]"):
        GraphLoader().create(path)


@pytest.mark.parametrize("data", [
    {"nodes": [{"name": "a", "kind": "rds"}, {"name": "a", "kind": "service"}], "edges": []},
    {
        "nodes": [{"name": "a"}, {"name": "b"}],
        "edges": [{"from": "a", "to": "b", "port": 80}, {"from": "a", "to": ["b"], "port": 443}],
    },
])
def test_conflicting_duplicate_metadata_is_rejected(write_graph, data):
    with pytest.raises(ValueError, match="Conflicting properties"):
        GraphLoader().create(write_graph(data))


@pytest.mark.parametrize("record_type", ["node", "edge"])
@pytest.mark.parametrize("values", [(True, 1), (1, True)])
def test_boolean_number_duplicate_conflicts_are_rejected_in_either_order(write_graph, record_type, values):
    data = {"nodes": [{"name": "a"}, {"name": "b"}], "edges": []}
    if record_type == "node":
        data["nodes"] = [{"name": "a", "publicExposed": value} for value in values]
    else:
        data["edges"] = [
            {"from": "a", "to": "b", "metadata": {"enabled": value}}
            for value in values
        ]

    with pytest.raises(ValueError, match=f"Conflicting properties for {record_type}"):
        GraphLoader().create(write_graph(data))


@pytest.mark.parametrize("text", ["", "{broken", '{"nodes": [], "edges": [],}'])
def test_malformed_json_is_rejected(tmp_path, text):
    path = tmp_path / "invalid.json"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(json.JSONDecodeError):
        GraphLoader().create(path)


def test_missing_file_error_propagates(tmp_path):
    with pytest.raises(FileNotFoundError):
        GraphLoader().create(tmp_path / "missing.json")


def test_utf8_bom_is_supported(tmp_path):
    path = tmp_path / "bom.json"
    path.write_text('{"nodes": [{"name": "a"}], "edges": []}', encoding="utf-8-sig")
    assert list(GraphLoader().create(path).nodes) == ["a"]


def test_repeated_loads_are_independent(write_graph):
    path = write_graph({"nodes": [{"name": "a", "metadata": {"tags": ["original"]}}], "edges": []})
    loader = GraphLoader()
    first = loader.create(path)
    first.get_node("a").properties["metadata"]["tags"].append("changed")
    second = loader.create(path)
    assert second is not first
    assert second.get_node("a").properties["metadata"] == {"tags": ["original"]}

def test_supplied_dataset_loads_without_changing_source(caplog):
    path = Path(__file__).resolve().parents[1] / "data" / "train-ticket-be.json"
    original = path.read_bytes()
    raw = json.loads(original)
    with caplog.at_level(logging.WARNING, logger="backslash_backend.infrastructure.graph_loader"):
        graph = GraphLoader().create(path)

    assert len(graph.nodes) == 47
    assert len(graph.edges) == 98
    assert graph.get_node("assurance-service").properties == {"name": "assurance-service"}
    assert graph.get_neighbors("consign-service") == {"consign-price-service"}
    assert graph.get_neighbors("gateway-service") == frozenset()
    for record in raw["nodes"]:
        assert graph.get_node(record["name"]).properties == record
    expected_edges = {
        Edge(entry["from"], target)
        for entry in raw["edges"]
        for target in ([entry["to"]] if isinstance(entry["to"], str) else entry["to"])
    }
    assert set(graph.edges) == expected_edges
    assert len(caplog.records) == 1
    assert "assurance-service" in caplog.records[0].message
    assert path.read_bytes() == original
