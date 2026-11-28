from copy import deepcopy

import pytest

from backslash_backend.api.filter_mapping import to_domain_filter
from backslash_backend.api.schemas import FilterRequest
from backslash_backend.domain import FilterType, Node


@pytest.mark.parametrize("category", ["start", "sink", "contains"])
def test_mapping_preserves_category_and_matches_dynamic_properties(category):
    request = FilterRequest(type=category, field="custom-field", value="selected")
    node_filter = to_domain_filter(request)

    assert node_filter.type == FilterType(category)
    assert node_filter.matches(Node("a", {"custom-field": "selected"})) is True
    assert node_filter.matches(Node("b", {"custom-field": "other"})) is False
    assert node_filter.matches(Node("placeholder")) is False


@pytest.mark.parametrize("actual,expected,matches", [
    (None, None, True),
    (True, True, True),
    (False, False, True),
    (1, True, False),
    (True, 1, False),
    (0, False, False),
    (False, 0, False),
    (1, 1.0, True),
    ("1", 1, False),
    ([], [], True),
    ([1, 2], [2, 1], False),
    ({"nested": [True, None]}, {"nested": [True, None]}, True),
    ({"nested": [1, None]}, {"nested": [True, None]}, False),
])
def test_eq_and_in_compare_json_values_without_boolean_number_coercion(actual, expected, matches):
    node = Node("a", {"custom": actual})
    for operator, value in [("eq", expected), ("in", [expected])]:
        node_filter = to_domain_filter(FilterRequest(
            type="contains", field="custom", operator=operator, value=value,
        ))
        assert node_filter.matches(node) is matches


@pytest.mark.parametrize("operator,value", [("eq", None), ("in", [None])])
def test_missing_properties_do_not_match_explicit_null(operator, value):
    node_filter = to_domain_filter(FilterRequest(
        type="sink", field="optional", operator=operator, value=value,
    ))

    assert node_filter.matches(Node("missing")) is False
    assert node_filter.matches(Node("present", {"optional": None})) is True


def test_in_matches_any_list_entry_and_empty_list_matches_nothing():
    request = FilterRequest(type="sink", field="kind", operator="in", value=["rds", "sql", "sqs"])
    node_filter = to_domain_filter(request)
    for kind in ["rds", "sql", "sqs"]:
        assert node_filter.matches(Node(kind, {"kind": kind})) is True
    assert node_filter.matches(Node("service", {"kind": "service"})) is False
    assert to_domain_filter(FilterRequest(
        type="sink", field="kind", operator="in", value=[],
    )).matches(Node("db", {"kind": "rds"})) is False


@pytest.mark.parametrize("value,matches", [
    ([{"severity": "high"}], True),
    ([None], True),
    ([], False),
    (None, False),
    (True, False),
    (1, False),
    ("CVE-example", False),
    ({"severity": "high"}, False),
])
def test_non_empty_requires_a_nonempty_array(value, matches):
    node_filter = to_domain_filter(FilterRequest(
        type="contains", field="vulnerabilities", operator="non_empty",
    ))

    assert node_filter.matches(Node("a", {"vulnerabilities": value})) is matches
    assert node_filter.matches(Node("missing")) is False


def test_predicate_snapshots_request_and_does_not_mutate_node():
    request = FilterRequest(type="contains", field="metadata", value={"tags": ["original"]})
    node = Node("a", {"metadata": {"tags": ["original"]}})
    original = deepcopy(node.properties)
    node_filter = to_domain_filter(request)

    request.value["tags"].append("changed")
    request.field = "other"
    assert node_filter.matches(node) is True
    assert node.properties == original
