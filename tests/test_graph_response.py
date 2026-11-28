from backslash_backend.api.schemas import GraphResponse
from backslash_backend.domain import Edge, Graph, Node


def test_from_graph_preserves_node_and_edge_metadata_and_direction():
    graph = Graph(
        [Node("a", {"metadata": {"tags": ["custom"]}}), Node("b"), Node("isolated")],
        [Edge("b", "a", {"metadata": {"ports": [443]}, "source": "original-metadata"})],
    )

    response = GraphResponse.from_graph(graph)

    assert response.model_dump(by_alias=True) == {
        "nodes": [
            {"name": "a", "metadata": {"tags": ["custom"]}},
            {"name": "b"},
            {"name": "isolated"},
        ],
        "edges": [{
            "from": "b", "to": ["a"], "metadata": {"ports": [443]}, "source": "original-metadata",
        }],
    }


def test_edges_with_different_metadata_remain_separate_records():
    graph = Graph(
        [Node("a"), Node("b"), Node("c")],
        [Edge("a", "b", {"port": 80}), Edge("a", "c", {"port": 443})],
    )

    assert GraphResponse.from_graph(graph).model_dump(by_alias=True)["edges"] == [
        {"from": "a", "to": ["b"], "port": 80},
        {"from": "a", "to": ["c"], "port": 443},
    ]


def test_response_mutation_does_not_change_cached_graph_metadata():
    graph = Graph(
        [Node("a", {"metadata": {"tags": ["original"]}})],
        [Edge("a", "a", {"metadata": {"ports": [80]}})],
    )
    response = GraphResponse.from_graph(graph)

    response.nodes[0].model_extra["metadata"]["tags"].append("response-only")
    response.edges[0].model_extra["metadata"]["ports"].append(443)
    response.edges[0].to.append("response-only")

    assert graph.get_node("a").properties["metadata"] == {"tags": ["original"]}
    assert graph.edges[0].properties == {"metadata": {"ports": [80]}}
    assert graph.get_neighbors("a") == {"a"}


def test_empty_graph_becomes_empty_response_lists():
    assert GraphResponse.from_graph(Graph()).model_dump(by_alias=True) == {"nodes": [], "edges": []}
