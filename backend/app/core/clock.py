"""Injectable clock abstraction returning timezone-aware IST datetimes."""

from datetime import datetime
from typing import Callable

from .config import IST

Clock = Callable[[], datetime]


def system_clock() -> datetime:
    """Return the current wall-clock time in IST."""
    return datetime.now(IST)
