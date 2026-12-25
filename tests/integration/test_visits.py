"""YAANIQ-204: real HTTP routing with disposable SQLite and controlled time."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timedelta
import json
import sqlite3
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from backend.market import create_market, IST

START = datetime(2026, 12, 22, 10, tzinfo=IST)
BASE = "/api/bookings/1/"


@pytest.fixture
def visit(tmp_path, monkeypatch):
    monkeypatch.setenv("YAANIQ_VISIT_KEYS", json.dumps({"demo": "ab" * 32}))
    db = tmp_path / "visits.db"
    now = [START - timedelta(hours=1)]
    with TestClient(create_market(db, lambda: now[0])) as c:

        def account(name):
            assert (
                c.post(
                    "/api/account/register", json=dict(name=name, password="fictional")
                ).status_code
                == 200
            )
            token = c.cookies["yaaniq_session"]
            c.cookies.clear()
            return {"Cookie": "yaaniq_session=" + token}

        h, d, x = map(account, ["host", "driver", "outsider"])
        station = c.post(
            "/api/stations",
            headers=h,
            json=dict(
                title="House",
                area=0,
                plug="Type 2",
                kw=7.4,
                price=60,
                opens=7,
                closes=22,
            ),
        ).json()["id"]
        for start in (10, 12):
            r = c.post(
                "/api/bookings",
                headers=d,
                json=dict(station=station, day="2026-12-22", start=start, hours=2),
            )
            assert (
                c.post(f"/api/bookings/{r.json()['id']}/accept", headers=h).status_code
                == 200
            )
        now[0] = START
        yield c, h, d, x, now, db


def post(c, actor, op, body=None, token=None, booking=1):
    return c.post(
        f"/api/bookings/{booking}/{op}",
        headers=actor | {"Idempotency-Key": token or str(uuid4())},
        json=body if body is not None else {},
    )


def view(c, actor, key=1):
    return next(
        b["visit"]
        for b in c.get("/api/market", headers=actor).json()["bookings"]
        if b["id"] == key
    )


def issue(c, d):
    r = post(c, d, "code")
    assert r.status_code == 201, r.text
    return {k: r.json()[k] for k in ("code", "version")}


def test_visit_contract(visit, monkeypatch):
    c, h, d, x, now, path = visit
    assert c.get(BASE + "history", headers=d).json()["items"] == []
    assert c.get(BASE + "summary", headers=h).status_code == 409
    assert c.get(BASE + "history", headers=x).status_code == 403
    assert c.get(BASE + "history").status_code == 401
    assert post(c, h, "code").status_code == 403
    assert post(c, d | {"Origin": "https://foreign.invalid"}, "code").status_code == 403
    assert c.post(BASE + "code", json={}, headers=d).status_code == 422
    assert "code" in view(c, d)["allowed_actions"]
    monkeypatch.setattr("secrets.randbelow", lambda n: 12345)
    key = str(uuid4())
    response = post(c, d, "code", token=key)
    assert response.status_code == 201
    assert response.headers["cache-control"] == "no-store"
    assert response.json() == dict(
        code="012345", version=1, remaining_issues=2, expires_at="2026-12-22T04:35:00Z"
    )
    assert post(c, d, "code", token=key).json()["code"] == "code_already_issued"
    assert "remaining_issues" not in view(c, h)
    assert "start" in view(c, h)["allowed_actions"]
    data = dict(version=1, code="012345")
    assert "012345" not in c.get("/api/market", headers=d).text
    bad = post(c, h, "start", data | {"extra": "secret"})
    assert bad.status_code == 422 and "012345" not in bad.text
    assert post(c, d, "start", data).status_code == 403
    assert post(c, x, "start", data).status_code == 403
    r = post(c, h, "start", data, key)
    assert r.status_code == 201, r.text
    assert post(c, h, "start", data, key).json() == r.json()
    assert post(c, h, "start", data).status_code == 409
    assert view(c, d)["code_state"] == "consumed"
    assert post(c, d, "complete").status_code == 403
    now[0] += timedelta(minutes=30)
    summary = post(c, h, "complete", token=key)
    assert summary.status_code == 200, summary.text
    assert (
        summary.json()["estimated_inr"] == 120
        and summary.json()["measured_kwh"] is None
    )
    assert summary.json()["ended_at"] == "2026-12-22T05:00:00Z"
    now[0] += timedelta(minutes=2)
    assert (
        post(c, h, "complete", token=key).json()
        == post(c, h, "complete").json()
        == summary.json()
    )
    for actor in (d, h):
        assert c.get(BASE + "summary", headers=actor).json() == summary.json()
        assert [
            i["kind"] for i in c.get(BASE + "history", headers=actor).json()["items"]
        ] == ["started", "completed"]
    assert c.get(BASE + "summary", headers=x).status_code == 403
    with closing(sqlite3.connect(path)) as db:
        assert "012345" not in "\n".join(db.iterdump())


def test_deadlines_replacement_and_revocation(visit):
    c, h, d, _, now, path = visit
    now[0] = START - timedelta(minutes=15, seconds=1)
    assert post(c, d, "code").json()["code"] == "too_early"
    now[0] += timedelta(seconds=1)
    early = issue(c, d)
    assert post(c, h, "start", early).json()["code"] == "too_early"
    assert post(c, d, "code").headers["retry-after"] == "60"
    now[0] = START
    assert post(c, h, "start", early).status_code == 410
    second = issue(c, d)
    now[0] += timedelta(seconds=60)
    third = issue(c, d)
    assert second["code"] != third["code"]
    assert post(c, h, "start", second).status_code == 409
    assert post(c, d, "code").status_code == 429
    assert post(c, h, "start", third).status_code == 201
    now[0] = START + timedelta(hours=2)
    assert view(c, d)["overdue"]
    assert view(c, d, 2)["blocked"]
    code = post(c, d, "code", booking=2).json()
    body = {k: code[k] for k in ("code", "version")}
    assert post(c, h, "start", body, booking=2).json()["code"] == "station_blocked"
    assert view(c, d, 2)["code_state"] == "live"
    assert c.post("/api/bookings/2/cancel", headers=d).status_code == 200
    assert view(c, d, 2)["code_state"] == "revoked"


def test_failed_attempts_and_restart(visit):
    c, h, d, _, now, path = visit
    good = issue(c, d)
    bad = good | {"code": "000000" if good["code"] != "000000" else "999999"}
    token = str(uuid4())
    for _ in range(3):
        assert post(c, h, "start", bad, token).status_code == 422
    assert post(c, h, "start", good, token).json()["code"] == "key_reused"
    with TestClient(create_market(path, lambda: now[0])) as fresh:
        for _ in range(3):
            assert post(fresh, h, "start", bad).status_code == 422
        assert post(fresh, h, "start", bad).status_code == 429
        assert post(fresh, h, "start", good).status_code == 429
        assert view(fresh, d)["code_state"] == "locked"
        now[0] += timedelta(minutes=1)
        assert post(fresh, h, "start", issue(fresh, d)).status_code == 201


def test_reports_and_concurrent_start(visit):
    c, h, d, x, now, path = visit
    absent = {"kind": "host_absent"}
    assert post(c, h, "report", absent).status_code == 403
    assert post(c, d, "report", absent).json() == post(c, d, "report", absent).json()
    assert c.get(BASE + "history", headers=d).json()["items"] == []
    data = issue(c, d)
    with ThreadPoolExecutor(2) as pool:
        assert sorted(
            pool.map(lambda _: post(c, h, "start", data).status_code, range(2))
        ) == [201, 409]
    for actor in (d, h):
        report = {"kind": "interruption"}
        a = post(c, actor, "report", report)
        assert a.status_code == 200
        assert post(c, actor, "report", report).json() == a.json()
    assert "complete" in view(c, h)["allowed_actions"]
    assert len(c.get(BASE + "history", headers=h).json()["items"]) == 3
    with closing(sqlite3.connect(path)) as db:
        assert (
            db.execute("""SELECT COUNT(*) FROM report_cases c
           JOIN booking_events e ON e.id=c.source_event
           JOIN notifications n ON n.event_id=e.id
           WHERE c.reporter=e.user_id AND c.category=e.kind""").fetchone()[0]
            == 3
        )
    for actor, count in ((d, 2), (h, 1)):
        cards = c.get("/api/market", headers=actor).json()["bookings"]
        assert len(next(b for b in cards if b["id"] == 1)["reports"]) == count


def test_missing_keys_and_exact_end(visit, monkeypatch):
    c, h, d, _, now, path = visit
    monkeypatch.delenv("YAANIQ_VISIT_KEYS")
    assert post(c, d, "code").status_code == 503
    assert "code" not in view(c, d)["allowed_actions"]
    monkeypatch.setenv("YAANIQ_VISIT_KEYS", json.dumps({"second": "cd" * 32}))
    now[0] = START + timedelta(minutes=119)
    r = post(c, d, "code").json()
    assert r["expires_at"] == "2026-12-22T06:30:00Z"
    now[0] += timedelta(minutes=1)
    assert (
        post(c, h, "start", dict(version=1, code=r["code"])).json()["code"]
        == "window_closed"
    )


def test_rollback_consumption_and_issue_race(visit):
    c, h, d, _, now, path = visit
    with ThreadPoolExecutor(2) as pool:
        replies = list(pool.map(lambda _: post(c, d, "code"), range(2)))
    assert sorted(r.status_code for r in replies) == [201, 429]
    data = next(r.json() for r in replies if r.status_code == 201)
    body = dict(version=data["version"], code=data["code"])
    with closing(sqlite3.connect(path)) as db:
        db.execute(
            "CREATE TRIGGER simulate_failure BEFORE INSERT ON charging_sessions BEGIN SELECT RAISE(ABORT,'failure'); END"
        )
        assert post(c, h, "start", body).status_code == 500
        assert view(c, d)["code_state"] == "live"
        assert not db.execute("SELECT id FROM charging_sessions").fetchall()
        db.execute("DROP TRIGGER simulate_failure")
        assert post(c, h, "start", body).status_code == 201


def test_aggregate_limits_and_key_rotation(visit, monkeypatch):
    c, h, d, _, now, path = visit
    from backend.app.repo.migrations import micros

    # Simulate preceding requests by the same accounts on other visits.
    with closing(sqlite3.connect(path)) as db:
        driver, host = db.execute(
            "SELECT driver,owner FROM bookings b JOIN stations s ON b.station=s.id WHERE b.id=1"
        ).fetchone()
        for uid, op, count, status in [
            (driver, "code", 10, 201),
            (host, "start", 20, 422),
        ]:
            db.executemany(
                "INSERT INTO visit_receipts VALUES(?,?,?,2,?,NULL,?,?,?)",
                [
                    (
                        uid,
                        op,
                        str(uuid4()),
                        b"",
                        status,
                        "null",
                        micros(START) - (899000000 if op == "code" else 898000000),
                    )
                    for _ in range(count)
                ],
            )
        db.commit()
    assert "code" not in view(c, d)["allowed_actions"]
    assert post(c, d, "code").headers["retry-after"] == "1"
    now[0] += timedelta(seconds=1)
    body = issue(c, d)
    assert post(c, h, "start", body).status_code == 429
    now[0] += timedelta(seconds=1)
    monkeypatch.setenv("YAANIQ_VISIT_KEYS", json.dumps({"new": "ef" * 32}))
    assert post(c, h, "start", body).status_code == 503
    monkeypatch.setenv(
        "YAANIQ_VISIT_KEYS", json.dumps({"new": "ef" * 32, "demo": "ab" * 32})
    )
    assert post(c, h, "start", body).status_code == 201


def test_unattended_seed(visit):
    c, h, d, x, now, path = visit
    now[0] = START - timedelta(hours=1)
    key = c.post(
        "/api/bookings",
        headers=x,
        json=dict(station=1, day="2026-12-22", start=10, hours=1),
    ).json()["id"]
    now[0] = START
    assert not view(c, x, key)["eligible"]
    assert post(c, x, "code", booking=key).json()["code"] == "visit_unavailable"


def test_failed_case_audit_rolls_back_visit_report(visit):
    c, _, driver, _, _, path = visit
    body = {"kind": "host_absent"}
    key = str(uuid4())
    with closing(sqlite3.connect(path)) as db:

        def counts():
            return tuple(
                db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
                for table in (
                    "booking_events",
                    "report_cases",
                    "moderation_events",
                    "notifications",
                    "visit_receipts",
                )
            )

        before = counts()
        db.execute("""CREATE TRIGGER fail_audit BEFORE INSERT ON moderation_events
            BEGIN SELECT RAISE(ABORT, 'test audit failure'); END""")
        failed = post(c, driver, "report", body, key)
        assert failed.status_code == 500
        assert counts() == before
        db.execute("DROP TRIGGER fail_audit")
        assert post(c, driver, "report", body, key).status_code == 200
        assert counts() == tuple(n + 1 for n in before)
