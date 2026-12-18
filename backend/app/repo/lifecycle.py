"""Booking writes inside MarketRepo's locked transaction. No public visit routes."""

from datetime import date, timedelta
import sqlite3
from fastapi import HTTPException
from .migrations import micros
from ..services.booking_rules import (
    overlaps,
    valid_window,
    next_status,
    slot_instants,
    intervals_overlap,
)


def record(
    db, now, key, kind, old, new, actor, uid=None, operator=None, case=None, reason=None
):
    return db.execute(
        """INSERT INTO booking_events
    (booking_id,kind,from_status,to_status,actor_type,user_id,operator_ref,case_ref,reason,occurred_at,dedupe_key)
    VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
        (
            key,
            kind,
            old,
            new,
            actor,
            uid,
            operator,
            case,
            reason,
            micros(now),
            f"{key}:{kind}",
        ),
    ).lastrowid


def occupancy(db, station, buffer, now, exclude=None):
    """Yield reserved intervals, extending late closure through actual end."""
    for row in db.execute(
        """SELECT b.id,b.day,b.start_hour,b.end_hour,b.status,c.ended_at
    FROM bookings b LEFT JOIN charging_sessions c ON b.id=c.booking_id
    WHERE b.station=? AND b.status IN ('Confirmed','Active','Completed','Interrupted')""",
        (station,),
    ):
        if row["id"] == exclude:
            continue
        start, end = slot_instants(row["day"], row["start_hour"], row["end_hour"])
        if row["ended_at"] is not None:
            end = max(end, now + timedelta(microseconds=row["ended_at"] - micros(now)))
        if row["status"] == "Active" and now >= end:
            end = None
        if end is None or end + timedelta(minutes=buffer) > now:
            yield start, end


def blocked(db, station, buffer, now, key):
    return any(
        start <= now and (end is None or now < end + timedelta(minutes=buffer))
        for start, end in occupancy(db, station, buffer, now, key)
    )


def conflict(db, station, buffer, now, day, start, end, exclude=None):
    a, b = slot_instants(day, start, end)
    return any(
        y is None or intervals_overlap(a, b, x, y, buffer)
        for x, y in occupancy(db, station, buffer, now, exclude)
    )


def get_station_day_window(
    db: sqlite3.Connection, station: sqlite3.Row, chosen_date: date
) -> tuple[int, int, bool, bool]:
    """Return (opens, closes, closed_for_day, is_blackout) for a station on a date."""
    weekday = chosen_date.weekday()
    sched = db.execute(
        "SELECT opens, closes, closed FROM station_schedules WHERE station_id=? AND weekday=?",
        (station["id"], weekday),
    ).fetchone()
    opens = sched["opens"] if sched else station["opens"]
    closes = sched["closes"] if sched else station["closes"]
    closed_for_day = bool(sched["closed"]) if sched else False
    blackout = db.execute(
        "SELECT 1 FROM station_blackouts WHERE station_id=? AND day=?",
        (station["id"], chosen_date.isoformat()),
    ).fetchone()
    return opens, closes, closed_for_day, blackout is not None


def displace(db, now, station, day, start, end, key):
    for req in list_neighbor_requests(db, station["id"], day, key):
        if overlaps(
            req["start_hour"],
            req["end_hour"],
            start,
            end,
            station["buffer_minutes"],
            a_day=req["day"],
            b_day=day,
        ):
            transition(db, now, req["id"], "decline", kind="displaced")


def list_neighbor_requests(
    db: sqlite3.Connection,
    station_id: int,
    day: str,
    exclude_booking_id: int,
) -> list[sqlite3.Row]:
    """Return pending Requested bookings on day ± 1 for conflict auto-decline."""
    chosen = date.fromisoformat(day)
    days = (
        (chosen - timedelta(days=1)).isoformat(),
        day,
        (chosen + timedelta(days=1)).isoformat(),
    )
    return db.execute(
        """SELECT id, driver, day, start_hour, end_hour FROM bookings
           WHERE station=? AND day IN (?, ?, ?) AND status='Requested' AND id!=?""",
        (station_id, *days, exclude_booking_id),
    ).fetchall()


def transition(
    db,
    now,
    key,
    action,
    uid=None,
    *,
    kind=None,
    verified=False,
    operator=None,
    case=None,
    reason=None,
):
    """Apply a guarded transition inside the caller's locked transaction."""
    b = db.execute(
        """SELECT b.*,s.owner,s.buffer_minutes,u.is_system FROM bookings b
    JOIN stations s ON s.id=b.station LEFT JOIN users u ON u.id=s.owner WHERE b.id=?""",
        (key,),
    ).fetchone()
    if not b:
        raise HTTPException(404, "Unknown booking.")
    old = b["status"]
    host = uid is not None and uid == b["owner"]
    driver = uid is not None and uid == b["driver"]
    actor = "host" if host else "driver" if driver else "system"
    if action == "complete" and host and old == "Completed":
        return "Completed"
    if action == "interrupt" and case and operator:
        prior = db.execute(
            "SELECT booking_id,operator_ref,reason FROM booking_events WHERE case_ref=?",
            (case,),
        ).fetchone()
        if prior:
            if tuple(prior) == (key, operator, reason):
                return "Interrupted"
            raise HTTPException(409, "Case already used.")
    new = next_status(old, action)
    start, end = slot_instants(b["day"], b["start_hour"], b["end_hour"])
    if action == "expire":
        if uid is not None or now < (start if old == "Requested" else end):
            raise HTTPException(409, "Booking is not due.")
        kind = "unapproved" if old == "Requested" else "unused"
    elif action == "interrupt":
        if (
            not operator
            or not case
            or reason not in ("abandoned", "participant_report", "simulation_fault")
            or uid is not None
        ):
            raise HTTPException(403, "Audited operator resolution required.")
        actor = "operator"
    elif action == "cancel":
        if not (host or driver):
            raise HTTPException(403, "Access denied.")
        if now >= start:
            if not (
                driver
                and old == "Confirmed"
                and now < end
                and blocked(db, b["station"], b["buffer_minutes"], now, key)
            ):
                raise HTTPException(409, "Cancellation window closed.")
            kind = "blocked_cancelled"
    elif not host and not (action == "decline" and kind == "displaced" and uid is None):
        raise HTTPException(403, "Access denied.")
    if action in ("accept", "decline") and now >= start:
        raise HTTPException(409, "Approval window closed.")
    if action == "accept":
        station = db.execute(
            "SELECT * FROM stations WHERE id=?", (b["station"],)
        ).fetchone()
        if station["archived"] or station["kind"] != "Home":
            raise HTTPException(409, "Listing unavailable.")
        opens, closes, closed, blackout = get_station_day_window(
            db, station, start.date()
        )
        valid_window(
            now,
            b["day"],
            b["start_hour"],
            b["end_hour"] - b["start_hour"],
            opens,
            closes,
            enabled=bool(station["enabled"]),
            closed_for_day=closed,
            is_blackout=blackout,
        )
    if action == "accept" and conflict(
        db,
        b["station"],
        b["buffer_minutes"],
        now,
        b["day"],
        b["start_hour"],
        b["end_hour"],
        key,
    ):
        raise HTTPException(409, "That slot is already booked.")
    if action == "start":
        if not verified or b["is_system"]:
            raise HTTPException(403, "Verified arrival required.")
        if not start <= now < end or blocked(
            db, b["station"], b["buffer_minutes"], now, key
        ):
            raise HTTPException(409, "Visit unavailable.")
        db.execute(
            "INSERT INTO charging_sessions(booking_id,station_id,started_at) VALUES(?,?,?)",
            (key, b["station"], micros(now)),
        )
    if old == "Active":
        if not db.execute(
            """UPDATE charging_sessions SET ended_at=?,outcome=?,reason=?
        WHERE booking_id=? AND ended_at IS NULL AND started_at<=?""",
            (micros(now), new, reason, key, micros(now)),
        ).rowcount:
            raise HTTPException(409, "Invalid session end.")
    kind = (
        kind
        or {
            "accept": "accepted",
            "decline": "declined",
            "cancel": "cancelled",
            "start": "started",
            "complete": "completed",
            "interrupt": "interrupted",
        }[action]
    )
    event = record(db, now, key, kind, old, new, actor, uid, operator, case, reason)
    if not db.execute(
        "UPDATE bookings SET status=? WHERE id=? AND status=?", (new, key, old)
    ).rowcount:
        raise HTTPException(409, "Booking changed.")
    if "Active" in (old, new):
        db.execute(
            "INSERT INTO session_history(session_id,booking_id,event_id) SELECT id,booking_id,? FROM charging_sessions WHERE booking_id=?",
            (event, key),
        )
    recipients = {b["driver"]}
    if new not in ("Confirmed", "Declined"):
        recipients.add(b["owner"])
    description = {
        "paused": "declined because the host paused the listing",
        "displaced": "declined because another booking was confirmed",
        "accepted": "accepted",
        "unapproved": "expired without approval",
        "unused": "expired without activation",
        "blocked_cancelled": "cancelled by the driver",
        "cancelled": f"cancelled by the {actor}",
    }.get(kind, kind)
    for recipient in recipients - {None}:
        db.execute(
            """INSERT INTO notifications(user_id,booking_id,event_id,message,created_at)
        VALUES(?,?,?,?,?)""",
            (
                recipient,
                key,
                event,
                f"Booking #{key} at {b['snap_title'] or 'station'} ({b['day']} {b['start_hour']:02d}:00–{b['end_hour']:02d}:00 IST) was {description}.",
                now.isoformat(),
            ),
        )
    if action == "accept":
        displace(db, now, station, b["day"], b["start_hour"], b["end_hour"], key)
    return new


def reconcile_occupancy(db, now):
    """Emit at most one overdue or blocked alert per affected booking."""
    rows = db.execute(
        """SELECT b.*,s.owner,s.buffer_minutes FROM bookings b
        JOIN stations s ON s.id=b.station
        WHERE b.status IN ('Active','Confirmed') AND b.day<=?""",
        (now.date().isoformat(),),
    ).fetchall()
    for b in rows:
        start, end = slot_instants(b["day"], b["start_hour"], b["end_hour"])
        key = b["id"]
        if b["status"] == "Active" and now >= end:
            kind = "overdue"
            recipients = {b["owner"], b["driver"]}
            message = f"Booking #{key} is still active after its scheduled end. Review the visit."
        elif (
            b["status"] == "Confirmed"
            and start <= now < end
            and blocked(db, b["station"], b["buffer_minutes"], now, key)
        ):
            kind = "blocked"
            recipients = {b["driver"]}
            message = f"Booking #{key} is blocked by a prior visit. You can cancel while blocked."
        else:
            continue
        if db.execute(
            "SELECT 1 FROM booking_events WHERE dedupe_key=?", (f"{key}:{kind}",)
        ).fetchone():
            continue
        event = record(db, now, key, kind, None, None, "system")
        if kind == "overdue":
            db.execute(
                "INSERT INTO session_history(session_id,booking_id,event_id) SELECT id,booking_id,? FROM charging_sessions WHERE booking_id=?",
                (event, key),
            )
        for uid in recipients - {None}:
            db.execute(
                "INSERT INTO notifications(user_id,booking_id,event_id,message,created_at) VALUES(?,?,?,?,?)",
                (uid, key, event, message, now.isoformat()),
            )
