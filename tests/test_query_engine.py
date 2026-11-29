from copy import deepcopy
from pathlib import Path

import pytest

from backslash_backend.domain import Edge, Filter, FilterType, Graph, Node
from backslash_backend.infrastructure import GraphLoader
from backslash_backend.services import FilterResolver, QueryEngine


def make_graph(node_ids, edge_pairs):
    return Graph(
        [Node(node_id) for node_id in node_ids],
        [Edge(source, target) for source, target in edge_pairs],
    )


def resolve(graph, *, starts=None, ends=None, contains=()):
    filters = []
    if starts is not None:
        filters.append(Filter(FilterType.START, lambda node: node.id in starts))
    if ends is not None:
        filters.append(Filter(FilterType.SINK, lambda node: node.id in ends))
    filters.extend(
        Filter(FilterType.CONTAINS, lambda node, matches=matches: node.id in matches)
        for matches in contains
    )
    return FilterResolver(filters, graph).resolve()


def assert_result(result, node_ids, edge_pairs):
    assert set(result.nodes) == set(node_ids)
    assert {(edge.source, edge.target) for edge in result.edges} == set(edge_pairs)


def test_converging_branches_keep_different_masks_and_exclude_invalid_branch():
    graph = make_graph(
        ["s", "a", "b", "x", "t"],
        [("s", "a"), ("s", "b"), ("a", "x"), ("b", "x"), ("x", "t")],
    )
    plan = resolve(graph, starts={"s"}, ends={"t"}, contains=[{"a"}])
    engine = QueryEngine()

    states = engine.forward_dfs(graph, plan)

    assert {("x", 0), ("x", 1)} <= states.visited
    assert states.accepting == {("t", 1)}
    assert_result(
        engine.execute(graph, plan),
        {"s", "a", "x", "t"},
        {("s", "a"), ("a", "x"), ("x", "t")},
    )


@pytest.mark.parametrize("contains", [
    [{"a"}, {"b"}],
    [{"b"}, {"a"}],
    [{"a"}, {"a"}],
])
def test_contains_filters_can_match_different_vertices_or_the_same_vertex(contains):
    pairs = [("s", "a"), ("a", "b"), ("b", "t")]
    graph = make_graph(["s", "a", "b", "t"], pairs)
    plan = resolve(graph, starts={"s"}, ends={"t"}, contains=contains)

    assert_result(QueryEngine().execute(graph, plan), graph.nodes, pairs)


def test_separate_branches_cannot_combine_their_contains_matches():
    graph = make_graph(
        ["s", "a", "b", "x", "t"],
        [("s", "a"), ("s", "b"), ("a", "x"), ("b", "x"), ("x", "t")],
    )
    plan = resolve(graph, starts={"s"}, ends={"t"}, contains=[{"a"}, {"b"}])

    assert_result(QueryEngine().execute(graph, plan), set(), set())


def test_multiple_starts_and_ends_include_their_own_contains_masks():
    pairs = [("s1", "x"), ("s2", "x"), ("x", "t1"), ("x", "t2")]
    graph = make_graph(["s1", "s2", "x", "t1", "t2", "isolated"], pairs)
    plan = resolve(
        graph,
        starts={"s1", "s2"},
        ends={"t1", "t2"},
        contains=[{"s1", "s2"}, {"t1", "t2"}],
    )
    engine = QueryEngine()

    states = engine.forward_dfs(graph, plan)

    assert {("s1", 1), ("s2", 1)} <= states.visited
    assert states.accepting == {("t1", 3), ("t2", 3)}
    assert states.reverse_adj[("x", 1)] == {("s1", 1), ("s2", 1)}
    assert_result(engine.execute(graph, plan), {"s1", "s2", "x", "t1", "t2"}, pairs)


def test_cycle_can_require_revisiting_a_node_with_a_new_mask():
    pairs = [("s", "x"), ("x", "a"), ("a", "x"), ("x", "t")]
    graph = make_graph(["s", "x", "a", "t"], pairs)
    plan = resolve(graph, starts={"s"}, ends={"t"}, contains=[{"a"}])
    engine = QueryEngine()

    states = engine.forward_dfs(graph, plan)

    assert {("x", 0), ("x", 1)} <= states.visited
    assert states.accepting == {("t", 1)}
    assert_result(engine.execute(graph, plan), graph.nodes, pairs)


def test_unchanged_mask_cycle_and_self_loop_terminate_and_preserve_all_edges():
    pairs = [("s", "a"), ("a", "b"), ("b", "a"), ("a", "a"), ("b", "t")]
    graph = make_graph(["s", "a", "b", "t"], pairs)
    plan = resolve(graph, starts={"s"}, ends={"t"})
    engine = QueryEngine()

    states = engine.forward_dfs(graph, plan)

    assert len(states.visited) == 4
    assert states.reverse_adj[("a", 0)] == {("s", 0), ("b", 0), ("a", 0)}
    assert_result(engine.execute(graph, plan), graph.nodes, pairs)


def test_converging_valid_branches_preserve_every_predecessor():
    pairs = [("s", "left"), ("s", "right"), ("left", "x"), ("right", "x"), ("x", "t")]
    graph = make_graph(["s", "left", "right", "x", "t"], pairs)
    plan = resolve(graph, starts={"s"}, ends={"t"})
    engine = QueryEngine()

    states = engine.forward_dfs(graph, plan)

    assert states.reverse_adj[("x", 0)] == {("left", 0), ("right", 0)}
    before = deepcopy(states)
    node_ids, edges = engine.reverse_dfs(states)
    assert node_ids == set(graph.nodes)
    assert edges == set(graph.edges)
    assert states == before


def test_full_mask_at_an_invalid_dead_end_is_not_accepted():
    graph = make_graph(["s", "dead", "t"], [("s", "dead"), ("s", "t")])
    plan = resolve(graph, starts={"s"}, ends={"t"}, contains=[{"dead"}])

    assert_result(QueryEngine().execute(graph, plan), set(), set())


def test_visiting_a_sink_before_a_contains_match_does_not_satisfy_endpoint_condition():
    graph = make_graph(["s", "t", "a"], [("s", "t"), ("t", "a")])
    plan = resolve(graph, starts={"s"}, ends={"t"}, contains=[{"a"}])

    assert_result(QueryEngine().execute(graph, plan), set(), set())


def test_accepting_nonterminal_endpoint_still_explores_continuations_and_cycles():
    pairs = [("s", "t1"), ("t1", "x"), ("x", "t1"), ("x", "t2")]
    graph = make_graph(["s", "t1", "x", "t2"], pairs)
    plan = resolve(graph, starts={"s"}, ends={"t1", "t2"}, contains=[{"t1"}])

    assert_result(QueryEngine().execute(graph, plan), graph.nodes, pairs)


def test_invalid_shortcut_between_valid_nodes_is_excluded():
    valid_pairs = [("s", "u"), ("u", "match"), ("match", "v"), ("v", "t")]
    graph = make_graph(["s", "u", "match", "v", "t"], [*valid_pairs, ("u", "v")])
    plan = resolve(graph, starts={"s"}, ends={"t"}, contains=[{"match"}])

    assert_result(QueryEngine().execute(graph, plan), graph.nodes, valid_pairs)


def test_zero_edge_walk_accepts_an_isolated_node_matching_every_constraint():
    graph = make_graph(["single", "other"], [])
    plan = resolve(graph, starts={"single"}, ends={"single"}, contains=[{"single"}, {"single"}])

    assert_result(QueryEngine().execute(graph, plan), {"single"}, set())


def test_no_filters_return_entire_graph_including_isolated_nodes():
    pairs = [("a", "b"), ("b", "a"), ("b", "b")]
    graph = make_graph(["a", "b", "isolated"], pairs)

    assert_result(QueryEngine().execute(graph, resolve(graph)), graph.nodes, pairs)


@pytest.mark.parametrize("constraints", [
    {"starts": set()},
    {"ends": set()},
    {"contains": [{"missing"}]},
    {"starts": {"t"}, "ends": {"s"}},
])
def test_impossible_queries_return_empty_graph_without_falling_back_to_defaults(constraints):
    graph = make_graph(["s", "t"], [("s", "t")])

    assert_result(QueryEngine().execute(graph, resolve(graph, **constraints)), set(), set())


@pytest.mark.parametrize("constraints", [
    {"starts": set()},
    {"ends": set()},
    {"contains": [{"missing"}]},
    {"contains": [{"s"}, {"missing"}]},
    {"contains": [{"s"}] * 69 + [{"missing"}]},
], ids=["no-start", "no-end", "no-contains-match", "partial-mask", "missing-high-bit"])
def test_known_empty_queries_skip_forward_traversal(monkeypatch, constraints):
    graph = make_graph(["s", "t"], [("s", "t"), ("t", "s")])
    plan = resolve(graph, **constraints)
    engine = QueryEngine()

    def unexpected_traversal(*args):
        pytest.fail("A query known to be empty must not build the state graph")

    monkeypatch.setattr(engine, "forward_dfs", unexpected_traversal)

    assert_result(engine.execute(graph, plan), set(), set())


def test_empty_graph_returns_empty_result():
    graph = Graph()

    assert_result(QueryEngine().execute(graph, resolve(graph)), set(), set())


def test_start_and_sink_predicates_are_intersected_before_execution():
    graph = Graph(
        [
            Node("s", {"public": True, "region": "eu"}),
            Node("other-start", {"public": True, "region": "us"}),
            Node("t", {"kind": "sqs", "region": "eu"}),
            Node("other-end", {"kind": "sqs", "region": "us"}),
        ],
        [Edge("s", "t"), Edge("other-start", "t"), Edge("s", "other-end")],
    )
    filters = [
        Filter(FilterType.START, lambda node: node.properties.get("public") is True),
        Filter(FilterType.START, lambda node: node.properties.get("region") == "eu"),
        Filter(FilterType.SINK, lambda node: node.properties.get("kind") == "sqs"),
        Filter(FilterType.SINK, lambda node: node.properties.get("region") == "eu"),
    ]

    result = QueryEngine().execute(graph, FilterResolver(filters, graph).resolve())

    assert_result(result, {"s", "t"}, {("s", "t")})


@pytest.mark.parametrize("category", [FilterType.START, FilterType.SINK])
def test_contradictory_endpoint_predicates_return_empty_graph(category):
    graph = make_graph(["s", "t"], [("s", "t")])
    filters = [
        Filter(category, lambda node: node.id == "s"),
        Filter(category, lambda node: node.id == "t"),
    ]

    assert_result(QueryEngine().execute(graph, FilterResolver(filters, graph).resolve()), set(), set())


def test_execution_reuses_original_objects_and_preserves_metadata_and_order():
    nodes = [Node("s", {"metadata": {"tags": ["public"]}}), Node("t", {"kind": "sql"})]
    edge = Edge("s", "t", {"metadata": {"protocol": "tcp", "ports": [5432]}})
    graph = Graph(nodes, [edge])

    result = QueryEngine().execute(graph, resolve(graph, starts={"s"}, ends={"t"}))

    assert list(result.nodes) == ["s", "t"]
    assert all(result.get_node(node.id) is node for node in nodes)
    assert result.edges == (edge,)
    assert result.edges[0] is edge
    assert result.get_node("s").properties["metadata"] == {"tags": ["public"]}
    assert result.edges[0].properties == {"metadata": {"protocol": "tcp", "ports": [5432]}}


def test_repeated_queries_do_not_mutate_graph_plan_or_share_traversal_state():
    graph = Graph(
        [Node("s", {"metadata": {"tags": ["original"]}}), Node("t")],
        [Edge("s", "t", {"weight": 2})],
    )
    before_nodes = deepcopy(dict(graph.nodes))
    before_edges = deepcopy([edge.properties for edge in graph.edges])
    plan = resolve(graph, starts={"s"}, ends={"t"}, contains=[{"s"}])
    before_plan = deepcopy(plan)
    impossible = resolve(graph, starts={"t"}, ends={"s"})
    engine = QueryEngine()

    first = engine.forward_dfs(graph, plan)
    second = engine.forward_dfs(graph, impossible)
    assert first.accepting == {("t", 1)}
    assert second.accepting == set()
    assert first.visited is not second.visited
    assert first.reverse_adj is not second.reverse_adj
    assert first.accepting is not second.accepting
    assert_result(engine.execute(graph, impossible), set(), set())
    assert_result(engine.execute(graph, plan), graph.nodes, {("s", "t")})
    assert_result(engine.execute(graph, resolve(graph)), graph.nodes, {("s", "t")})
    assert dict(graph.nodes) == before_nodes
    assert [edge.properties for edge in graph.edges] == before_edges
    assert graph.get_neighbors("s") == {"t"}
    assert graph.get_neighbors("t") == set()
    assert plan == before_plan


def test_long_chain_uses_iterative_traversal():
    node_ids = [str(index) for index in range(2000)]
    pairs = list(zip(node_ids, node_ids[1:]))
    graph = make_graph(node_ids, pairs)
    plan = resolve(graph, starts={node_ids[0]}, ends={node_ids[-1]})

    assert_result(QueryEngine().execute(graph, plan), graph.nodes, pairs)


def test_traversal_supports_masks_larger_than_64_bits():
    graph = make_graph(["s", "t"], [("s", "t")])
    plan = resolve(graph, starts={"s"}, ends={"t"}, contains=[{"s"}] * 35 + [{"t"}] * 35)

    assert_result(QueryEngine().execute(graph, plan), graph.nodes, {("s", "t")})


def test_supplied_dataset_combined_assignment_filters_return_empty_graph():
    path = Path(__file__).resolve().parents[1] / "data" / "train-ticket-be.json"
    graph = GraphLoader().create(path)
    filters = [
        Filter(FilterType.START, lambda node: node.properties.get("publicExposed") is True),
        Filter(FilterType.SINK, lambda node: node.properties.get("kind") in ("rds", "sql")),
        Filter(
            FilterType.CONTAINS,
            lambda node: isinstance(node.properties.get("vulnerabilities"), list)
            and bool(node.properties["vulnerabilities"]),
        ),
    ]
    plan = FilterResolver(filters, graph).resolve()

    assert plan.start_nodes == {"frontend", "gateway-service"}
    assert plan.end_nodes == {"prod-postgresdb"}
    assert {node_id for node_id, mask in plan.node_masks.items() if mask} == {
        "auth-service", "order-service",
    }
    assert_result(QueryEngine().execute(graph, plan), set(), set())
