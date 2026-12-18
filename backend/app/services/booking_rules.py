"""Pure booking rules: quotes, absolute-time overlap checks, time windows, and state transitions."""

from datetime import date, datetime, timedelta

from fastapi import HTTPException

from ..core.config import IST

TERMINAL_STATUSES = frozenset(
    {"Declined", "Cancelled", "Expired", "Completed", "Interrupted"}
)

# (current_status, action) -> next_status
TRANSITIONS: dict[tuple[str, str], str] = {
    ("Requested", "accept"): "Confirmed",
    ("Requested", "decline"): "Declined",
    ("Requested", "cancel"): "Cancelled",
    ("Requested", "expire"): "Expired",
    ("Confirmed", "expire"): "Expired",
    ("Confirmed", "start"): "Active",
    ("Active", "complete"): "Completed",
    ("Active", "interrupt"): "Interrupted",
    ("Confirmed", "cancel"): "Cancelled",
}


def quote(price: int, hours: int) -> int:
    """Compute frozen integer INR estimate for a reservation."""
    if price <= 0:
        raise ValueError("Price must be positive.")
    if not 1 <= hours <= 4:
        raise ValueError("Duration must be between 1 and 4 whole hours.")
    return price * hours


def slot_instants(
    day: str | date, start_hour: int, end_hour: int
) -> tuple[datetime, datetime]:
    """Convert an IST calendar day and [start_hour, end_hour) pair into IST datetimes.

    Hour 24 maps to 00:00 of the following calendar day.
    """
    base_date = date.fromisoformat(day) if isinstance(day, str) else day
    midnight = datetime(
        base_date.year, base_date.month, base_date.day, 0, 0, tzinfo=IST
    )
    return midnight + timedelta(hours=start_hour), midnight + timedelta(hours=end_hour)


def intervals_overlap(
    a_start: datetime,
    a_end: datetime,
    b_start: datetime,
    b_end: datetime,
    buffer_minutes: int = 0,
) -> bool:
    """Return True if half-open datetime intervals collide when padded at the end by buffer."""
    pad = timedelta(minutes=buffer_minutes)
    return a_start < (b_end + pad) and (a_end + pad) > b_start


def overlaps(
    a_start: int,
    a_end: int,
    b_start: int,
    b_end: int,
    buffer_minutes: int = 0,
    *,
    a_day: str | date = "2026-01-01",
    b_day: str | date | None = None,
) -> bool:
    """Compare two [start, end) hour intervals (on the same or neighboring days) with buffer."""
    day_b = a_day if b_day is None else b_day
    dt_a_start, dt_a_end = slot_instants(a_day, a_start, a_end)
    dt_b_start, dt_b_end = slot_instants(day_b, b_start, b_end)
    return intervals_overlap(dt_a_start, dt_a_end, dt_b_start, dt_b_end, buffer_minutes)


def valid_window(
    now: datetime,
    day: str,
    start: int,
    hours: int,
    opens: int,
    closes: int,
    *,
    enabled: bool = True,
    closed_for_day: bool = False,
    is_blackout: bool = False,
) -> tuple[date, int]:
    """Validate booking date, slot duration, future horizon, and station hours.

    Returns (parsed_date, end_hour). Raises HTTPException(422) for invalid static values
    and HTTPException(409) for time/availability conflicts.
    """
    if not 1 <= hours <= 4 or not 0 <= start <= 23:
        raise HTTPException(422, "Invalid start hour or duration.")
    try:
        chosen = date.fromisoformat(day)
    except ValueError:
        raise HTTPException(422, "Invalid date.") from None

    end = start + hours
    today = now.date()
    if not today <= chosen <= today + timedelta(days=7) or (
        chosen == today and start <= now.hour
    ):
        raise HTTPException(409, "Choose a future slot within the next seven days.")

    if (
        not enabled
        or closed_for_day
        or is_blackout
        or not (opens <= start < end <= closes)
    ):
        raise HTTPException(409, "Outside available hours.")

    return chosen, end


def next_status(current: str, action: str) -> str:
    """Resolve the next booking status from the state transition table."""
    target = TRANSITIONS.get((current, action))
    if target is None:
        raise HTTPException(409, "Booking has already changed.")
    return target
