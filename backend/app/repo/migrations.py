"""Atomic upgrades. Never use executescript inside the maintenance transaction."""

from contextlib import closing
from datetime import datetime, timezone, timedelta
from pathlib import Path
import sqlite3
import tempfile

from ..core.clock import read_clock
from ..services.booking_rules import TRANSITIONS, slot_instants

VERSION = 8
REVIEW_TABLES = (
    "evidence_grants",
    "listing_reviews",
    "review_evidence",
    "review_events",
    "review_receipts",
)
HOLD_TABLES = ("listing_revisions", "listing_holds", "moderation_deliveries")
CASE_TABLES = (
    "staff_grants",
    "report_cases",
    "moderation_events",
    "moderation_receipts",
)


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


def validate_schema(db, version=VERSION):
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
        "initial_booking",
        "visit_interval",
        "close_once",
        "require_confirmation",
        "frozen_booking",
        "protect_session_history_DELETE",
        "protect_session_history_UPDATE",
        "protect_charging_sessions_DELETE",
    }
    if version >= 3:
        required.update(
            {
                "reserved_hours",
                "reserve_insert",
                "reserve_update",
                "valid_booking",
                "event_origin",
                "delivery_booking",
            }
        )
    if version >= 4:
        required.update(
            {
                "arrival_codes",
                "one_live_code",
                "visit_receipts",
                "revoke_on_exit",
                "visit_limits",
                "code_deadline",
                "code_closed",
            }
        )
    if version >= 5:
        required.update(CASE_TABLES)
        required.update(
            {
                "protect_moderation_UPDATE",
                "protect_moderation_DELETE",
                "one_open_report",
                "case_queue",
                "assigned_cases",
                "case_history",
            }
        )
    if version >= 6:
        required.update(HOLD_TABLES)
        required.update({"active_holds", "due_deliveries"})
        db.execute("SELECT listing_revision FROM moderation_events LIMIT 0")
    if version >= 7:
        required.update(REVIEW_TABLES)
        required.update(
            {
                "one_live_review",
                "review_expiry",
                "review_queue",
                "owner_reviews",
                "review_history",
                "protect_review_UPDATE",
                "protect_review_DELETE",
            }
        )
    if version >= 8:
        required.add("station_photos")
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
    if version not in (0, 1, 2, 3, 4, 5, 6, 7):
        raise ValueError("Unsupported marketplace schema")
    now = read_clock(clock)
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
    if version < 2:
        install_visits(db, now)
        db.execute("PRAGMA user_version=2")
    if version < 3:
        install_integrity(db)
    if version < 4:
        validate_schema(db, 3)
        statements(db, Path(__file__).with_name("0004_arrivals.sql").read_text())
        db.execute("PRAGMA user_version=4")
    validate_schema(db, max(version, 4))
    if version < 6:
        install_cases(db, version)
    if version < 7:
        validate_schema(db, 6)
        statements(db, Path(__file__).with_name("0007_reviews.sql").read_text())
        for op in ("UPDATE", "DELETE"):
            db.execute(f"""CREATE TRIGGER protect_review_{op} BEFORE {op} ON review_events
                BEGIN SELECT RAISE(ABORT,'immutable review history'); END""")
    statements(db, Path(__file__).with_name("0008_photos.sql").read_text())
    validate_schema(db)
    db.execute(f"PRAGMA user_version={VERSION}")


def install_cases(db, version):
    # SQLite cannot widen CHECK constraints in place. Keep the original
    # tables and all links intact until the new schema has accepted every row.
    if version == 5:
        for index in (
            "one_open_report",
            "case_queue",
            "assigned_cases",
            "case_history",
        ):
            db.execute(f"DROP INDEX {index}")
        for table in CASE_TABLES:
            db.execute(f"ALTER TABLE {table} RENAME TO old_{table}")
    statements(db, Path(__file__).with_name("0006_cases.sql").read_text())
    if version == 5:
        for table in CASE_TABLES:
            columns = ",".join(
                row[1] for row in db.execute(f"PRAGMA table_info(old_{table})")
            )
            db.execute(
                f"INSERT INTO {table} ({columns}) SELECT {columns} FROM old_{table}"
            )
        for table in reversed(CASE_TABLES):
            db.execute(f"DROP TABLE old_{table}")
    else:
        statements(db, Path(__file__).with_name("backfill_reports.sql").read_text())
    for op in ("UPDATE", "DELETE"):
        db.execute(f"""CREATE TRIGGER protect_moderation_{op} BEFORE {op} ON moderation_events
            BEGIN SELECT RAISE(ABORT,'immutable moderation history'); END""")


def install_integrity(db):
    validate_schema(db, 2)
    statements(db, Path(__file__).with_name("0003_integrity.sql").read_text())
    if (
        db.execute("""SELECT 1 FROM reserved_hours a JOIN reserved_hours b
        ON a.station=b.station AND a.day=b.day AND a.id<b.id
        AND a.first_hour<b.last_hour AND b.first_hour<a.last_hour LIMIT 1""").fetchone()
    ):
        raise ValueError("Overlapping reservations require review")
    db.execute("PRAGMA user_version=3")


def install_visits(db, now):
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
