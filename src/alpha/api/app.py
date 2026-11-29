"""HTTP API (ARCHITECTURE.md §7, ADR-011).

``create_app`` wires the shared context, error handlers, request log, and
the routers. Route handlers live in ``alpha.api.routers`` and only translate
HTTP to use cases; JSON is built by ``alpha.report`` and validated against
``alpha.api.schemas``.
"""

import mimetypes
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request, Response
from fastapi.staticfiles import StaticFiles

from alpha import __version__
from alpha.api.context import ApiContext
from alpha.api.errors import install_error_handlers
from alpha.api.request_log import install_request_log
from alpha.api.routers import ROUTERS
from alpha.api.routers.meta import STATIC
from alpha.application.profiles import DEFAULT_PROFILE
from alpha.llm import DEFAULT_MODEL


def create_app(
    data_dir: Path,
    dem_api_key: str | None = None,
    llm_model: str = DEFAULT_MODEL,
    profile: str = DEFAULT_PROFILE,
) -> FastAPI:
    """``data_dir`` is the base data directory and ``profile`` the profile
    active at start (ADR-021). ``dem_api_key`` enables DEM downloads
    (``POST /tracks/{id}/dem``) and ``llm_model`` names the local Ollama
    model. Both are passed in by the entry point; the key is kept in memory
    and never returned or logged."""

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        context = ApiContext.open(data_dir, profile, llm_model, dem_api_key)
        app.state.context = context
        try:
            yield
        finally:
            context.workspace.close()

    app = FastAPI(
        title="ALPHA",
        version=__version__,
        description=(
            "Deterministic analysis of GPX planned routes and recorded activities. "
            "Values are labelled calculated, estimated, observed, or unknown. "
            "ALPHA is not a navigation system and never says a route is safe."
        ),
        lifespan=lifespan,
    )
    install_error_handlers(app)
    install_request_log(app)

    # The page's own files change with ALPHA's code: the browser asks again
    # each time (cheap on this computer) instead of running stale modules
    # after an update. The pinned vendor files keep normal caching.
    @app.middleware("http")
    async def revalidate_page_files(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        response = await call_next(request)
        path = request.url.path
        if path == "/" or (
            path.startswith("/static/") and not path.startswith("/static/vendor/")
        ):
            response.headers["Cache-Control"] = "no-cache"
        return response

    for router in ROUTERS:
        app.include_router(router)
    # The page's own files and the vendored map libraries (ADR-022). Module
    # scripts need a JavaScript type, which Windows may not know for .mjs.
    mimetypes.add_type("text/javascript", ".mjs")
    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app
