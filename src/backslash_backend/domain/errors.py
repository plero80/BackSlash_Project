"""Errors shared by the domain, application, and infrastructure layers."""


class GraphNotFoundError(LookupError):
    """The requested graph is not registered in the repository."""
