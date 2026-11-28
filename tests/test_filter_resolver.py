from copy import deepcopy

import pytest

from backslash_backend.domain import Edge, Filter, FilterType, Graph, Node, QueryPlan
from backslash_backend.services.filter_resolver import FilterResolver


def endpoint_predicate(node: Node) -> bool:
    raise AssertionError("START and SINK predicates must not be evaluated for CONTAINS masks")


def test_masks_combine_matches_and_number_only_contains_filters():
    graph = Graph([
        Node("a", {"alpha": True, "gamma": True}),
        Node("b", {"beta": True}),
        Node("c", {"alpha": True, "beta": True, "gamma": True}),
        Node("isolated"),
    ])
    filters = [
        Filter(FilterType.START, endpoint_predicate),
        Filter(FilterType.CONTAINS, lambda node: node.properties.get("alpha") is True),
        Filter(FilterType.SINK, endpoint_predicate),
        Filter(FilterType.CONTAINS, lambda node: node.properties.get("beta") is True),
        Filter(FilterType.CONTAINS, lambda node: node.properties.get("gamma") is True),
    ]

    node_masks, full_mask = FilterResolver(filters, graph).build_contains_masks()

    assert node_masks == {"a": 0b101, "b": 0b010, "c": 0b111, "isolated": 0b000}
    assert full_mask == 0b111


@pytest.mark.parametrize("filters", [
    [],
    [Filter(FilterType.START, endpoint_predicate), Filter(FilterType.SINK, endpoint_predicate)],
])
def test_no_contains_filters_produce_zero_masks(filters):
    graph = Graph([Node("a"), Node("b")])
    assert FilterResolver(filters, graph).build_contains_masks() == ({"a": 0, "b": 0}, 0)


def test_empty_graph_still_requires_every_contains_filter():
    filters = [
        Filter(FilterType.CONTAINS, lambda node: True),
        Filter(FilterType.CONTAINS, lambda node: False),
    ]
    assert FilterResolver(filters, Graph()).build_contains_masks() == ({}, 0b11)


def test_filter_matching_no_nodes_keeps_its_required_bit_in_full_mask():
    filters = [
        Filter(FilterType.CONTAINS, lambda node: node.id == "a"),
        Filter(FilterType.CONTAINS, lambda node: node.id == "missing"),
    ]
    node_masks, full_mask = FilterResolver(filters, Graph([Node("a")])).build_contains_masks()
    assert node_masks == {"a": 0b01}
    assert full_mask == 0b11


def test_repeated_filter_entries_receive_separate_bits():
    condition = Filter(FilterType.CONTAINS, lambda node: True)
    resolver = FilterResolver([condition, condition], Graph([Node("a")]))
    assert resolver.build_contains_masks() == ({"a": 0b11}, 0b11)


def test_results_are_independent_across_calls_and_queries_without_mutating_nodes():
    node = Node("a", {"custom": {"tags": ["original"]}, "mask": "original metadata"})
    graph = Graph([node])
    before = deepcopy(node.properties)
    matching = FilterResolver([Filter(FilterType.CONTAINS, lambda node: True)], graph)

    first_masks, _ = matching.build_contains_masks()
    first_masks["a"] = 999
    second_masks, _ = matching.build_contains_masks()
    nonmatching = FilterResolver([Filter(FilterType.CONTAINS, lambda node: False)], graph)

    assert second_masks == {"a": 1}
    assert second_masks is not first_masks
    assert nonmatching.build_contains_masks() == ({"a": 0}, 1)
    assert node.properties == before
    assert graph.get_node("a") is node


def test_masks_support_more_than_64_contains_filters():
    filters = [Filter(FilterType.CONTAINS, lambda node: True) for _ in range(70)]
    node_masks, full_mask = FilterResolver(filters, Graph([Node("a")])).build_contains_masks()
    assert full_mask == (1 << 70) - 1
    assert node_masks == {"a": full_mask}


def unrelated_predicate(node: Node) -> bool:
    raise AssertionError("A predicate from another filter category was evaluated")


def test_start_set_intersects_all_start_filters_and_ignores_other_categories():
    graph = Graph([
        Node("public-java", {"publicExposed": True, "language": "java"}),
        Node("public-python", {"publicExposed": True, "language": "python"}),
        Node("private-java", {"publicExposed": False, "language": "java"}),
        Node("placeholder"),
    ])
    filters = [
        Filter(FilterType.START, lambda node: node.properties.get("publicExposed") is True),
        Filter(FilterType.CONTAINS, unrelated_predicate),
        Filter(FilterType.START, lambda node: node.properties.get("language") == "java"),
        Filter(FilterType.SINK, unrelated_predicate),
    ]

    assert FilterResolver(filters, graph).build_start_set() == {"public-java"}


@pytest.mark.parametrize("allowed_kinds,expected", [
    (("rds", "sql"), {"prod-rds", "prod-sql"}),
    (("rds", "sql", "sqs"), {"prod-rds", "prod-sql", "prod-queue"}),
    (("custom-store",), {"prod-custom"}),
])
def test_sink_set_uses_requested_kinds_and_intersects_predicates(allowed_kinds, expected):
    graph = Graph(
        nodes=[
            Node("prod-rds", {"kind": "rds", "environment": "prod", "cloud": "aws"}),
            Node("prod-sql", {"kind": "sql", "environment": "prod", "cloud": "aws"}),
            Node("prod-queue", {"kind": "sqs", "environment": "prod", "cloud": "aws"}),
            Node("prod-custom", {"kind": "custom-store", "environment": "prod", "cloud": "aws"}),
            Node("dev-rds", {"kind": "rds", "environment": "dev", "cloud": "aws"}),
            Node("other-cloud", {"kind": "sql", "environment": "prod", "cloud": "gcp"}),
            Node("leaf-service", {"kind": "service", "environment": "prod", "cloud": "aws"}),
            Node("missing-kind", {"environment": "prod", "cloud": "aws"}),
            Node("invalid-kind", {"kind": ["rds"], "environment": "prod", "cloud": "aws"}),
        ],
        edges=[Edge("prod-rds", "leaf-service"), Edge("prod-queue", "leaf-service")],
    )
    filters = [
        Filter(FilterType.SINK, lambda node: node.properties.get("kind") in allowed_kinds),
        Filter(FilterType.SINK, lambda node: node.properties.get("environment") == "prod"),
        Filter(FilterType.START, unrelated_predicate),
        Filter(FilterType.SINK, lambda node: node.properties.get("cloud") == "aws"),
        Filter(FilterType.CONTAINS, unrelated_predicate),
    ]

    assert FilterResolver(filters, graph).build_sink_set() == expected
    assert graph.get_neighbors("prod-rds") == {"leaf-service"}
    assert graph.get_neighbors("prod-queue") == {"leaf-service"}


def test_sink_predicates_can_use_other_fields_without_requiring_kind():
    graph = Graph([
        Node("selected", {"finish": True}),
        Node("also-selected", {"kind": "service", "finish": True}),
        Node("other", {"kind": "rds", "finish": False}),
    ])
    filters = [Filter(FilterType.SINK, lambda node: node.properties.get("finish") is True)]
    assert FilterResolver(filters, graph).resolve().end_nodes == {"selected", "also-selected"}


def test_unrestricted_sink_predicate_allows_every_node():
    graph = Graph([Node("service", {"kind": "service"}), Node("db", {"kind": "rds"}), Node("placeholder")])
    filters = [Filter(FilterType.SINK, lambda node: True)]
    assert FilterResolver(filters, graph).resolve().end_nodes == {"service", "db", "placeholder"}


@pytest.mark.parametrize("method", ["build_start_set", "build_sink_set"])
@pytest.mark.parametrize("filters", [[], [Filter(FilterType.CONTAINS, unrelated_predicate)]])
def test_absent_endpoint_category_allows_every_node_including_isolated_nodes(method, filters):
    graph = Graph([Node("service", {"kind": "service"}), Node("database", {"kind": "rds"}), Node("isolated")])
    resolver = FilterResolver(filters, graph)
    assert getattr(resolver, method)() == {"service", "database", "isolated"}


@pytest.mark.parametrize("category,method", [
    (FilterType.START, "build_start_set"),
    (FilterType.SINK, "build_sink_set"),
])
def test_contradictory_endpoint_filters_return_empty_set_without_default_fallback(category, method):
    graph = Graph([Node("a", {"kind": "rds"}), Node("b", {"kind": "sql"})])
    filters = [
        Filter(category, lambda node: node.id == "a"),
        Filter(category, lambda node: node.id == "b"),
    ]
    assert getattr(FilterResolver(filters, graph), method)() == set()


@pytest.mark.parametrize("category,method", [
    (FilterType.START, "build_start_set"),
    (FilterType.SINK, "build_sink_set"),
])
def test_endpoint_filter_without_any_matches_returns_empty_set(category, method):
    graph = Graph([Node("db", {"kind": "rds"})])
    resolver = FilterResolver([Filter(category, lambda node: node.id == "missing")], graph)
    assert getattr(resolver, method)() == set()


def test_resolve_combines_endpoint_sets_and_contains_masks_into_query_plan():
    graph = Graph(
        nodes=[
            Node("public", {"publicExposed": True, "vulnerabilities": [{"severity": "high"}]}),
            Node("db", {"kind": "rds"}),
            Node("isolated"),
        ],
        edges=[Edge("public", "db")],
    )
    filters = [
        Filter(FilterType.START, lambda node: node.properties.get("publicExposed") is True),
        Filter(FilterType.CONTAINS, lambda node: bool(node.properties.get("vulnerabilities"))),
        Filter(FilterType.SINK, lambda node: node.properties.get("kind") in ("rds", "sql")),
        Filter(FilterType.CONTAINS, lambda node: node.properties.get("kind") == "rds"),
    ]

    plan = FilterResolver(filters, graph).resolve()

    assert plan == QueryPlan(
        start_nodes={"public"},
        end_nodes={"db"},
        node_masks={"public": 0b01, "db": 0b10, "isolated": 0b00},
        full_mask=0b11,
    )


@pytest.mark.parametrize("filters,expected_full_mask", [
    ([], 0),
    ([Filter(FilterType.CONTAINS, lambda node: True)], 1),
])
def test_resolve_handles_empty_graph(filters, expected_full_mask):
    assert FilterResolver(filters, Graph()).resolve() == QueryPlan(
        start_nodes=set(), end_nodes=set(), node_masks={}, full_mask=expected_full_mask
    )


def test_resolve_keeps_plan_collections_independent_across_calls_and_queries():
    node = Node("a", {"metadata": {"tags": ["original"]}})
    graph = Graph([node, Node("db", {"kind": "rds"})], [Edge("a", "db")])
    before = {item.id: deepcopy(item.properties) for item in graph.get_nodes()}
    resolver = FilterResolver([], graph)
    first = resolver.resolve()

    first.start_nodes.clear()
    assert first.end_nodes == {"a", "db"}
    first.end_nodes.add("external")
    first.node_masks["a"] = 999

    second = resolver.resolve()
    assert second == QueryPlan({"a", "db"}, {"a", "db"}, {"a": 0, "db": 0}, 0)
    assert second is not first
    restricted = FilterResolver([Filter(FilterType.SINK, lambda node: node.id == "db")], graph).resolve()
    assert restricted.end_nodes == {"db"}
    assert second.end_nodes == {"a", "db"}
    assert {item.id: item.properties for item in graph.get_nodes()} == before
    assert graph.get_neighbors("a") == {"db"}
