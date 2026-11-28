"""Application factory and local server entry point."""

from pathlib import Path

from fastapi import FastAPI
import uvicorn

from backslash_backend.api.dependencies import QueryFacade
from backslash_backend.api.routes import router
from backslash_backend.infrastructure import GraphLoader, GraphRepository
from backslash_backend.services import GraphQueryFacade, QueryEngine


def create_app(query_facade: QueryFacade | None = None) -> FastAPI:
    app = FastAPI(
        title="Backslash Graph Query API",
        version="0.1.0",
        description=(
            "Query microservice graphs using start, sink, and contains filters. "
            "Filters combine using AND on the same directed walk."
        ),
    )
    app.state.query_facade = query_facade
    app.include_router(router)
    return app


app = create_app(
    GraphQueryFacade(
        repository=GraphRepository(
            loader=GraphLoader(),
            graph_paths={
                "train-ticket-be": Path(__file__).resolve().parents[2] / "data" / "train-ticket-be.json",
            },
        ),
        engine=QueryEngine(),
    )
)


def run() -> None:
    uvicorn.run(app, host="127.0.0.1", port=8000)
