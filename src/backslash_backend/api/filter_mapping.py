"""Translate validated HTTP filter descriptions into safe node predicates."""

from collections.abc import Callable
from copy import deepcopy

from pydantic import JsonValue

from backslash_backend.api.schemas import FilterRequest
from backslash_backend.domain import Filter, FilterType, Node


def _json_equal(actual: object, expected: JsonValue) -> bool:
    """Compare JSON values without treating booleans as the numbers 0 and 1."""
    if isinstance(actual, bool) or isinstance(expected, bool):
        return type(actual) is type(expected) and actual == expected
    if isinstance(actual, list) and isinstance(expected, list):
        return len(actual) == len(expected) and all(
            _json_equal(item, value) for item, value in zip(actual, expected)
        )
    if isinstance(actual, dict) and isinstance(expected, dict):
        return actual.keys() == expected.keys() and all(
            _json_equal(actual[key], value) for key, value in expected.items()
        )
    return actual == expected


_OPERATORS: dict[str, Callable[[object, JsonValue], bool]] = {
    "eq": _json_equal,
    "in": lambda actual, expected: isinstance(expected, list)
    and any(_json_equal(actual, item) for item in expected),
    "non_empty": lambda actual, _: isinstance(actual, list) and bool(actual),
}


def to_domain_filter(request: FilterRequest) -> Filter:
    """Snapshot a validated request; missing properties never match."""
    field = request.field
    compare = _OPERATORS[request.operator]
    value = deepcopy(request.value)

    def matches(node: Node) -> bool:
        return field in node.properties and compare(node.properties[field], value)

    return Filter(type=FilterType(request.type), predicate=matches)
