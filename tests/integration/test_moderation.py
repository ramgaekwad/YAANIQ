"""T12 uses the same HTTP contract on both stores and a fixed IST clock."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
import json
from pathlib import Path
import sqlite3
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from backend.app.factory import create_market_app
from backend.app.repo import deliveries, migrations
from backend.app.repo.market_repo import MarketRepo
from backend.app.repo.moderation import provision
from backend.app.repo.postgres.import_v4 import read_snapshot
from backend.market import IST


EXAMPLE = json.loads(
    (Path(__file__).parents[2] / "docs/phase4_examples.json").read_text()
)
NOW = datetime(2026, 12, 24, 9, tzinfo=IST)
REPORT = EXAMPLE["report"]
CASES = "/api/operations/cases"


@pytest.fixture
def accounts(tmp_path, trial_repo):
    repo = trial_repo or MarketRepo(tmp_path / "reports.db")
    with TestClient(
        create_market_app(repo=repo, clock=lambda: NOW, delivery_worker=False)
    ) as c:
        actors = {}
        for name in EXAMPLE["actors"]:
            c.post(
                "/api/account/register",
                json={"name": name, "password": "fictional", "role": "support"},
            ).raise_for_status()
            actors[name] = {"Cookie": "yaaniq_session=" + c.cookies["yaaniq_session"]}
            c.cookies.clear()
        with repo.connect(write=True) as db:
            for role in ("support", "reviewer"):
                assert provision(db, NOW, role, role, True) == EXAMPLE["actors"][role]
            with pytest.raises(ValueError):
                provision(db, NOW, "demo_host", "support", True)
        station = c.post(
            "/api/stations",
            headers=actors["host"],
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
        for booking in EXAMPLE["bookings"]:
            r = c.post(
                "/api/bookings",
                headers=actors["driver"],
                json=dict(
                    station=station, day="2026-12-24", start=booking["start"], hours=2
                ),
            )
            assert r.json()["id"] == booking["id"]
        c.post("/api/bookings/1/accept", headers=actors["host"]).raise_for_status()
        yield c, repo, actors


def send(c, actor, path=REPORT["path"], body=REPORT["body"], key=None):
    return c.post(
        path, headers=actor | {"Idempotency-Key": key or str(uuid4())}, json=body
    )


def test_report_privacy_retry_and_resolution(accounts):
    c, repo, a = accounts
    driver, host, support, reviewer, other = [
        a[k] for k in ("driver", "host", "support", "reviewer", "unrelated")
    ]
    assert send(c, {}).status_code == 401
    assert (
        c.post(REPORT["path"], headers=driver, json=REPORT["body"]).status_code == 422
    )
    assert send(c, driver | {"Origin": "https://foreign.invalid"}).status_code == 403
    assert (
        send(
            c, driver, body=dict(category="wrong_connector", evidence="private")
        ).status_code
        == 422
    )
    for actor in (host, other, support):
        assert send(c, actor).status_code == 404
    key = REPORT["key"]
    reported = send(c, driver, key=key)
    assert reported.headers["cache-control"] == "no-store"
    ref = reported.json()["id"]
    assert reported.json() == dict(REPORT["receipt"], id=ref)
    assert send(c, driver, key=key).json() == reported.json() == send(c, driver).json()
    assert (
        send(c, driver, body={"category": "inaccurate_hours"}, key=key).status_code
        == 409
    )
    status = "/api/reports/" + ref
    detail = CASES + "/" + ref
    actions = detail + "/actions"
    for actor in (other, host, support, reviewer):
        assert c.get(status, headers=actor).status_code == 404
        assert ref not in c.get("/api/market", headers=actor).text
    for actor in (other, host, driver):
        assert c.get(CASES, headers=actor).status_code == 403
    assert c.get(CASES, headers=reviewer).json() == {"items": []}
    assert c.get(CASES, headers=support).json()["items"] == [
        dict(EXAMPLE["queue_item"], id=ref)
    ]
    assert c.get(detail, headers=reviewer).status_code == 404
    with repo.connect(write=True) as db:
        provision(db, NOW, "host", "support", True)
        provision(db, NOW, "driver", "reviewer", True)
    assert c.get(CASES, headers=host).json()["items"] == []
    assert (
        send(c, support, actions, dict(EXAMPLE["assign"], reviewer=3)).status_code
        == 409
    )
    assert send(c, host, actions, EXAMPLE["assign"]).status_code == 404
    assign_key = str(uuid4())
    assert (
        send(c, support, actions, EXAMPLE["assign"], assign_key).json()["status"]
        == "In review"
    )
    assert send(c, support, actions, EXAMPLE["assign"]).status_code == 409
    assert send(c, support, actions, EXAMPLE["dismiss"]).status_code == 403
    assert c.get(detail, headers=reviewer).json()["allowed_action"] == "dismiss"
    with repo.connect(write=True) as db:
        provision(db, NOW, "support", "support", False)
    assert send(c, support, actions, EXAMPLE["assign"], assign_key).status_code == 403
    assert c.get(detail, headers=support).status_code == 403
    with ThreadPoolExecutor(2) as pool:
        statuses = list(
            pool.map(
                lambda _: send(c, reviewer, actions, EXAMPLE["dismiss"]).status_code,
                range(2),
            )
        )
    assert sorted(statuses) == [200, 409]
    assert c.get(status, headers=driver).json() == dict(
        REPORT["receipt"], id=ref, status="Closed", outcome="insufficient_information"
    )
    assert send(c, driver, key=key).json()["id"] == ref
    market = c.get("/api/market", headers=driver).json()
    assert [b["status"] for b in reversed(market["bookings"])] == [
        "Confirmed",
        "Requested",
    ]
    assert market["bookings"][-1]["reports"] == [c.get(status, headers=driver).json()]
    with repo.connect() as db:
        assert (
            db.execute(
                "SELECT COUNT(*) FROM moderation_events WHERE case_id=?", (ref,)
            ).fetchone()[0]
            == 3
        )


def test_simultaneous_reports(accounts):
    c, repo, a = accounts
    with ThreadPoolExecutor(4) as pool:
        references = list(
            pool.map(lambda _: send(c, a["driver"]).json()["id"], range(4))
        )
    assert len(set(references)) == 1


def test_revoked_reviewer_requeues_work(accounts):
    c, repo, a = accounts
    ref = send(c, a["driver"]).json()["id"]
    detail = CASES + "/" + ref
    send(c, a["support"], detail + "/actions", EXAMPLE["assign"]).raise_for_status()
    with repo.connect(write=True) as db:
        provision(db, NOW, "reviewer", "reviewer", False)
    assert c.get(detail, headers=a["reviewer"]).status_code == 403
    result = c.get(detail, headers=a["support"]).json()
    assert result["allowed_action"] == "assign"
    assert result["version"] == 3
    assert [row["status"] for row in result["history"]] == ["Open", "In review", "Open"]


def test_immutable_history_and_sqlite_recovery(accounts, tmp_path):
    c, repo, a = accounts
    if not hasattr(repo, "db_path"):
        import psycopg

        send(c, a["driver"]).raise_for_status()
        # Include the referencing table so PostgreSQL reaches the immutable-history trigger.
        for sql in (
            "DELETE FROM moderation_events",
            "TRUNCATE moderation_deliveries, moderation_events",
        ):
            with (
                pytest.raises(psycopg.errors.CheckViolation),
                repo.connect(write=True) as db,
            ):
                db.execute(sql)
        return
    with repo.connect(write=True) as db:
        db.execute("""INSERT INTO booking_events(booking_id,kind,actor_type,user_id,occurred_at,dedupe_key)
        VALUES(1,'host_absent','driver',3,1234567,'legacy')""")
        for table in (
            "station_photos",
            *reversed(migrations.REVIEW_TABLES),
            "moderation_deliveries",
            "listing_holds",
            "listing_revisions",
            "moderation_receipts",
            "moderation_events",
            "report_cases",
            "staff_grants",
        ):
            db.execute(f"DROP TABLE {table}")
        db.execute("PRAGMA user_version=4")
    assert "report_cases" not in read_snapshot(repo.db_path)
    repo.init_schema(lambda: NOW)
    repo.init_schema(lambda: NOW)
    rows = read_snapshot(repo.db_path)
    assert len(rows["report_cases"]) == len(rows["moderation_events"]) == 1
    assert rows["report_cases"][0]["category"] == "host_absent"
    assert (
        rows["notifications"]
        == read_snapshot(next(tmp_path.glob("*.bak")))["notifications"]
    )
    for sql in (
        "DELETE FROM moderation_events",
        "UPDATE moderation_events SET reason='other'",
    ):
        with pytest.raises(sqlite3.IntegrityError), repo.connect(write=True) as db:
            db.execute(sql)


def assigned(accounts, category="wrong_connector"):
    c, _, a = accounts
    reference = send(c, a["driver"], body={"category": category}).json()["id"]
    path = f"{CASES}/{reference}"
    send(c, a["support"], path + "/actions", EXAMPLE["assign"]).raise_for_status()
    detail = c.get(path, headers=a["reviewer"]).json()
    command = {
        "version": detail["version"],
        "revision": detail["revision"],
        "action": "suspend",
        "reason": detail["suspend_reason"],
    }
    return path, command


def visible(c):
    market = c.get("/api/market").json()
    discovery = c.get("/api/discovery").json()
    return (
        any(s["id"] == 9 for s in market["stations"]),
        any(s["station"] == 9 for s in discovery["items"]),
    )


def reserve(c, actor):
    return c.post(
        "/api/bookings",
        headers=actor,
        json={"station": 9, "day": "2026-12-24", "start": 16, "hours": 1},
    )


def test_hold_and_correction(accounts):
    c, repo, a = accounts
    host, reviewer = a["host"], a["reviewer"]
    path, command = assigned(accounts)
    actions = path + "/actions"
    assert visible(c) == (True, True)
    for role in ["host", "support", "driver"]:
        assert send(c, a[role], actions, command).status_code == 403
    key = str(uuid4())
    for _ in range(2):
        assert send(c, reviewer, actions, command, key).json()["status"] == "Suspended"
    assert visible(c) == (False, False)
    assert all(b["station"] != 9 for b in c.get("/api/market").json()["busy"])
    market = c.get("/api/market", headers=a["driver"]).json()
    assert [b["status"] for b in reversed(market["bookings"])] == EXAMPLE["hold"][
        "after"
    ]
    assert reserve(c, a["driver"]).status_code == 409
    assert c.post("/api/bookings/2/accept", headers=host).status_code == 409
    c.post("/api/stations/9/resume", headers=host).raise_for_status()
    assert visible(c) == (False, False)
    hold = next(
        s for s in c.get("/api/market", headers=host).json()["stations"] if s["mine"]
    )["holds"][0]
    assert "reporter" not in hold
    correction = f"/api/stations/9/holds/{hold['id']}/corrections"
    body = dict(action="submit_correction", version=3, revision=0)
    assert send(c, host, correction, body).status_code == 409
    assert (
        c.patch("/api/stations/9", headers=host, json={"plug": "CCS2"}).status_code
        == 409
    )
    c.post("/api/bookings/1/cancel", headers=a["driver"]).raise_for_status()
    c.patch("/api/stations/9", headers=host, json={"plug": "CCS2"}).raise_for_status()
    assert visible(c) == (False, False)
    body.update(revision=1)
    assert send(c, a["driver"], correction, body).status_code == 404
    submit_key = str(uuid4())
    for _ in range(2):
        send(c, host, correction, body, submit_key).raise_for_status()
    restore = dict(action="restore", reason="corrected", version=4, revision=1)
    c.patch("/api/stations/9", headers=host, json={"price": 75}).raise_for_status()
    assert send(c, reviewer, actions, restore).status_code == 409
    assert send(c, reviewer, actions, dict(restore, revision=2)).status_code == 409
    send(c, host, correction, dict(body, version=4, revision=2)).raise_for_status()
    c.post("/api/stations/9/pause", headers=host).raise_for_status()
    send(c, reviewer, actions, dict(restore, version=5, revision=2)).raise_for_status()
    assert visible(c) == (False, False)
    c.post("/api/stations/9/resume", headers=host).raise_for_status()
    assert visible(c) == (True, True)
    reserve(c, a["driver"]).raise_for_status()
    assert deliveries.drain(repo, lambda: NOW) == 4
    assert deliveries.drain(repo, lambda: NOW) == 0
    for role in ("driver", "host"):
        notes = c.get("/api/notifications", headers=a[role]).json()["notifications"]
        decisions = [n for n in notes if n["booking_id"] is None]
        assert len(decisions) == 2
        assert "lifted" in decisions[0]["message"]
        assert "suspended" in decisions[1]["message"]
        assert all(hold["id"] not in n["message"] for n in decisions)
        c.post("/api/notifications/read-all", headers=a[role]).raise_for_status()
        assert all(
            n["read_at"]
            for n in c.get("/api/notifications", headers=a[role]).json()[
                "notifications"
            ]
        )


def test_competing_hold_booking_and_acceptance(accounts):
    c, repo, a = accounts
    path, command = assigned(accounts)
    with ThreadPoolExecutor(3) as pool:
        hold = pool.submit(send, c, a["reviewer"], path + "/actions", command)
        reservation = pool.submit(reserve, c, a["unrelated"])
        accept = pool.submit(c.post, "/api/bookings/2/accept", headers=a["host"])
        hold.result().raise_for_status()
        assert reservation.result().status_code in (201, 409)
        assert accept.result().status_code in (200, 409)
    with repo.connect() as db:
        assert not db.execute(
            "SELECT id FROM bookings WHERE station=9 AND status='Requested'"
        ).fetchall()
        row = db.execute("SELECT status FROM bookings WHERE id=2").fetchone()
        assert row[0] == (
            "Confirmed" if accept.result().status_code == 200 else "Declined"
        )
    assert visible(c) == (False, False)


def test_multiple_holds_and_reassignment(accounts):
    c, repo, a = accounts
    for category in ("wrong_connector", "inaccurate_hours"):
        path, cmd = assigned(accounts, category)
        send(c, a["reviewer"], path + "/actions", cmd).raise_for_status()
    with repo.connect(write=True) as db:
        provision(db, NOW, "reviewer", "reviewer", False)
        other = provision(db, NOW, "unrelated", "reviewer", True)
    assert c.get(path, headers=a["support"]).json()["allowed_action"] == "assign"
    send(
        c,
        a["support"],
        path + "/actions",
        dict(action="assign", version=4, reviewer=other),
    ).raise_for_status()
    restore = dict(action="restore", reason="mistaken_hold", version=5, revision=0)
    send(c, a["unrelated"], path + "/actions", restore).raise_for_status()
    assert visible(c) == (False, False)
    assert reserve(c, a["driver"]).status_code == 409


def test_alert_retry_recovery(accounts, monkeypatch):
    c, repo, a = accounts
    path, _ = assigned(accounts)
    send(c, a["reviewer"], path + "/actions", EXAMPLE["dismiss"]).raise_for_status()
    real = deliveries.publish

    def fail_after_insert(*args):
        real(*args)
        raise RuntimeError("fail before commit")

    with monkeypatch.context() as patch:
        patch.setattr(deliveries, "publish", fail_after_insert)
        for n in range(deliveries.MAX_ATTEMPTS):
            assert deliveries.drain(repo, lambda: NOW + timedelta(minutes=n)) == 0
    with repo.connect(write=True) as db:
        assert (
            db.execute(
                "SELECT COUNT(*) FROM notifications WHERE booking_id IS NULL"
            ).fetchone()[0]
            == 0
        )
        assert deliveries.retry_exhausted(db) == 1
    with ThreadPoolExecutor(2) as pool:
        assert (
            sum(pool.map(lambda _: deliveries.drain(repo, lambda: NOW), range(2))) == 1
        )
    assert deliveries.drain(repo, lambda: NOW) == 0


def test_upgrade_populated_v5(tmp_path):
    from backend.app.repo import migrations

    repo = MarketRepo(tmp_path / "upgrade.db")
    repo.init_schema(lambda: NOW)
    # Use the old CHECK constraints and immutable event triggers on real v5 rows.
    with repo.connect(write=True) as db:
        for table in reversed(
            migrations.CASE_TABLES
            + migrations.HOLD_TABLES
            + migrations.REVIEW_TABLES
            + ("station_photos",)
        ):
            db.execute(f"DROP TABLE {table}")
        migrations.statements(
            db, Path(migrations.__file__).with_name("0005_cases.sql").read_text()
        )
        for op in ("UPDATE", "DELETE"):
            db.execute(f"""CREATE TRIGGER protect_moderation_{op} BEFORE {op} ON moderation_events
               BEGIN SELECT RAISE(ABORT,'immutable moderation history'); END""")
        db.execute("PRAGMA user_version=5")
        db.execute("INSERT INTO users(name,is_system) VALUES('support',0)")
        db.execute("INSERT INTO staff_grants VALUES(2,'support')")
        db.execute("""INSERT INTO moderation_events(id,subject,action,reason,occurred_at)
                   VALUES('prior',2,'grant','support',123)""")
    old = read_snapshot(repo.db_path)
    repo.init_schema(lambda: NOW)
    assert read_snapshot(next(tmp_path.glob("*.bak"))) == old
    current = read_snapshot(repo.db_path)
    assert current["moderation_events"] == [
        dict(old["moderation_events"][0], listing_revision=None)
    ]
    assert current["staff_grants"] == old["staff_grants"]
    assert not current["moderation_deliveries"]


def test_failed_hold_rolls_back_across_units(accounts, monkeypatch):
    from fastapi import HTTPException
    from backend.app.repo import holds

    c, repo, a = accounts
    if not hasattr(repo, "db_path"):
        # Add another independent unit at this same listing, retaining the
        # first unit's live reservations. Both pending requests must decline.
        site = next(
            s
            for s in c.get("/api/market", headers=a["host"]).json()["stations"]
            if s["mine"]
        )
        unit = site["units"][0]
        unit.pop("unavailable")
        layout = c.put(
            "/api/stations/9/units",
            headers=a["host"],
            json={"units": [unit, dict(connectors=[dict(plug="CCS2", kw=20)])]},
        )
        layout.raise_for_status()
        new = next(u for u in layout.json()["units"] if u["unit_id"] != unit["unit_id"])
        c.post(
            "/api/bookings",
            headers=a["unrelated"],
            json=dict(
                station=9,
                unit_id=new["unit_id"],
                connector_id=new["connectors"][0]["connector_id"],
                day="2026-12-24",
                start=13,
                hours=1,
            ),
        ).raise_for_status()
    else:
        reserve(c, a["unrelated"]).raise_for_status()
    path, command = assigned(accounts)
    key = str(uuid4())

    def fail(*args):
        raise HTTPException(503, "test_failure")

    with monkeypatch.context() as patch:
        patch.setattr(holds, "enqueue", fail)
        assert (
            send(c, a["reviewer"], path + "/actions", command, key).status_code == 503
        )
    assert visible(c) == (True, True)
    with repo.connect() as db:
        assert (
            db.execute(
                "SELECT count(*) FROM bookings WHERE status='Requested'"
            ).fetchone()[0]
            == 2
        )
        assert not db.execute(
            "SELECT 1 FROM booking_events WHERE kind='suspended'"
        ).fetchone()
    send(c, a["reviewer"], path + "/actions", command, key).raise_for_status()
    with repo.connect() as db:
        assert (
            db.execute(
                "SELECT count(*) FROM bookings WHERE status='Declined'"
            ).fetchone()[0]
            == 2
        )
        assert (
            db.execute(
                "SELECT count(*) FROM booking_events WHERE kind='suspended'"
            ).fetchone()[0]
            == 2
        )


def test_hold_survives_archive_and_release(accounts):
    c, repo, a = accounts
    path, command = assigned(accounts)
    send(c, a["reviewer"], path + "/actions", command).raise_for_status()
    c.post("/api/bookings/1/cancel", headers=a["driver"]).raise_for_status()
    c.delete("/api/stations/9", headers=a["host"]).raise_for_status()
    send(
        c,
        a["reviewer"],
        path + "/actions",
        dict(action="restore", reason="mistaken_hold", version=3, revision=0),
    ).raise_for_status()
    assert visible(c) == (False, False)
    assert c.post("/api/stations/9/resume", headers=a["host"]).status_code == 404
