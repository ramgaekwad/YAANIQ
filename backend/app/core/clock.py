"""Injectable clock abstraction returning timezone-aware IST datetimes."""

from datetime import datetime
from typing import Callable

from .config import IST

Clock = Callable[[], datetime]


def read_clock(clock: Clock) -> datetime:
    """Use one aware instant for both calendar rules and stored timestamps."""
    now = clock()
    if now.utcoffset() is None:
        raise ValueError("Marketplace clock must be timezone-aware")
    return now.astimezone(IST)


def system_clock() -> datetime:
    """Return the current wall-clock time in IST."""
    return datetime.now(IST)
