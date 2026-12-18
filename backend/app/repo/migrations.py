"""Atomic upgrades. Never use executescript inside the maintenance transaction."""

from contextlib import closing
from datetime import datetime, timezone, timedelta
from pathlib import Path
import sqlite3
import tempfile

from ..services.booking_rules import TRANSITIONS, slot_instants

VERSION = 2


def micros(now):
    return (
        now.astimezone(timezone.utc) - datetime(1970, 1, 1, tzinfo=timezone.utc)
    ) // timedelta(microseconds=1)


def statements(db, sql):
    pending = ""
    for line in sql.splitlines(True):
        pending += line
        if sqlite3.complete_statement(pending):
            db.execute(pending)
            pending = ""
    if pending.strip():
        raise ValueError("Incomplete migration")


def check(db):
    if (
        db.execute("PRAGMA integrity_check").fetchone()[0] != "ok"
        or db.execute("PRAGMA foreign_key_check").fetchone()
    ):
        raise ValueError("Database integrity check failed")


def backup(path, now):
    with tempfile.NamedTemporaryFile(
        dir=path.parent,
        prefix=f"{path.name}.{micros(now)}.",
        suffix=".bak",
        delete=False,
    ) as file:
        target = file.name
    with (
        closing(sqlite3.connect(path)) as source,
        closing(sqlite3.connect(target)) as copy,
    ):
        source.backup(copy)
        check(copy)
        with closing(sqlite3.connect(":memory:")) as restored:
            copy.backup(restored)
            check(restored)
            if list(source.iterdump()) != list(restored.iterdump()):
                raise ValueError("Backup verification failed")


def validate_schema(db):
    required = {
        "booking_events",
        "charging_sessions",
        "session_history",
        "operation_receipts",
        "one_open_visit",
        "one_request",
        "legal_transition",
        "protect_booking_events_UPDATE",
        "protect_booking_events_DELETE",
        "one_delivery",
        "require_visit",
        "require_event",
    }
    present = {r[0] for r in db.execute("SELECT name FROM sqlite_master")}
    if not required <= present:
        raise ValueError("Incomplete marketplace schema")
    db.execute("SELECT start_hour,end_hour FROM bookings LIMIT 0")
    db.execute("SELECT event_id FROM notifications LIMIT 0")
    check(db)


def upgrade(db, path, clock, baseline):
    version = db.execute("PRAGMA user_version").fetchone()[0]
    if version == VERSION:
        validate_schema(db)
        return
    if version not in (0, 1):
        raise ValueError("Unsupported marketplace schema")
    now = clock()
    tables = {
        r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")
    }
    if tables:
        if not {"users", "stations", "sessions", "bookings"} <= tables:
            raise ValueError("Unknown legacy schema")
        check(db)
        backup(path, now)
    elif version:
        raise ValueError("Missing baseline tables")
    if version == 0:
        baseline(db)
        db.execute("PRAGMA user_version=1")
    if db.execute("""SELECT 1 FROM bookings WHERE driver IS NULL OR station IS NULL
           OR day IS NULL OR amount IS NULL OR start IS NULL OR end IS NULL""").fetchone():
        raise ValueError("Incomplete booking")
    for row in db.execute("SELECT day,start,end,status FROM bookings"):
        if (
            row["status"]
            not in ("Requested", "Confirmed", "Cancelled", "Declined", "Expired")
            or not 0 <= row["start"] < row["end"] <= 24
        ):
            raise ValueError("Unsupported legacy booking")
        slot_instants(row["day"], row["start"], row["end"])
    statements(db, Path(__file__).with_name("0002_visits.sql").read_text())
    db.execute(
        """INSERT INTO booking_events(booking_id,kind,to_status,actor_type,occurred_at,dedupe_key)
    SELECT id,'baseline',status,'system',?,id||':baseline' FROM bookings""",
        (micros(now),),
    )
    guards = " OR ".join(
        f"(OLD.status='{old}' AND NEW.status='{new}')"
        for old, new in sorted({(s, t) for (s, _), t in TRANSITIONS.items()})
    )
    db.execute(f"""CREATE TRIGGER legal_transition BEFORE UPDATE OF status ON bookings
    WHEN NEW.status IS NULL OR NOT ({guards})
    BEGIN SELECT RAISE(ABORT,'illegal transition'); END""")
    for table in ("booking_events", "session_history", "charging_sessions"):
        for op in ("DELETE", "UPDATE"):
            if table == "charging_sessions" and op == "UPDATE":
                continue
            db.execute(f"""CREATE TRIGGER protect_{table}_{op} BEFORE {op} ON {table}
            BEGIN SELECT RAISE(ABORT,'immutable history'); END""")
    validate_schema(db)
    db.execute("PRAGMA user_version=2")
