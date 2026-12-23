"""Application factory wiring repository, clock, middleware, routes, and static files."""

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .api.routes import build_router
from .core.clock import Clock, system_clock
from .core.config import ALLOWED_HOSTS, ROOT
from .repo.market_repo import MarketRepo


def create_market_app(
    db_path: Path | str = ROOT / "market.sqlite3",
    clock: Clock = system_clock,
    *,
    repo: MarketRepo | None = None,
    demo_arrivals: bool = False,
) -> FastAPI:
    """Build a configured FastAPI marketplace application."""
    repo = repo or MarketRepo(db_path)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        repo.init_schema(clock)
        with repo.connect_with_expiry(clock):
            pass
        yield

    api = FastAPI(title="YAANIQ Charging", lifespan=lifespan)
    api.state.demo_arrivals = demo_arrivals
    api.add_middleware(TrustedHostMiddleware, allowed_hosts=ALLOWED_HOSTS)
    api.include_router(build_router(repo, clock))
    api.mount("/", StaticFiles(directory=ROOT / "web", html=True))
    return api
