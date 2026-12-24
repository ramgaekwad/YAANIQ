"""Read a disposable v4 snapshot and project its rows into the assessment schema."""

from contextlib import closing
from pathlib import Path
import sqlite3
from uuid import NAMESPACE_URL, uuid5

from ..migrations import validate_schema
from ...services.booking_rules import slot_instants

TABLES = (
    "users",
    "sessions",
    "stations",
    "station_schedules",
    "station_blackouts",
    "bookings",
    "booking_events",
    "notifications",
    "charging_sessions",
    "session_history",
    "operation_receipts",
    "arrival_codes",
    "visit_receipts",
)


def legacy_id(station, kind):
    return str(uuid5(NAMESPACE_URL, f"yaaniq:sqlite-v4:{station}:{kind}"))


def read_snapshot(path: Path):
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")
        if db.execute("PRAGMA user_version").fetchone()[0] != 4:
            raise ValueError("Expected SQLite v4")
        validate_schema(db)
        rows = {
            table: [dict(r) for r in db.execute(f"SELECT * FROM {table}")]
            for table in TABLES
        }

    units, connectors = [], []
    for site in rows["stations"]:
        station = site["id"]
        unit = legacy_id(station, "unit")
        units.append(
            dict(
                unit_id=unit, station=station, buffer_minutes=site.pop("buffer_minutes")
            )
        )
        connectors.append(
            dict(
                connector_id=legacy_id(station, "connector"),
                unit_id=unit,
                plug=site.pop("plug"),
                kw=site.pop("kw"),
            )
        )
    for b in rows["bookings"]:
        start, end = slot_instants(b.pop("day"), b.pop("start_hour"), b.pop("end_hour"))
        b.update(
            starts_at=start.isoformat(),
            ends_at=end.isoformat(),
            unit_id=legacy_id(b["station"], "unit"),
            connector_id=legacy_id(b["station"], "connector"),
        )
    for session in rows["charging_sessions"]:
        session["unit_id"] = legacy_id(session["station_id"], "unit")
    result = {}
    for table, records in rows.items():
        result[table] = records
        if table == "stations":
            result.update(units=units, connectors=connectors)
    return result


def import_script(rows, schema, *, runtime=False):
    """Build a single-use psql transaction for a new disposable schema."""
    from base64 import b64encode
    import json
    import re

    if not re.fullmatch(r"trial_[a-z0-9]{1,40}", schema):
        raise ValueError("Invalid assessment schema")
    yield "BEGIN;"
    yield f"CREATE SCHEMA {schema};"
    yield f"SET LOCAL search_path TO {schema}, public;"
    yield Path(__file__).with_name("0001_units.sql").read_text()
    for table, records in rows.items():
        if table not in (*TABLES, "units", "connectors"):
            raise ValueError("Unexpected table")
        if records:
            payload = json.dumps(records, default=lambda blob: "\\x" + blob.hex())
            encoded = b64encode(payload.encode()).decode()
            yield (
                f"INSERT INTO {table} SELECT * FROM jsonb_populate_recordset(NULL::{table},"
                f"convert_from(decode('{encoded}','base64'),'UTF8')::jsonb);"
            )
    if runtime:
        yield Path(__file__).with_name("0002_runtime.sql").read_text()
        from ...core.config import DEMO_POINTS

        yield Path(__file__).with_name("0003_discovery.sql").read_text()
        for area, (lat, lon) in enumerate(DEMO_POINTS):
            yield f"INSERT INTO demo_areas VALUES ({area},ST_SetSRID(ST_MakePoint({lon},{lat}),4326)::geography);"
        yield "UPDATE stations SET area=area;"
        yield Path(__file__).with_name("0004_integrity.sql").read_text()
    yield "COMMIT;"
