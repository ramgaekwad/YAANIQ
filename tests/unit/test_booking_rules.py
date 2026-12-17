"""Unit tests for pure marketplace booking rules and state transitions."""

from datetime import datetime

from fastapi import HTTPException
import pytest

from backend.app.core.config import IST
from backend.app.services.booking_rules import (
    next_status,
    overlaps,
    quote,
    slot_instants,
    valid_window,
)


def test_quote_computes_integer_inr():
    assert quote(60, 2) == 120
    assert quote(150, 4) == 600
    with pytest.raises(ValueError):
        quote(0, 2)
    with pytest.raises(ValueError):
        quote(60, 5)


@pytest.mark.parametrize(
    ("a", "b", "buf", "expected"),
    [
        ((10, 12), (12, 14), 0, False),  # adjacent slots do not overlap without buffer
        ((10, 12), (11, 13), 0, True),  # partial overlap
        ((10, 12), (10, 12), 0, True),  # exact overlap
        ((10, 12), (12, 14), 15, True),  # 15m buffer blocks immediate adjacent hour
        ((10, 12), (12, 14), 30, True),  # 30m buffer blocks immediate adjacent hour
        ((10, 12), (13, 14), 30, False),  # 1 hour gap satisfies 30m buffer
    ],
)
def test_overlaps_and_buffers(a, b, buf, expected):
    assert overlaps(a[0], a[1], b[0], b[1], buffer_minutes=buf) is expected
    assert overlaps(b[0], b[1], a[0], a[1], buffer_minutes=buf) is expected


@pytest.mark.parametrize(
    ("buf", "expected"),
    [
        (0, False),
        (15, True),
        (30, True),
    ],
)
def test_cross_midnight_overlaps_with_buffer(buf, expected):
    s1, e1 = slot_instants("2026-12-18", 23, 24)
    assert e1 == datetime(2026, 12, 19, 0, 0, tzinfo=IST)
    assert s1 < e1

    assert (
        overlaps(
            23, 24, 0, 1, buffer_minutes=buf, a_day="2026-12-18", b_day="2026-12-19"
        )
        is expected
    )
    assert (
        overlaps(
            0, 1, 23, 24, buffer_minutes=buf, a_day="2026-12-19", b_day="2026-12-18"
        )
        is expected
    )


def test_valid_window_boundaries():
    now = datetime(2026, 12, 17, 10, 15, tzinfo=IST)

    # Same-day past or current hour rejected (409); later hour accepted.
    with pytest.raises(HTTPException) as exc:
        valid_window(now, "2026-12-17", 10, 1, 7, 24)
    assert exc.value.status_code == 409

    chosen, end = valid_window(now, "2026-12-17", 11, 4, 7, 24)
    assert chosen.isoformat() == "2026-12-17"
    assert end == 15

    # Hour 24 closing boundary works cleanly.
    _, end_midnight = valid_window(now, "2026-12-18", 20, 4, 0, 24)
    assert end_midnight == 24

    # Today + 7 days inclusive allowed; +8 days rejected (409).
    valid_window(now, "2026-12-24", 10, 2, 7, 22)
    with pytest.raises(HTTPException) as exc:
        valid_window(now, "2026-12-25", 10, 2, 7, 22)
    assert exc.value.status_code == 409


def test_valid_window_static_and_availability_errors():
    now = datetime(2026, 12, 17, 10, 0, tzinfo=IST)

    with pytest.raises(HTTPException) as bad_date:
        valid_window(now, "2026-02-30", 10, 1, 7, 22)
    assert bad_date.value.status_code == 422

    with pytest.raises(HTTPException) as bad_hours:
        valid_window(now, "2026-12-18", 10, 5, 7, 22)
    assert bad_hours.value.status_code == 422

    for kwargs in (
        {"enabled": False},
        {"closed_for_day": True},
        {"is_blackout": True},
    ):
        with pytest.raises(HTTPException) as closed:
            valid_window(now, "2026-12-18", 10, 2, 7, 22, **kwargs)
        assert closed.value.status_code == 409


def test_next_status_table():
    assert next_status("Requested", "accept") == "Confirmed"
    assert next_status("Requested", "decline") == "Declined"
    assert next_status("Requested", "cancel") == "Cancelled"
    assert next_status("Confirmed", "cancel") == "Cancelled"

    for bad in (
        ("Confirmed", "accept"),
        ("Declined", "cancel"),
        ("Cancelled", "accept"),
        ("Expired", "accept"),
    ):
        with pytest.raises(HTTPException) as exc:
            next_status(*bad)
        assert exc.value.status_code == 409
