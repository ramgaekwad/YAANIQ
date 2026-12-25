"""Booking writes inside MarketRepo's locked transaction. No public visit routes."""

from datetime import date, timedelta
import sqlite3
from fastapi import HTTPException
from .migrations import micros
from .moderation import held
from ..services.location_privacy import public_title
from ..services.booking_rules import (
    overlaps,
    valid_window,
    next_status,
    slot_instants,
    intervals_overlap,
)


def calendar(db):
    """SQLite stations have one implicit unit. PostgreSQL projects IST slots per unit."""
    return getattr(
        db,
        "calendar",
        """(SELECT b.*, b.station AS unit_id, s.buffer_minutes
        FROM bookings b JOIN stations s ON s.id=b.station)""",
    )


def scope_filter(db):
    """Reconcile only units held by this transaction."""
    if hasattr(db, "scope"):
        return "AND b.unit_id=ANY(?::uuid[])", (db.scope,)
    return "", ()


def record(
    db, now, key, kind, old, new, actor, uid=None, operator=None, case=None, reason=None
):
    return db.execute(
        """INSERT INTO booking_events
    (booking_id,kind,from_status,to_status,actor_type,user_id,operator_ref,case_ref,reason,occurred_at,dedupe_key)
    VALUES(?,?,?,?,?,?,?,?,?,?,?) RETURNING id""",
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
    ).fetchone()[0]


def occupancy(db, unit_id, buffer, now, exclude=None):
    """Yield reserved intervals, extending late closure through actual end."""
    for row in db.execute(
        f"""SELECT b.id,b.day,b.start_hour,b.end_hour,b.status,c.ended_at
    FROM {calendar(db)} b LEFT JOIN charging_sessions c ON b.id=c.booking_id
    WHERE b.unit_id=? AND b.status IN ('Confirmed','Active','Completed','Interrupted')""",
        (unit_id,),
    ):
        if row["id"] == exclude:
            continue
        start, end = slot_instants(row["day"], row["start_hour"], row["end_hour"])
        interval = busy_interval(
            start, end, row["status"], row["ended_at"], buffer, now
        )
        if interval:
            yield interval


def busy_interval(start, end, status, ended_at, buffer, now):
    """Use the later of scheduled and actual end, or no end for an overrun."""
    if ended_at is not None:
        end = max(end, now + timedelta(microseconds=ended_at - micros(now)))
    if status == "Active" and now >= end:
        end = None
    if end is None or end + timedelta(minutes=buffer) > now:
        return start, end
    return None


def blocked(db, unit_id, buffer, now, key):
    return any(
        start <= now and (end is None or now < end + timedelta(minutes=buffer))
        for start, end in occupancy(db, unit_id, buffer, now, key)
    )


def conflict(db, unit_id, buffer, now, day, start, end, exclude=None):
    busy = occupancy(db, unit_id, buffer, now, exclude)
    return overlaps_busy(busy, buffer, day, start, end)


def overlaps_busy(busy, buffer, day, start, end):
    a, b = slot_instants(day, start, end)
    return any(y is None or intervals_overlap(a, b, x, y, buffer) for x, y in busy)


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


def displace(db, now, unit_id, buffer, day, start, end, key):
    for req in list_neighbor_requests(db, unit_id, day, key):
        if overlaps(
            req["start_hour"],
            req["end_hour"],
            start,
            end,
            buffer,
            a_day=req["day"],
            b_day=day,
        ):
            transition(db, now, req["id"], "decline", kind="displaced")


def list_neighbor_requests(
    db: sqlite3.Connection,
    unit_id,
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
        f"""SELECT id, driver, day, start_hour, end_hour FROM {calendar(db)} b
           WHERE unit_id=? AND day IN (?, ?, ?) AND status='Requested' AND id!=?""",
        (unit_id, *days, exclude_booking_id),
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
        f"""SELECT b.*,s.owner,u.is_system FROM {calendar(db)} b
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
            if tuple(prior[i] for i in range(3)) == (key, operator, reason):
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
                and blocked(db, b["unit_id"], b["buffer_minutes"], now, key)
            ):
                raise HTTPException(409, "Cancellation window closed.")
            kind = "blocked_cancelled"
    elif not host and not (
        action == "decline" and kind in ("displaced", "suspended") and uid is None
    ):
        raise HTTPException(403, "Access denied.")
    if action in ("accept", "decline") and now >= start:
        raise HTTPException(409, "Approval window closed.")
    if action == "accept":
        station = db.execute(
            "SELECT * FROM stations WHERE id=?", (b["station"],)
        ).fetchone()
        if station["archived"] or station["kind"] != "Home" or held(db, b["station"]):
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
        b["unit_id"],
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
            db, b["unit_id"], b["buffer_minutes"], now, key
        ):
            raise HTTPException(409, "Visit unavailable.")
        if hasattr(db, "calendar"):
            db.execute(
                "INSERT INTO charging_sessions(booking_id,station_id,unit_id,started_at) VALUES(?,?,?,?)",
                (key, b["station"], b["unit_id"], micros(now)),
            )
        else:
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
        "suspended": "declined because the listing was suspended",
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
                f"Booking #{key} at {public_title(b['snap_title'] or 'station')} ({b['day']} {b['start_hour']:02d}:00–{b['end_hour']:02d}:00 IST) was {description}.",
                now.isoformat(),
            ),
        )
    if action == "accept":
        displace(
            db,
            now,
            b["unit_id"],
            b["buffer_minutes"],
            b["day"],
            b["start_hour"],
            b["end_hour"],
            key,
        )
    return new


def reconcile_occupancy(db, now):
    """Emit at most one overdue or blocked alert per affected booking."""
    scope, args = scope_filter(db)
    rows = db.execute(
        f"""SELECT b.*,s.owner FROM {calendar(db)} b
        JOIN stations s ON s.id=b.station
        WHERE b.status IN ('Active','Confirmed') AND b.day<=? {scope}""",
        (now.date().isoformat(), *args),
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
            and blocked(db, b["unit_id"], b["buffer_minutes"], now, key)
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
