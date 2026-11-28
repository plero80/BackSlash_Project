from copy import deepcopy

import pytest

from backslash_backend.domain import Filter, FilterType, Node


@pytest.mark.parametrize(
    "node_filter,matching,nonmatching",
    [
        (
            Filter(FilterType.START, lambda node: node.properties.get("publicExposed") is True),
            Node("public", {"publicExposed": True}),
            Node("private", {"publicExposed": False}),
        ),
        (
            Filter(FilterType.SINK, lambda node: node.properties.get("kind") in ("rds", "sql")),
            Node("database", {"kind": "rds"}),
            Node("queue", {"kind": "sqs"}),
        ),
        (
            Filter(
                FilterType.CONTAINS,
                lambda node: isinstance(node.properties.get("vulnerabilities"), list)
                and bool(node.properties["vulnerabilities"]),
            ),
            Node("vulnerable", {"vulnerabilities": [{"severity": "high"}]}),
            Node("safe", {"vulnerabilities": []}),
        ),
    ],
)
def test_filter_evaluates_each_node_including_missing_properties(node_filter, matching, nonmatching):
    before = deepcopy(matching.properties)
    assert node_filter.matches(matching) is True
    assert node_filter.matches(nonmatching) is False
    assert node_filter.matches(Node("placeholder")) is False
    assert node_filter.matches(matching) is True
    assert matching.properties == before


def test_custom_predicate_receives_original_node_and_can_inspect_dynamic_properties():
    node = Node("service", {"metadata": {"team": "payments"}})
    received = []

    def belongs_to_payments(candidate: Node) -> bool:
        received.append(candidate)
        return candidate.properties.get("metadata", {}).get("team") == "payments"

    node_filter = Filter(FilterType.CONTAINS, belongs_to_payments)
    assert node_filter.matches(node) is True
    assert len(received) == 1
    assert received[0] is node
    assert node_filter.matches(Node("other", {"metadata": {"team": "orders"}})) is False


def test_predicate_errors_are_not_converted_to_nonmatches():
    error = ValueError("Invalid predicate configuration")

    def broken_predicate(node: Node) -> bool:
        raise error

    node_filter = Filter(FilterType.START, broken_predicate)
    with pytest.raises(ValueError) as caught:
        node_filter.matches(Node("a"))
    assert caught.value is error
