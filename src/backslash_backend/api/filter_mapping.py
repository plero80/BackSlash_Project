"""Translate validated HTTP filter descriptions into safe node predicates."""

from copy import deepcopy

from backslash_backend.api.filter_operators import OPERATORS
from backslash_backend.api.schemas import FilterRequest
from backslash_backend.domain import Filter, FilterType, Node


def to_domain_filter(request: FilterRequest) -> Filter:
    """Snapshot a validated request; missing properties never match."""
    field = request.field
    compare = OPERATORS[request.operator]["compare"]
    value = deepcopy(request.value)

    def matches(node: Node) -> bool:
        return field in node.properties and compare(node.properties[field], value)

    return Filter(type=FilterType(request.type), predicate=matches)
