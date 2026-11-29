"""JSON value comparison shared by graph metadata and filter predicates."""


def json_equal(actual: object, expected: object) -> bool:
    """Compare nested JSON values, keeping booleans distinct from numbers."""
    if isinstance(actual, bool) or isinstance(expected, bool):
        return type(actual) is type(expected) and actual == expected
    if isinstance(actual, list) and isinstance(expected, list):
        return len(actual) == len(expected) and all(
            json_equal(item, value) for item, value in zip(actual, expected)
        )
    if isinstance(actual, dict) and isinstance(expected, dict):
        return actual.keys() == expected.keys() and all(
            json_equal(actual[key], value) for key, value in expected.items()
        )
    return actual == expected
