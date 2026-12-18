"""Only generated files under pytest's tmp_path are used here."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timedelta
import sqlite3
from threading import Barrier
from uuid import uuid4

from fastapi import HTTPException
from fastapi.testclient import TestClient
import pytest

from backend.market import IST, create_market
from backend.app.repo import lifecycle, migrations
from backend.app.repo.market_repo import MarketRepo, SCHEMA
from backend.app.services.booking_rules import next_status, TRANSITIONS

T = datetime(2026, 12, 18, 10, tzinfo=IST)


def legacy(tmp_path, version=0):
    path = tmp_path / "copy.db"
    with (
        closing(sqlite3.connect(tmp_path / "original.db")) as db,
        closing(sqlite3.connect(path)) as copy,
    ):
        db.executescript(SCHEMA)
        db.executescript("""
        INSERT INTO users VALUES(20,'driver',X'AB',X'CA',0),(21,'host',X'AC',X'CB',0);
        INSERT INTO sessions VALUES('digest',20,9999999999);
        INSERT INTO stations VALUES(20,21,'Home',0,'Type 2',7,85,'Home',0,24,1,0,0,0);
        INSERT INTO station_schedules VALUES(20,0,9,17,0,1);
        INSERT INTO station_blackouts VALUES(20,'2026-12-21');
        INSERT INTO bookings VALUES(1,20,20,'2026-12-18',10,12,120,'Confirmed','old',0,'Type 2',7,60),
        (2,20,20,'2026-12-18',12,13,60,'Confirmed','old',0,'Type 2',7,60);
        INSERT INTO notifications VALUES(1,20,1,'old','then','read');
        """)
        db.execute(f"PRAGMA user_version={version}")
        db.backup(copy)
    return MarketRepo(path)


def test_fresh(tmp_path):
    repo = MarketRepo(tmp_path / "empty.db")
    for _ in range(2):
        repo.init_schema(lambda: T)
    with repo.connect() as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 2
        assert db.execute("SELECT count(*) FROM stations").fetchone()[0] == 8
        assert not db.execute("SELECT * FROM booking_events").fetchall()
        migrations.check(db)
    assert not list(tmp_path.glob("*.bak"))


@pytest.mark.parametrize("version", [0, 1])
def test_preserve_restore_repeat(tmp_path, version):
    repo = legacy(tmp_path, version)
    original = (tmp_path / "original.db").read_bytes()
    for _ in range(2):
        repo.init_schema(lambda: T)
    (backup,) = tmp_path.glob("*.bak")
    with repo.connect() as db, closing(sqlite3.connect(backup)) as old:
        assert old.execute("PRAGMA user_version").fetchone()[0] == version
        for table in (
            "users",
            "sessions",
            "stations",
            "station_schedules",
            "station_blackouts",
            "bookings",
            "notifications",
        ):
            before = old.execute(f"SELECT * FROM {table}").fetchall()
            after = [
                tuple(r)[: len(before[0])] for r in db.execute(f"SELECT * FROM {table}")
            ]
            assert set(before) <= set(after)
        assert [
            tuple(r) for r in db.execute("SELECT kind,occurred_at FROM booking_events")
        ] == [("baseline", migrations.micros(T))] * 2
        migrations.check(db)
    assert original == (tmp_path / "original.db").read_bytes()


def test_ddl_failure_and_recovery(tmp_path, monkeypatch):
    repo = legacy(tmp_path)
    run = migrations.statements

    def fail(db, sql):
        run(db, sql)
        if "charging_sessions" in sql:
            raise RuntimeError("injected")

    with monkeypatch.context() as patch:
        patch.setattr(migrations, "statements", fail)
        with pytest.raises(RuntimeError):
            repo.init_schema(lambda: T)
    with repo.connect() as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 0
        assert tuple(
            db.execute("SELECT start,end,amount FROM bookings WHERE id=1").fetchone()
        ) == (10, 12, 120)
        assert not db.execute(
            "SELECT name FROM sqlite_master WHERE name='booking_events'"
        ).fetchone()
    repo.init_schema(lambda: T)


def test_future_version(tmp_path):
    repo = legacy(tmp_path, 99)
    with pytest.raises(ValueError):
        repo.init_schema(lambda: T)


@pytest.fixture
def repo(tmp_path):
    r = legacy(tmp_path)
    r.init_schema(lambda: T)
    return r


def act(repo, action, uid=21, at=T, key=1, **kw):
    with repo.connect_with_expiry(lambda: at) as (db, now):
        return lifecycle.transition(db, now, key, action, uid, **kw)


def test_all_edges():
    allowed = {
        "Requested": {"Confirmed", "Cancelled", "Declined", "Expired"},
        "Confirmed": {"Cancelled", "Expired", "Active"},
        "Active": {"Completed", "Interrupted"},
    }
    states = set(allowed) | set.union(*allowed.values())
    assert len(states) == 8
    for source in states:
        actual = set()
        for command in {a for _, a in TRANSITIONS} | {"unknown"}:
            try:
                actual.add(next_status(source, command))
            except HTTPException as error:
                assert error.status_code == 409
        assert actual == allowed.get(source, set())


def test_start_contention_and_history(repo):
    barrier = Barrier(2)

    def race(_):
        barrier.wait(timeout=5)
        try:
            return act(repo, "start", verified=True)
        except HTTPException as error:
            return error.status_code

    with ThreadPoolExecutor(2) as pool:
        assert set(pool.map(race, range(2))) == {"Active", 409}
    for action in ("cancel", "expire"):
        with pytest.raises(HTTPException):
            act(repo, action)
    late = T + timedelta(hours=2)
    with pytest.raises(HTTPException):
        act(repo, "start", at=late, key=2, verified=True)
    with repo.connect() as db:
        assert lifecycle.conflict(db, 20, 0, late, "2026-12-19", 8, 9)
    assert act(repo, "cancel", 20, late, 2) == "Cancelled"
    assert act(repo, "complete", at=late) == "Completed"
    assert act(repo, "complete", at=late + timedelta(minutes=1)) == "Completed"
    with repo.connect() as db:
        assert db.execute("SELECT ended_at FROM charging_sessions").fetchone()[
            0
        ] == migrations.micros(late)
        assert db.execute("SELECT COUNT(*) FROM session_history").fetchone()[0] == 3
        assert (
            db.execute(
                "SELECT count(*) FROM booking_events WHERE kind IN ('blocked','overdue')"
            ).fetchone()[0]
            == 2
        )
        for table in ("booking_events", "session_history"):
            for sql in (f"DELETE FROM {table}", f"UPDATE {table} SET id=id"):
                with pytest.raises(sqlite3.IntegrityError):
                    db.execute(sql)


def test_guards_interrupt(repo):
    for args in (
        dict(uid=20, verified=True),
        dict(verified=False),
        dict(at=T - timedelta(seconds=1), verified=True),
    ):
        with pytest.raises(HTTPException):
            act(repo, "start", **args)
    with pytest.raises(HTTPException):
        act(repo, "cancel", 20)
    act(repo, "start", verified=True)
    with pytest.raises(HTTPException):
        act(repo, "interrupt")
    for _ in range(2):
        assert (
            act(
                repo, "interrupt", None, operator="op", case="case1", reason="abandoned"
            )
            == "Interrupted"
        )
    with pytest.raises(HTTPException):
        act(repo, "complete")
    with repo.connect() as db:
        assert lifecycle.conflict(db, 20, 0, T, "2026-12-18", 11, 12)


@pytest.mark.parametrize(
    "table", ["charging_sessions", "booking_events", "session_history", "notifications"]
)
def test_write_failure(repo, table):
    with repo.connect(write=True) as db:
        db.execute(
            f"""CREATE TRIGGER fault AFTER INSERT ON {table} BEGIN SELECT RAISE(ABORT,'fault'); END"""
        )
    with pytest.raises(sqlite3.IntegrityError):
        act(repo, "start", verified=True)
    with repo.connect() as db:
        assert (
            db.execute("SELECT status FROM bookings WHERE id=1").fetchone()[0]
            == "Confirmed"
        )
        for table, count in dict(
            charging_sessions=0, booking_events=2, session_history=0, notifications=1
        ).items():
            assert db.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == count


def test_expiry_rejection(repo):
    for _ in range(2):
        with pytest.raises(HTTPException):
            act(repo, "start", at=T + timedelta(hours=2), verified=True)
    with repo.connect() as db:
        assert (
            db.execute(
                "SELECT count(*) FROM booking_events WHERE kind='unused'"
            ).fetchone()[0]
            == 1
        )
        assert (
            db.execute(
                "SELECT count(*) FROM notifications WHERE event_id IS NOT NULL"
            ).fetchone()[0]
            == 2
        )


def test_replay(tmp_path):
    path = tmp_path / "api.db"
    with TestClient(create_market(path, lambda: T)) as client:
        assert (
            client.post(
                "/api/account/register",
                json=dict(name="replay", password="example-only"),
            ).status_code
            == 200
        )
        headers = {"Idempotency-Key": str(uuid4())}
        data = dict(station=1, day="2026-12-19", start=11, hours=1)
        for _ in range(2):
            r = client.post("/api/bookings", headers=headers, json=data)
            assert r.status_code == 201 and r.json()["id"] == 1
        assert (
            client.post(
                "/api/bookings", headers=headers, json=dict(data, start=12)
            ).status_code
            == 409
        )
        for _ in range(2):
            assert (
                client.post("/api/bookings/1/cancel", headers=headers).status_code
                == 200
            )
    with MarketRepo(path).connect() as db:
        assert db.execute("SELECT count(*) FROM booking_events").fetchone()[0] == 2


def test_direct_write_guards(repo):
    with repo.connect(write=True) as db:
        for change in (
            "amount=1",
            "status='Active'",
            "status='Completed'",
            "status='Cancelled'",
        ):
            with pytest.raises(sqlite3.IntegrityError):
                db.execute(f"UPDATE bookings SET {change} WHERE id=1")
    act(repo, "start", verified=True)
    with repo.connect(write=True) as db:
        with pytest.raises(sqlite3.IntegrityError):
            db.execute(
                "INSERT INTO charging_sessions(booking_id,station_id,started_at) VALUES(2,20,?)",
                (migrations.micros(T),),
            )


def test_clock_regression_rolls_back_closure(repo):
    act(repo, "start", verified=True)
    with pytest.raises(HTTPException):
        act(repo, "complete", at=T - timedelta(microseconds=1))
    with repo.connect() as db:
        assert (
            db.execute("SELECT ended_at FROM charging_sessions").fetchone()[0] is None
        )
        assert (
            db.execute("SELECT status FROM bookings WHERE id=1").fetchone()[0]
            == "Active"
        )
