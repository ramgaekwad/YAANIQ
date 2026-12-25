"""Opt-in PostgreSQL repository for an imported marketplace schema."""

from contextlib import contextmanager
import re

from fastapi import HTTPException
import psycopg
from psycopg.rows import dict_row

from ...core.clock import read_clock
from .. import lifecycle
from ..market_repo import MarketRepo
from ..migrations import micros
from .import_v4 import import_script, read_snapshot


def prepare_trial(dsn, schema, source):
    """Create an isolated runtime from a read-only SQLite v4 through v7 snapshot."""
    with psycopg.connect(dsn, autocommit=True) as conn:
        for stmt in import_script(read_snapshot(source), schema, runtime=True):
            conn.execute(stmt)
    return PostgresRepo(dsn, schema)


class Row(dict):
    def __getitem__(self, key):
        if isinstance(key, int):
            return tuple(self.values())[key]
        return super().__getitem__(key)


def rows(cursor):
    make = dict_row(cursor)
    return lambda values: Row(make(values))


class Connection:
    calendar = "calendar"

    def __init__(self, conn):
        self.conn = conn
        self.scope = []

    def execute(self, statement, params=()):
        # Shared repository statements use positional qmark parameters.
        return self.conn.execute(statement.replace("?", "%s"), params)

    def inventory(self, station):
        return self.inventories([station]).get(station, [])

    def inventories(self, stations):
        sites = {}
        for row in self.execute(
            """SELECT u.station,u.unit_id,u.buffer_minutes,c.connector_id,c.plug,c.kw
            FROM units u JOIN connectors c USING(unit_id)
            WHERE u.station=ANY(?::bigint[]) ORDER BY u.station,u.unit_id,c.connector_id""",
            (stations,),
        ):
            units = sites.setdefault(row["station"], [])
            if not units or units[-1]["unit_id"] != row["unit_id"]:
                units.append(
                    dict(
                        unit_id=row["unit_id"],
                        buffer_minutes=row["buffer_minutes"],
                        connectors=[],
                    )
                )
            units[-1]["connectors"].append(
                {k: row[k] for k in ("connector_id", "plug", "kw")}
            )
        return sites

    def discovery_occupancy(self, stations, now):
        # An unused confirmation past its end would expire during a write.
        # Do not count it as a completed visit with a turnaround buffer.
        busy = {}
        for row in self.execute(
            """SELECT b.unit_id,b.starts_at,b.ends_at,b.status,c.ended_at,u.buffer_minutes
            FROM bookings b JOIN units u USING(unit_id)
            LEFT JOIN charging_sessions c ON c.booking_id=b.id
            WHERE b.station=ANY(?::bigint[]) AND (b.status='Active'
             OR (b.status='Confirmed' AND b.ends_at>?)
             OR (b.status IN ('Completed','Interrupted')
                 AND (b.ends_at>? - interval '30 minutes' OR c.ended_at>?)))""",
            (stations, now, now, micros(now) - 30 * 60 * 1_000_000),
        ):
            interval = lifecycle.busy_interval(
                row["starts_at"],
                row["ends_at"],
                row["status"],
                row["ended_at"],
                row["buffer_minutes"],
                now,
            )
            if interval:
                busy.setdefault(row["unit_id"], []).append(interval)
        return busy

    def lock(self, booking, station, unit):
        query = "SELECT unit_id FROM units"
        args = ()
        if booking is not None:
            query += " WHERE unit_id=(SELECT unit_id FROM bookings WHERE id=?)"
            args = (booking,)
        elif station is not None:
            if unit is None:
                # Freeze station-wide changes before enumerating the units. A
                # concurrent layout replacement must not escape a listing hold.
                self.execute(
                    "SELECT id FROM stations WHERE id=? FOR NO KEY UPDATE", (station,)
                )
            query += " WHERE station=?"
            args = (station,)
            if unit is not None:
                query += " AND unit_id=?"
                args += (unit,)
        else:
            # Global reconciliation needs only units with live bookings.
            query += """ WHERE unit_id IN (SELECT unit_id FROM bookings
                         WHERE status IN ('Requested','Confirmed','Active'))"""
        self.scope = [
            r[0] for r in self.execute(query + " ORDER BY unit_id FOR UPDATE", args)
        ]
        if booking is not None:
            # Cross-unit issue and guess limits apply per account.
            self.execute(
                """SELECT id FROM users WHERE id IN (
                SELECT driver FROM bookings WHERE id=? UNION
                SELECT s.owner FROM bookings b JOIN stations s ON s.id=b.station WHERE b.id=?
            ) ORDER BY id FOR NO KEY UPDATE""",
                (booking, booking),
            ).fetchall()


class PostgresRepo(MarketRepo):
    def __init__(self, dsn, schema):
        if not re.fullmatch(r"trial_[a-z0-9]{1,40}", schema):
            raise ValueError("Expected an isolated assessment schema")
        self.dsn, self.schema = dsn, schema

    @contextmanager
    def connect(self, write=False):
        with psycopg.connect(
            self.dsn,
            row_factory=rows,
            options=f"-c search_path={self.schema},public -c lock_timeout=10000",
        ) as conn:
            yield Connection(conn)

    def init_schema(self, clock):
        with self.connect() as db:
            if db.execute("SELECT version FROM schema_version").fetchone()[0] != 7:
                raise RuntimeError("Expected marketplace schema v7")

    @contextmanager
    def discovery_snapshot(self, clock):
        # Read one consistent view across candidate, connector and visit queries.
        # The reservation path locks and checks availability again before writing.
        with self.connect() as db:
            db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            yield db, read_clock(clock)

    @contextmanager
    def connect_with_expiry(self, clock, *, booking=None, station=None, unit=None):
        rejected = None
        try:
            with self.connect() as db:
                db.lock(booking, station, unit)
                now = read_clock(clock)
                stamp = micros(now)
                db.execute(
                    """UPDATE arrival_codes SET invalidated_at=?, invalidation_reason='expired'
                    WHERE expires_at<=? AND consumed_at IS NULL AND invalidated_at IS NULL
                    AND booking_id IN (SELECT id FROM bookings WHERE unit_id=ANY(?::uuid[]))""",
                    (stamp, stamp, db.scope),
                )
                self.expire_due(db, now)
                lifecycle.reconcile_occupancy(db, now)
                try:
                    with db.conn.transaction():
                        yield db, now
                except HTTPException as exc:
                    rejected = exc
                except (
                    psycopg.errors.ExclusionViolation,
                    psycopg.errors.UniqueViolation,
                ):
                    rejected = HTTPException(409, "state_changed")
        except psycopg.errors.LockNotAvailable:
            raise HTTPException(503, "temporarily_unavailable") from None
        if rejected:
            raise rejected
