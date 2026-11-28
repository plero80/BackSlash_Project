"""Thin HTTP boundary for graph queries."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status

from backslash_backend.api.dependencies import (
    GraphNotFoundError,
    QueryFacade,
    get_query_facade,
)
from backslash_backend.api.filter_mapping import to_domain_filter
from backslash_backend.api.schemas import ErrorResponse, GraphQueryRequest, GraphResponse


router = APIRouter(prefix="/graphs", tags=["graphs"])


@router.post(
    "/query",
    response_model=GraphResponse,
    summary="Query a graph using composable route filters",
    responses={
        404: {"model": ErrorResponse, "description": "Graph is not registered"},
        503: {"model": ErrorResponse, "description": "Query service is not configured"},
    },
)
def query_graph(
    query: GraphQueryRequest,
    facade: Annotated[QueryFacade | None, Depends(get_query_facade)],
) -> GraphResponse:
    if facade is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Graph query service is not configured.",
        )

    try:
        filters = [to_domain_filter(item) for item in query.filters]
        graph = facade.execute(query.graph_name, filters)
    except GraphNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Graph '{query.graph_name}' was not found.",
        ) from exc

    return GraphResponse.from_graph(graph)
