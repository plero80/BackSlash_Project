"""Application factory and local server entry point."""

from fastapi import FastAPI
import uvicorn

from backslash_backend.api.dependencies import GraphQueryFacade
from backslash_backend.api.routes import router


def create_app(query_facade: GraphQueryFacade | None = None) -> FastAPI:
    app = FastAPI(
        title="Backslash Graph Query API",
        version="0.1.0",
        description=(
            "Query microservice graphs using start, sink, and contains filters. "
            "The API stage is available; graph execution requires a configured query facade."
        ),
    )
    app.state.query_facade = query_facade
    app.include_router(router)
    return app


app = create_app()


def run() -> None:
    uvicorn.run(app, host="127.0.0.1", port=8000)
