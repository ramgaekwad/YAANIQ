"""Opt-in assessment. Run with python -m pytest tests/postgis/rehearse.py."""

from base64 import b64encode
from contextlib import closing
from io import BytesIO
from datetime import datetime
import json
from pathlib import Path
import sqlite3
import subprocess
from uuid import uuid4

from fastapi.testclient import TestClient
from PIL import Image

from backend.app.repo.postgres.import_v4 import read_snapshot, import_script
from backend.market import IST
from backend.app.factory import create_market_app
from backend.app.repo.market_repo import MarketRepo
from backend.app.repo.moderation import provision

COMPOSE = Path(__file__).with_name("compose.yaml")


def sql(statement, *, fail=False):
    result = subprocess.run(
        [
            "docker",
            "compose",
            "-f",
            str(COMPOSE),
            "exec",
            "-T",
            "db",
            "psql",
            "-XqAt",
            "-U",
            "postgres",
            "-d",
            "yaaniq_test",
            "-v",
            "ON_ERROR_STOP=1",
        ],
        input=statement,
        capture_output=True,
        encoding="utf-8",
        timeout=45,
    )
    if fail:
        assert result.returncode == 3 and "division by zero" in result.stderr
    elif result.returncode:
        raise RuntimeError(result.stderr.splitlines()[0])
    return result.stdout.strip()


def populate(path):
    now = datetime(2026, 12, 24, 9, microsecond=250000, tzinfo=IST)
    repo = MarketRepo(path)
    with TestClient(
        create_market_app(repo=repo, clock=lambda: now, delivery_worker=False)
    ) as client:

        def send(route, **body):
            response = client.post(
                "/api/" + route, json=body, headers={"Idempotency-Key": str(uuid4())}
            )
            response.raise_for_status()
            return response.json()

        send("account/register", name="host", password="fictional")
        host = client.cookies["yaaniq_session"]
        picture = BytesIO()
        Image.new("RGB", (32, 24), "teal").save(picture, "PNG")
        station = send(
            "stations",
            photo=b64encode(picture.getvalue()).decode("ascii"),
            title="Example Home",
            area=0,
            plug="Type 2",
            kw=7.4,
            price=60,
            opens=7,
            closes=24,
        )
        client.cookies.clear()
        send("account/register", name="driver", password="fictional")
        driver = client.cookies["yaaniq_session"]
        for start in (10, 22):
            send(
                "bookings",
                station=station["id"],
                day="2026-12-24",
                start=start,
                hours=2,
            )
        client.cookies.clear()
        client.cookies.set("yaaniq_session", host)
        for key in (1, 2):
            send(f"bookings/{key}/accept")
        client.patch(
            f"/api/stations/{station['id']}", json={"price": 85}
        ).raise_for_status()
        now = now.replace(hour=10)
        client.cookies.set("yaaniq_session", driver)
        report = send("bookings/1/listing-reports", category="wrong_connector")
        arrival = send("bookings/1/code")
        client.cookies.set("yaaniq_session", host)
        send("bookings/1/start", version=arrival["version"], code=arrival["code"])
        client.cookies.clear()
        send("account/register", name="reviewer", password="fictional")
        reviewer = client.cookies["yaaniq_session"]
        client.cookies.clear()
        send("account/register", name="support", password="fictional")
        with repo.connect(write=True) as db:
            provision(db, now, "support", "support", True)
            reviewer_id = provision(db, now, "reviewer", "reviewer", True)
        case = f"operations/cases/{report['id']}"
        send(case + "/actions", action="assign", version=1, reviewer=reviewer_id)
        client.cookies.clear()
        client.cookies.set("yaaniq_session", reviewer)
        revision = client.get("/api/" + case).json()["revision"]
        send(
            case + "/actions",
            action="suspend",
            reason="connector_mismatch",
            version=2,
            revision=revision,
        )
        client.cookies.clear()
        client.cookies.set("yaaniq_session", host)
        now = now.replace(hour=11)
        send("bookings/1/complete")


def test_import_and_restore(tmp_path, monkeypatch):
    monkeypatch.setenv("YAANIQ_VISIT_KEYS", '{"test":"' + "ab" * 32 + '"}')
    source = tmp_path / "source.db"
    backup = tmp_path / "backup.db"
    populate(source)
    with (
        closing(sqlite3.connect(source)) as db,
        closing(sqlite3.connect(backup)) as saved,
    ):
        db.backup(saved)
    rows = read_snapshot(source)
    assert rows == read_snapshot(backup)
    assert len(rows["station_photos"]) == 1
    assert (
        len(rows["listing_holds"]) == 1
        and rows["listing_holds"][0]["released_at"] is None
    )
    assert len(rows["moderation_deliveries"]) == 2
    schema = "trial_" + uuid4().hex
    commands = list(import_script(rows, schema, runtime=True))
    commands.insert(len(commands) // 2, "SELECT 1/0;")
    sql("\n".join(commands), fail=True)
    assert sql(f"SELECT to_regnamespace('{schema}') IS NULL;") == "t"
    for path in (source, backup):
        target = "trial_" + uuid4().hex
        sql("\n".join(import_script(read_snapshot(path), target, runtime=True)))
        prefix = f"SET search_path TO {target},public; SET TIME ZONE 'Asia/Kolkata';"
        assert sql(prefix + "SELECT version FROM schema_version") == "8"
        # Compare every imported field, including bytea digests, event links and
        # receipts. Keep individual values out of failure output.
        queries = " UNION ALL ".join(
            f"SELECT '{table}',coalesce(jsonb_agg(t),'[]') FROM {table} t"
            for table in rows
        )
        for line in sql(prefix + queries).splitlines():
            table, payload = line.split("|", 1)
            records = json.loads(payload)
            expected = json.loads(
                json.dumps(rows[table], default=lambda b: "\\x" + b.hex())
            )
            assert len(records) == len(expected), table
            for row in expected:
                match = next(
                    (
                        i
                        for i, actual in enumerate(records)
                        if row.items() <= actual.items()
                    ),
                    None,
                )
                if match is None:
                    raise AssertionError(f"Restored data mismatch in {table}")
                records.pop(match)
        assert sql(
            prefix
            + """SELECT b.id,b.amount,b.status,s.price,b.ends_at::timestamp
            FROM bookings b JOIN stations s ON s.id=b.station ORDER BY b.id"""
        ).splitlines() == [
            "1|120|Completed|85|2026-12-24 12:00:00",
            "2|120|Confirmed|85|2026-12-25 00:00:00",
        ]
        assert (
            sql(
                prefix
                + "SELECT count(*) FROM charging_sessions WHERE outcome='Completed'"
            )
            == "1"
        )
        assert (
            sql(prefix + "SELECT count(*) FROM stations WHERE public_point IS NULL")
            == "0"
        )


def test_unit_calendar_race():
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    from backend.app.services.units import SiteDay

    fixture = Path(__file__).parents[2] / "docs/phase3_examples.json"
    site = SiteDay(**json.loads(fixture.read_text())["site"])
    a, b = site.units
    target = "trial_" + uuid4().hex
    sql("\n".join(import_script({}, target, runtime=True)))
    prefix = f"SET search_path TO {target},public;"
    sql(
        prefix
        + f"""
        INSERT INTO stations(id,price,area,plug,kw,buffer_minutes)
          VALUES ({site.station},60,0,'Type 2',7.4,0);
        DELETE FROM connectors;
        DELETE FROM units;
        INSERT INTO users(id,name,is_system) VALUES (1,'one',0),(2,'two',0),(3,'three',0);
        INSERT INTO units VALUES ('{a.unit_id}',301,0),('{b.unit_id}',301,0);
        INSERT INTO connectors VALUES
          ('{a.connectors[0].connector_id}','{a.unit_id}','Type 2',7.4),
          ('{a.connectors[1].connector_id}','{a.unit_id}','CCS2',25),
          ('{b.connectors[0].connector_id}','{b.unit_id}','Type 2',11);
    """
    )
    gate = Barrier(3, timeout=10)

    def reserve(index):
        unit = a if index < 2 else b
        connector = unit.connectors[index if index < 2 else 0]
        gate.wait()
        return sql(
            prefix
            + f"""
            BEGIN;
            DO $$ BEGIN
                PERFORM 1 FROM units WHERE unit_id='{unit.unit_id}' FOR UPDATE;
            END $$;
            INSERT INTO bookings(id,driver,station,unit_id,connector_id,starts_at,ends_at,amount,status)
            VALUES ({index + 1},{index + 1},301,'{unit.unit_id}','{connector.connector_id}',
                    '2026-12-24 10:00+05:30','2026-12-24 12:00+05:30',120,'Confirmed')
            ON CONFLICT DO NOTHING RETURNING unit_id;
            COMMIT;
        """
        )

    with ThreadPoolExecutor(3) as pool:
        first, second, other = pool.map(reserve, range(3))
    assert sorted([first, second]) == ["", str(a.unit_id)]
    assert other == str(b.unit_id)
    assert sql(prefix + "SELECT count(*) FROM bookings") == "2"


def test_trial_import_removes_old_review_evidence(tmp_path):
    source = tmp_path / "evidence.db"
    now = datetime(2026, 12, 25, 9, tzinfo=IST)
    with TestClient(
        create_market_app(source, lambda: now, delivery_worker=False)
    ) as client:
        client.post(
            "/api/account/register", json=dict(name="fictional", password="fictional")
        ).raise_for_status()
        station = client.post(
            "/api/stations",
            json=dict(
                title="Example House",
                area=0,
                plug="Type 2",
                kw=7.4,
                price=60,
                opens=7,
                closes=22,
            ),
        ).json()["id"]
        client.post(
            f"/api/stations/{station}/reviews",
            headers={"Idempotency-Key": str(uuid4())},
            json=dict(
                revision=0, permission_record="demo_permission", checklist="type2"
            ),
        ).raise_for_status()
    snapshot = read_snapshot(source)
    assert not snapshot["review_evidence"]
    schema = "trial_" + uuid4().hex
    sql("\n".join(import_script(snapshot, schema, runtime=True)))
    prefix = f"SET search_path TO {schema},public;"
    assert sql(prefix + "SELECT count(*) FROM review_evidence") == "0"
    assert sql(prefix + "SELECT status FROM listing_reviews") == "Invalidated"
    assert (
        sql(
            prefix + "SELECT count(*) FROM review_events WHERE action='restore_cleanup'"
        )
        == "1"
    )
