from dataclasses import FrozenInstanceError

import pytest

from backslash_backend.domain import Edge, Graph, Node


def test_node_retains_dynamic_properties_and_copies_input_metadata():
    properties = {
        "name": "service-a",
        "publicExposed": True,
        "vulnerabilities": [{"severity": "high", "metadata": {"cwe": "CWE-22"}}],
        "custom": [None, 1, False],
    }
    node = Node("service-a", properties)

    assert node.properties == properties
    properties["vulnerabilities"][0]["severity"] = "low"
    properties["custom"].append("new")
    assert node.properties["vulnerabilities"][0]["severity"] == "high"
    assert node.properties["custom"] == [None, 1, False]

def test_node_creation():
    properties = {
        "jumping" : True
    }
    node_a = Node("a", properties)
    node_b = Node("b")
    assert node_a != node_b
    print(node_a)


def test_edge_creation():
    edge = Edge("a", "b")
    assert edge.source == "a"
    assert edge.target == "b"
    print(edge)


def test_name_only_node_and_automatic_name_property():
    assert Node("placeholder").properties == {"name": "placeholder"}
    assert Node("db", {"kind": "rds"}).properties == {"name": "db", "kind": "rds"}


def test_conflicting_node_name_is_rejected():
    with pytest.raises(ValueError, match="name must match"):
        Node("service-a", {"name": "service-b"})


@pytest.mark.parametrize("invalid_id", ["", "  ", None, 12])
def test_invalid_node_ids_and_edge_endpoints_are_rejected(invalid_id):
    with pytest.raises(ValueError):
        Node(invalid_id)
    with pytest.raises(ValueError):
        Edge(invalid_id, "valid")
    with pytest.raises(ValueError):
        Edge("valid", invalid_id)


def test_edge_identity_is_directed_and_independent_of_metadata():
    properties = {"metadata": {"protocol": "sql"}}
    edge = Edge("service-a", "db", properties)

    assert edge == Edge("service-a", "db")
    assert len({edge, Edge("service-a", "db")}) == 1
    assert edge != Edge("db", "service-a")
    properties["metadata"]["protocol"] = "changed"
    assert edge.properties == {"metadata": {"protocol": "sql"}}


def test_node_and_edge_identifiers_cannot_change_after_construction():
    node = Node("a")
    edge = Edge("a", "b")
    with pytest.raises(FrozenInstanceError):
        node.id = "changed"
    with pytest.raises(FrozenInstanceError):
        edge.source = "changed"
    with pytest.raises(FrozenInstanceError):
        edge.target = "changed"


def test_graph_methods_and_construction():
    node_a = Node("a")
    node_b = Node("b")
    edge = Edge("a", "b")

    graph = Graph([node_a, node_b], [edge])

    retrieved_node_a = graph.get_node("a")
    assert retrieved_node_a == node_a

    all_nodes = list(graph.get_nodes())
    assert all_nodes == [node_a, node_b]

    neighbor_ids = graph.get_neighbors(node_a.id)
    assert neighbor_ids == frozenset({node_b.id})




def test_directed_neighbors_include_isolated_nodes_and_keep_insertion_order():
    nodes = [Node("source"), Node("sink"), Node("isolated")]
    edge = Edge("source", "sink")
    graph = Graph(nodes, [edge])

    assert graph.get_neighbors("source") == frozenset({"sink"})
    assert graph.get_neighbors("sink") == frozenset()
    assert graph.get_neighbors("isolated") == frozenset()
    assert list(graph.nodes) == ["source", "sink", "isolated"]
    assert list(graph.get_nodes()) == nodes
    assert graph.get_node("source") is nodes[0]
    assert graph.edges == (edge,)


def test_empty_graph_cycles_and_self_loops_are_supported():
    empty = Graph()
    assert dict(empty.nodes) == {}
    assert empty.edges == ()
    assert list(empty.get_nodes()) == []

    graph = Graph([Node("a"), Node("b")], [Edge("a", "b"), Edge("b", "a"), Edge("a", "a")])
    assert graph.get_neighbors("a") == frozenset({"a", "b"})
    assert graph.get_neighbors("b") == frozenset({"a"})
    assert len(graph.edges) == 3


def test_matching_duplicates_are_deduplicated_and_original_objects_retained():
    node = Node("a", {"kind": "service"})
    edge = Edge("a", "b", {"metadata": {"protocol": "http"}})
    graph = Graph(
        (item for item in [node, Node("b"), Node("a", {"kind": "service"})]),
        (item for item in [edge, Edge("a", "b", {"metadata": {"protocol": "http"}})]),
    )

    assert list(graph.nodes) == ["a", "b"]
    assert graph.get_node("a") is node
    assert len(graph.edges) == 1
    assert graph.edges[0] is edge
    assert graph.get_neighbors("a") == frozenset({"b"})


def test_conflicting_duplicate_node_metadata_is_rejected():
    with pytest.raises(ValueError, match="Conflicting properties for node"):
        Graph([Node("a", {"kind": "service"}), Node("a", {"kind": "rds"})])


def test_conflicting_duplicate_edge_metadata_is_rejected():
    with pytest.raises(ValueError, match="Conflicting properties for edge"):
        Graph(
            [Node("a"), Node("b")],
            [Edge("a", "b", {"protocol": "sql"}), Edge("a", "b", {"protocol": "http"})],
        )


@pytest.mark.parametrize("first,second", [
    (True, 1),
    (False, 0),
    (True, 1.0),
    (False, 0.0),
    ([True], [1]),
    ({"nested": [{"enabled": False}]}, {"nested": [{"enabled": 0}]}),
])
@pytest.mark.parametrize("reverse", [False, True])
def test_duplicate_metadata_distinguishes_booleans_from_numbers(first, second, reverse):
    if reverse:
        first, second = second, first

    with pytest.raises(ValueError, match="Conflicting properties for node"):
        Graph([Node("a", {"value": first}), Node("a", {"value": second})])

    with pytest.raises(ValueError, match="Conflicting properties for edge"):
        Graph(
            [Node("a"), Node("b")],
            [Edge("a", "b", {"value": first}), Edge("a", "b", {"value": second})],
        )


@pytest.mark.parametrize("first,second", [
    (True, True),
    (False, False),
    (1, 1.0),
    (0, 0.0),
    (
        {"enabled": True, "nested": [None, {"weight": 1}]},
        {"nested": [None, {"weight": 1.0}], "enabled": True},
    ),
])
def test_equivalent_json_duplicates_still_keep_original_objects(first, second):
    node = Node("a", {"value": first})
    edge = Edge("a", "b", {"value": first})
    graph = Graph(
        [node, Node("b"), Node("a", {"value": second})],
        [edge, Edge("a", "b", {"value": second})],
    )

    assert list(graph.nodes) == ["a", "b"]
    assert graph.get_node("a") is node
    assert len(graph.edges) == 1
    assert graph.edges[0] is edge


@pytest.mark.parametrize("edge", [Edge("missing", "a"), Edge("a", "missing")])
def test_edges_cannot_reference_undeclared_nodes(edge):
    with pytest.raises(ValueError, match="undeclared node"):
        Graph([Node("a")], [edge])


def test_unknown_nodes_are_distinct_from_nodes_without_neighbors():
    graph = Graph([Node("isolated")])
    assert graph.get_neighbors("isolated") == frozenset()
    with pytest.raises(KeyError):
        graph.get_node("missing")
    with pytest.raises(KeyError):
        graph.get_neighbors("missing")


def test_topology_cannot_be_mutated_through_public_collections_or_input_lists():
    nodes = [Node("a"), Node("b")]
    edges = [Edge("a", "b")]
    graph = Graph(nodes, edges)
    nodes.clear()
    edges.clear()

    with pytest.raises(TypeError):
        graph.nodes["new"] = Node("new")
    neighbors = graph.get_neighbors("a")
    assert isinstance(neighbors, frozenset)
    assert neighbors | {"new"} == {"b", "new"}
    assert graph.get_neighbors("a") == {"b"}
    assert tuple(graph.nodes) == ("a", "b")
    assert graph.edges == (Edge("a", "b"),)


def test_subgraph_keeps_only_requested_edges_and_preserves_original_metadata():
    nodes = [Node("a", {"custom": [1, None]}), Node("b"), Node("c")]
    edges = [Edge("a", "b", {"metadata": {"protocol": "http"}}), Edge("b", "c"), Edge("a", "c")]
    graph = Graph(nodes, edges)

    subgraph = graph.create_subgraph(
        (node_id for node_id in ["c", "b", "a", "a"]),
        [Edge("b", "c"), Edge("a", "b", {"untrusted": "replacement"}), Edge("a", "b")],
    )

    assert list(subgraph.nodes) == ["a", "b", "c"]
    assert subgraph.edges == (edges[0], edges[1])
    assert subgraph.get_neighbors("a") == {"b"}  # Do not include the original a -> c edge.
    assert subgraph.get_node("a") is nodes[0]
    assert subgraph.edges[0] is edges[0]
    assert subgraph.edges[0].properties == {"metadata": {"protocol": "http"}}
    assert graph.edges == tuple(edges)
    assert graph.get_neighbors("a") == {"b", "c"}


def test_empty_and_isolated_subgraphs_do_not_change_original_or_previous_results():
    graph = Graph([Node("a"), Node("b")], [Edge("a", "b")])
    isolated = graph.create_subgraph({"a", "b"}, [])
    empty = graph.create_subgraph([], [])
    single = graph.create_subgraph({"b"}, [])

    assert list(isolated.nodes) == ["a", "b"]
    assert isolated.edges == ()
    assert isolated.get_neighbors("a") == frozenset()
    assert dict(empty.nodes) == {}
    assert empty.edges == ()
    assert list(single.nodes) == ["b"]
    assert single.edges == ()
    assert graph.get_neighbors("a") == {"b"}


def test_subgraph_rejects_unknown_nodes_unknown_edges_and_excluded_endpoints():
    graph = Graph([Node("a"), Node("b")], [Edge("a", "b")])
    with pytest.raises(KeyError, match="Unknown node IDs"):
        graph.create_subgraph({"missing"}, [])
    with pytest.raises(ValueError, match="not in the graph"):
        graph.create_subgraph({"a", "b"}, [Edge("b", "a")])
    with pytest.raises(ValueError, match="both endpoints"):
        graph.create_subgraph({"a"}, [Edge("a", "b")])
