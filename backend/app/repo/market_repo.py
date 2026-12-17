"""SQLite repository layer for users, sessions, stations, schedules, bookings, and notifications."""

from contextlib import contextmanager
from datetime import date, datetime, timedelta
from pathlib import Path
import sqlite3

from fastapi import HTTPException

from ..core.clock import Clock
from ..core.config import DEMO_HOST_NAME, SEED
from ..core.security import hash_password, new_session_token
from ..services.booking_rules import overlaps, slot_instants

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
 id INTEGER PRIMARY KEY,
 name TEXT UNIQUE COLLATE NOCASE,
 salt BLOB,
 digest BLOB,
 is_system INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS sessions(
 token TEXT PRIMARY KEY,
 uid INTEGER REFERENCES users,
 expires INTEGER
);
CREATE TABLE IF NOT EXISTS stations(
 id INTEGER PRIMARY KEY,
 owner INTEGER REFERENCES users,
 title TEXT,
 area INTEGER,
 plug TEXT,
 kw REAL,
 price INTEGER,
 kind TEXT,
 opens INTEGER,
 closes INTEGER,
 enabled INTEGER DEFAULT 1,
 instant INTEGER DEFAULT 0,
 buffer_minutes INTEGER DEFAULT 0,
 archived INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS station_schedules(
 station_id INTEGER NOT NULL REFERENCES stations(id) ON DELETE CASCADE,
 weekday INTEGER NOT NULL,
 opens INTEGER NOT NULL,
 closes INTEGER NOT NULL,
 closed INTEGER NOT NULL DEFAULT 0,
 overridden INTEGER NOT NULL DEFAULT 0,
 PRIMARY KEY(station_id, weekday)
);
CREATE TABLE IF NOT EXISTS station_blackouts(
 station_id INTEGER NOT NULL REFERENCES stations(id) ON DELETE CASCADE,
 day TEXT NOT NULL,
 PRIMARY KEY(station_id, day)
);
CREATE TABLE IF NOT EXISTS bookings(
 id INTEGER PRIMARY KEY,
 driver INTEGER REFERENCES users,
 station INTEGER REFERENCES stations,
 day TEXT,
 start INTEGER,
 end INTEGER,
 amount INTEGER,
 status TEXT,
 snap_title TEXT,
 snap_area INTEGER,
 snap_plug TEXT,
 snap_kw REAL,
 snap_price INTEGER
);
CREATE UNIQUE INDEX IF NOT EXISTS one_request
 ON bookings(driver, station, day, start)
 WHERE status IN ('Requested', 'Confirmed');
CREATE TABLE IF NOT EXISTS notifications(
 id INTEGER PRIMARY KEY,
 user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 booking_id INTEGER REFERENCES bookings(id) ON DELETE CASCADE,
 message TEXT NOT NULL,
 created_at TEXT NOT NULL,
 read_at TEXT
);
"""


def _ensure_column_migrations(db: sqlite3.Connection) -> None:
    """Safely upgrade existing Phase 1 SQLite databases with new columns."""
    user_cols = {
        row["name"] for row in db.execute("PRAGMA table_info(users)").fetchall()
    }
    if "is_system" not in user_cols:
        db.execute("ALTER TABLE users ADD COLUMN is_system INTEGER NOT NULL DEFAULT 0")

    station_cols = {
        row["name"] for row in db.execute("PRAGMA table_info(stations)").fetchall()
    }
    for col, ddl in {
        "instant": "ALTER TABLE stations ADD COLUMN instant INTEGER DEFAULT 0",
        "buffer_minutes": "ALTER TABLE stations ADD COLUMN buffer_minutes INTEGER DEFAULT 0",
        "archived": "ALTER TABLE stations ADD COLUMN archived INTEGER DEFAULT 0",
    }.items():
        if col not in station_cols:
            db.execute(ddl)

    sched_cols = {
        row["name"]
        for row in db.execute("PRAGMA table_info(station_schedules)").fetchall()
    }
    if "overridden" not in sched_cols:
        db.execute(
            "ALTER TABLE station_schedules ADD COLUMN overridden INTEGER NOT NULL DEFAULT 0"
        )
        # Preserve ambiguous legacy overrides where hours already differ from station defaults.
        db.execute(
            """UPDATE station_schedules
               SET overridden = 1
               WHERE EXISTS (
                 SELECT 1 FROM stations s
                 WHERE s.id = station_schedules.station_id
                   AND (
                     station_schedules.closed = 1
                     OR station_schedules.opens != s.opens
                     OR station_schedules.closes != s.closes
                   )
               )"""
        )

    booking_cols = {
        row["name"] for row in db.execute("PRAGMA table_info(bookings)").fetchall()
    }
    for col, ddl in {
        "snap_title": "ALTER TABLE bookings ADD COLUMN snap_title TEXT",
        "snap_area": "ALTER TABLE bookings ADD COLUMN snap_area INTEGER",
        "snap_plug": "ALTER TABLE bookings ADD COLUMN snap_plug TEXT",
        "snap_kw": "ALTER TABLE bookings ADD COLUMN snap_kw REAL",
        "snap_price": "ALTER TABLE bookings ADD COLUMN snap_price INTEGER",
    }.items():
        if col not in booking_cols:
            db.execute(ddl)


def _ensure_demo_host_and_seed(db: sqlite3.Connection) -> None:
    """Seed the system demo_host account (G1), the 8 Pune fixtures, and default weekly schedules.

    0D: If a non-system user already registered the name `demo_host` in a legacy DB,
    do not transfer ownership of seeded homes to that unrelated account.
    """
    existing = db.execute(
        "SELECT id, is_system FROM users WHERE name=?", (DEMO_HOST_NAME,)
    ).fetchone()
    if existing is None:
        salt, digest = hash_password(new_session_token())
        demo_uid: int | None = db.execute(
            "INSERT INTO users(name, salt, digest, is_system) VALUES(?, ?, ?, 1)",
            (DEMO_HOST_NAME, salt, digest),
        ).lastrowid
    elif existing["is_system"]:
        demo_uid = existing["id"]
    else:
        demo_uid = None

    for idx, row in enumerate(SEED, 1):
        title, area, plug, kw, price, kind, opens, closes = row
        owner = demo_uid if kind == "Home" else None
        instant = 1 if kind == "Home" else 0
        db.execute(
            """INSERT OR IGNORE INTO stations
               (id, owner, title, area, plug, kw, price, kind, opens, closes, instant)
               VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (idx, owner, title, area, plug, kw, price, kind, opens, closes, instant),
        )
        if kind == "Home":
            if demo_uid is not None:
                db.execute(
                    """UPDATE stations
                       SET owner = COALESCE(owner, ?), instant = 1
                       WHERE id = ? AND kind = 'Home' AND (owner IS NULL OR owner = ?)""",
                    (demo_uid, idx, demo_uid),
                )
            else:
                db.execute(
                    """UPDATE stations
                       SET instant = 1
                       WHERE id = ? AND kind = 'Home' AND owner IS NULL""",
                    (idx,),
                )

    stations = db.execute("SELECT id, opens, closes FROM stations").fetchall()
    for st in stations:
        for wd in range(7):
            db.execute(
                """INSERT OR IGNORE INTO station_schedules
                   (station_id, weekday, opens, closes, closed, overridden)
                   VALUES(?, ?, ?, ?, 0, 0)""",
                (st["id"], wd, st["opens"], st["closes"]),
            )


class MarketRepo:
    """Encapsulates SQLite connection management and data access."""

    def __init__(self, db_path: Path | str):
        self.db_path = Path(db_path)

    @contextmanager
    def connect(self, write: bool = False):
        db = sqlite3.connect(self.db_path, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            with db:
                db.execute("PRAGMA foreign_keys=ON")
                db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
                yield db
        finally:
            db.close()

    @contextmanager
    def connect_with_expiry(self, clock: Clock):
        """Acquire write lock, read clock, expire due bookings, and isolate route writes in a savepoint."""
        db = sqlite3.connect(self.db_path, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("BEGIN IMMEDIATE")
            now = clock()
            self.expire_due(db, now)
            db.execute("SAVEPOINT yaaniq_op")
            try:
                yield db, now
            except HTTPException:
                db.execute("ROLLBACK TO SAVEPOINT yaaniq_op")
                db.execute("RELEASE SAVEPOINT yaaniq_op")
                db.commit()
                raise
            except Exception:
                db.rollback()
                raise
            else:
                db.execute("RELEASE SAVEPOINT yaaniq_op")
                db.commit()
        finally:
            db.close()

    def init_schema(self) -> None:
        with self.connect(write=True) as db:
            db.executescript(SCHEMA)
            _ensure_column_migrations(db)
            _ensure_demo_host_and_seed(db)

    def get_session_user_id(
        self, db: sqlite3.Connection, token_digest: str | None, now: datetime
    ) -> int | None:
        if not token_digest:
            return None
        row = db.execute(
            "SELECT uid FROM sessions WHERE token=? AND expires>?",
            (token_digest, now.timestamp()),
        ).fetchone()
        return row["uid"] if row else None

    def expire_due(self, db: sqlite3.Connection, now: datetime) -> int:
        """Expire due Requested (start <= now) and Confirmed (end <= now) bookings."""
        today_iso = now.date().isoformat()
        candidates = db.execute(
            """SELECT b.id, b.driver, b.station, b.day, b.start, b.end, b.status,
                      COALESCE(b.snap_title, s.title) AS title, s.owner
               FROM bookings b
               JOIN stations s ON b.station = s.id
               WHERE b.status IN ('Requested', 'Confirmed') AND b.day <= ?""",
            (today_iso,),
        ).fetchall()
        expired_count = 0
        now_iso = now.isoformat()
        for row in candidates:
            start_dt, end_dt = slot_instants(row["day"], row["start"], row["end"])
            if row["status"] == "Requested" and now >= start_dt:
                reason = "start time passed without approval"
            elif row["status"] == "Confirmed" and now >= end_dt:
                reason = "scheduled window ended without activation"
            else:
                continue
            db.execute("UPDATE bookings SET status='Expired' WHERE id=?", (row["id"],))
            expired_count += 1
            msg = (
                f"Booking #{row['id']} at {row['title']} "
                f"({row['day']} {row['start']:02d}:00–{row['end']:02d}:00 IST) expired ({reason})."
            )
            self.add_notification(db, row["driver"], msg, now_iso, booking_id=row["id"])
            if row["owner"] is not None and row["owner"] != row["driver"]:
                self.add_notification(
                    db, row["owner"], msg, now_iso, booking_id=row["id"]
                )
        return expired_count

    def get_station_day_window(
        self, db: sqlite3.Connection, station: sqlite3.Row, chosen_date: date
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

    def find_confirmed_conflict(
        self,
        db: sqlite3.Connection,
        station_id: int,
        day: str,
        start: int,
        end: int,
        buffer_minutes: int,
        *,
        exclude_booking_id: int | None = None,
    ) -> bool:
        """Check whether [day, start..end) collides with any Confirmed booking across neighboring days."""
        chosen = date.fromisoformat(day)
        days = (
            (chosen - timedelta(days=1)).isoformat(),
            day,
            (chosen + timedelta(days=1)).isoformat(),
        )
        rows = db.execute(
            """SELECT id, day, start, end FROM bookings
               WHERE station=? AND day IN (?, ?, ?) AND status='Confirmed'""",
            (station_id, *days),
        ).fetchall()
        return any(
            row["id"] != exclude_booking_id
            and overlaps(
                row["start"],
                row["end"],
                start,
                end,
                buffer_minutes=buffer_minutes,
                a_day=row["day"],
                b_day=day,
            )
            for row in rows
        )

    def list_neighbor_requests(
        self,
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
            """SELECT id, driver, day, start, end FROM bookings
               WHERE station=? AND day IN (?, ?, ?) AND status='Requested' AND id!=?""",
            (station_id, *days, exclude_booking_id),
        ).fetchall()

    def add_notification(
        self,
        db: sqlite3.Connection,
        user_id: int,
        message: str,
        created_at: str,
        booking_id: int | None = None,
    ) -> None:
        db.execute(
            """INSERT INTO notifications(user_id, booking_id, message, created_at)
               VALUES(?, ?, ?, ?)""",
            (user_id, booking_id, message, created_at),
        )
