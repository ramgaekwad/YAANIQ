"""Application factory wiring repository, clock, middleware, routes, and static files."""

import asyncio
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .api.routes import build_router
from .core.clock import Clock, system_clock
from .core.config import ALLOWED_HOSTS, COOKIE_NAME, ROOT
from .repo.deliveries import worker
from .repo.reviews import expire
from .repo.market_repo import MarketRepo


def create_market_app(
    db_path: Path | str = ROOT / "market.sqlite3",
    clock: Clock = system_clock,
    *,
    repo: MarketRepo | None = None,
    demo_arrivals: bool = False,
    delivery_worker: bool = True,
    review_lifetime: int = 86400,
    staging: bool = False,
) -> FastAPI:
    """Build a configured FastAPI marketplace application."""
    if staging and (repo is not None or Path(db_path).exists() or not delivery_worker):
        raise ValueError("Staging requires a fresh SQLite file and the delivery worker")
    repo = repo or MarketRepo(db_path)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        repo.init_schema(clock)
        with repo.connect_with_expiry(clock) as (db, now):
            expire(db, now)
        if not delivery_worker:
            yield
            return
        stop = asyncio.Event()
        task = asyncio.create_task(
            worker(repo, clock, stop, api.state if staging else None)
        )
        api.state.delivery_task = task
        try:
            yield
        finally:
            stop.set()
            await task

    api = FastAPI(
        title="YAANIQ Charging",
        lifespan=lifespan,
        openapi_url=None if staging else "/openapi.json",
    )
    api.state.cookie_name = "__Host-yaaniq_stage" if staging else COOKIE_NAME
    api.state.staging = staging
    if staging:
        from .core.staging import configure

        configure(api, repo.db_path)

    @api.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        # Default errors echo invalid inputs, including unexpected address fields.
        if request.url.path.startswith(("/api/stations", "/api/discovery")):
            return JSONResponse(
                {
                    "detail": "Check your entries and leave out private location details."
                },
                status_code=422,
                headers={"Cache-Control": "no-store"},
            )
        return await request_validation_exception_handler(request, exc)

    if not 1 <= review_lifetime <= 86400:
        raise ValueError("Review lifetime must be 1 to 86400 seconds")
    api.state.review_lifetime = review_lifetime
    api.state.demo_arrivals = demo_arrivals
    api.add_middleware(
        TrustedHostMiddleware, allowed_hosts=["127.0.0.1"] if staging else ALLOWED_HOSTS
    )
    api.include_router(build_router(repo, clock))
    api.mount("/", StaticFiles(directory=ROOT / "web", html=True))
    return api
