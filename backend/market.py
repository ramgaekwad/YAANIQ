"""Local charging marketplace entrypoint and compatibility exports."""

from .app.core.clock import Clock, system_clock
from .app.core.config import AREAS, IST, ROOT, SEED
from .app.factory import create_market_app


def create_market(path=ROOT / "market.sqlite3", clock: Clock = system_clock):
    """Create a marketplace FastAPI app using the modular application factory."""
    return create_market_app(db_path=path, clock=clock)


app = create_market()

__all__ = ["AREAS", "IST", "ROOT", "SEED", "app", "create_market"]
