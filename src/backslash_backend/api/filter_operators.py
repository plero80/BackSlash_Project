"""Shared comparison functions, value rules, and metadata for filter operators."""

from collections.abc import Callable
from typing import TypedDict

from pydantic import JsonValue

from backslash_backend.domain.json_values import json_equal


class OperatorDefinition(TypedDict):
    """Type hints for an ordinary dictionary describing one operator."""

    compare: Callable[[object, JsonValue], bool]
    validate_value: Callable[[JsonValue, bool], None]
    description: str


def _is_in(actual: object, expected: JsonValue) -> bool:
    return isinstance(expected, list) and any(json_equal(actual, item) for item in expected)


def _non_empty(actual: object, expected: JsonValue) -> bool:
    return isinstance(actual, list) and bool(actual)


def _require_value(value: JsonValue, supplied: bool) -> None:
    if not supplied:
        raise ValueError("requires a value")


def _require_array(value: JsonValue, supplied: bool) -> None:
    _require_value(value, supplied)
    if not isinstance(value, list):
        raise ValueError("requires an array value")


def _forbid_value(value: JsonValue, supplied: bool) -> None:
    if supplied:
        raise ValueError("does not accept a value")


OPERATORS: dict[str, OperatorDefinition] = {
    "eq": {
        "compare": json_equal,
        "validate_value": _require_value,
        "description": "Compares values; requires a value, which may be null.",
    },
    "in": {
        "compare": _is_in,
        "validate_value": _require_array,
        "description": "Checks membership; requires an array value.",
    },
    "non_empty": {
        "compare": _non_empty,
        "validate_value": _forbid_value,
        "description": "Requires a nonempty node array; omit the filter value.",
    },
}
