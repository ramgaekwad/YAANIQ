"""T12.5. The same review lifecycle runs against SQLite and the PostGIS trial."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timedelta
import sqlite3
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest

from backend.app.factory import create_market_app
from backend.app.repo.market_repo import MarketRepo
from backend.app.repo.moderation import provision
from backend.app.repo.postgres.import_v4 import read_snapshot
from backend.app.restore_reviews import restore
from backend.market import IST

BASE = "/api/stations/9/reviews"
QUEUE = "/api/operations/reviews"
FIXTURE = dict(permission_record="demo_permission", checklist="type2", revision=0)


@pytest.fixture
def reviews(tmp_path, trial_repo):
    repo = trial_repo or MarketRepo(tmp_path / "reviews.db")
    now = [datetime(2026, 12, 25, 9, tzinfo=IST)]
    with TestClient(
        create_market_app(
            repo=repo, clock=lambda: now[0], review_lifetime=60, delivery_worker=False
        )
    ) as c:
        actors = {}
        for name in ("host", "support", "reviewer", "other", "staff", "driver"):
            c.post(
                "/api/account/register", json={"name": name, "password": "fictional"}
            ).raise_for_status()
            actors[name] = {"Cookie": "yaaniq_session=" + c.cookies["yaaniq_session"]}
            c.cookies.clear()
        with repo.connect(write=True) as db:
            provision(db, now[0], "support", "support", True)
            provision(db, now[0], "reviewer", "reviewer", True)
            for name in ("staff", "other", "host", "driver"):
                provision(db, now[0], name, "evidence_reviewer", True)
        site = c.post(
            "/api/stations",
            headers=actors["host"],
            json=dict(
                title="Demo Grove",
                area=0,
                plug="Type 2",
                kw=7.4,
                price=60,
                opens=7,
                closes=22,
            ),
        )
        assert site.json()["id"] == 9
        c.post(
            "/api/bookings",
            headers=actors["driver"],
            json=dict(station=9, day="2026-12-26", start=11, hours=1),
        ).raise_for_status()
        yield c, actors, repo, now


def send(c, actor, path, body=None, key=None, method="POST"):
    return c.request(
        method,
        path,
        headers=actor | {"Idempotency-Key": key or str(uuid4())},
        json=body,
    )


def assigned(reviews, body=FIXTURE):
    c, a, _, _ = reviews
    key = str(uuid4())
    result = send(c, a["host"], BASE, body, key)
    result.raise_for_status()
    assert send(c, a["host"], BASE, body, key).json() == result.json()
    assert "demo_permission" not in result.text
    path = QUEUE + "/" + result.json()["id"]
    send(
        c, a["support"], path + "/actions", dict(action="assign", reviewer=6, version=1)
    ).raise_for_status()
    return path


def approve(reviews, body=FIXTURE):
    c, a, _, _ = reviews
    path = assigned(reviews, body)
    evidence = c.get(path + "/evidence", headers=a["staff"])
    assert evidence.headers["cache-control"] == "no-store"
    assert evidence.json()["matches"]
    key = str(uuid4())
    for _ in range(2):
        result = send(
            c, a["staff"], path + "/actions", dict(action="approve", version=2), key
        )
        assert result.json()["status"] == "Reviewed", result.text
    return path


def badge(c, expected):
    for path, collection, identifier in (
        ("/api/market", "stations", "id"),
        ("/api/discovery", "items", "station"),
    ):
        res = c.get(path)
        assert (
            next(site for site in res.json()[collection] if site[identifier] == 9)[
                "reviewed"
            ]
            is expected
        )
        assert "permission_record" not in res.text and "checklist" not in res.text


def test_permissions_mismatch_and_resubmission(reviews):
    c, a, repo, now = reviews
    assert c.get(BASE).status_code == 401
    assert send(c, a["other"], BASE, FIXTURE).status_code == 404
    invalid = send(c, a["host"], BASE, dict(FIXTURE, upload="private-input"))
    assert invalid.status_code == 422 and "private-input" not in invalid.text
    assert (
        send(
            c, a["host"] | {"Origin": "https://foreign.invalid"}, BASE, FIXTURE
        ).status_code
        == 403
    )
    path = assigned(reviews, dict(FIXTURE, checklist="ccs2"))
    assert c.get("/api/operations/cases", headers=a["staff"]).status_code == 403
    for role in ("reviewer", "support", "host", "other", "driver"):
        assert c.get(path + "/evidence", headers=a[role]).status_code in (403, 404)
    assert c.get(QUEUE, headers=a["other"]).json()["items"] == []
    assert (
        send(
            c, a["staff"], path + "/actions", dict(action="approve", version=2)
        ).status_code
        == 409
    )
    assert not c.get(path + "/evidence", headers=a["staff"]).json()["matches"]
    assert (
        send(
            c, a["staff"], path + "/actions", dict(action="approve", version=2)
        ).status_code
        == 409
    )
    send(
        c,
        a["staff"],
        path + "/actions",
        dict(action="request_changes", reason="check_connectors", version=2),
    ).raise_for_status()
    assert c.get(BASE, headers=a["host"]).json()["reason"] == "check_connectors"
    assert c.get(path + "/evidence", headers=a["staff"]).status_code == 404
    badge(c, False)
    approve(reviews)
    badge(c, True)
    with repo.connect() as db:
        assert db.execute("SELECT count(*) FROM review_evidence").fetchone()[0] == 1
        assert (
            db.execute(
                "SELECT count(*) FROM review_events WHERE action='inspect'"
            ).fetchone()[0]
            == 2
        )
        assert "demo_permission" not in str(
            [tuple(row) for row in db.execute("SELECT * FROM review_events")]
        )
    assert "demo_permission" not in c.get("/api/notifications", headers=a["host"]).text
    c.post("/api/bookings/1/cancel", headers=a["driver"]).raise_for_status()
    c.patch(
        "/api/stations/9", headers=a["host"], json={"plug": "CCS2"}
    ).raise_for_status()
    badge(c, False)
    assert send(c, a["host"], BASE, FIXTURE).status_code == 409
    with repo.connect() as db:
        assert not db.execute("SELECT 1 FROM review_evidence").fetchone()


def test_withdraw_expire_and_restore(reviews, tmp_path):
    c, a, repo, now = reviews
    path = approve(reviews)
    local = hasattr(repo, "db_path")
    if local:
        source = tmp_path / "old.db"
        with (
            closing(sqlite3.connect(repo.db_path)) as db,
            closing(sqlite3.connect(source)) as backup,
        ):
            db.backup(backup)
        assert read_snapshot(source)["review_evidence"] == []
    withdrawal = path.replace("/operations", "") + "/evidence"
    assert send(c, a["other"], withdrawal, method="DELETE").status_code == 404
    for _ in range(2):
        send(c, a["host"], withdrawal, method="DELETE").raise_for_status()
    badge(c, False)
    if local:
        target = tmp_path / "restored.db"
        restore(source, target)
        with TestClient(create_market_app(target, lambda: now[0])) as restored:
            badge(restored, False)
            assert (
                restored.get(path + "/evidence", headers=a["staff"]).status_code == 404
            )
        with closing(sqlite3.connect(target)) as db:
            assert db.execute("SELECT count(*) FROM review_evidence").fetchone()[0] == 0
            assert (
                db.execute(
                    "SELECT count(*) FROM review_events WHERE action='restore_cleanup'"
                ).fetchone()[0]
                == 1
            )
    approve(reviews)
    now[0] += timedelta(seconds=61)
    badge(c, False)
    assert c.get(BASE, headers=a["host"]).json()["status"] == "Expired"
    with repo.connect() as db:
        assert not db.execute("SELECT 1 FROM review_evidence").fetchone()
        assert (
            db.execute(
                "SELECT count(*) FROM review_events WHERE action='withdraw'"
            ).fetchone()[0]
            == 1
        )


def test_concurrent_decision_and_revocation(reviews):
    c, a, repo, now = reviews
    path = assigned(reviews)
    c.get(path + "/evidence", headers=a["staff"]).raise_for_status()
    with repo.connect(write=True) as db:
        provision(db, now[0], "staff", "evidence_reviewer", False)
    assert c.get(path + "/evidence", headers=a["staff"]).status_code == 403
    assert (
        send(
            c, a["staff"], path + "/actions", dict(action="approve", version=2)
        ).status_code
        == 403
    )
    for reviewer in (2, 3, 4, 7):
        assert send(
            c,
            a["support"],
            path + "/actions",
            dict(action="assign", reviewer=reviewer, version=3),
        ).status_code in (403, 404, 409)
    send(
        c, a["support"], path + "/actions", dict(action="assign", reviewer=5, version=3)
    ).raise_for_status()
    c.get(path + "/evidence", headers=a["other"]).raise_for_status()
    with ThreadPoolExecutor(2) as pool:
        assert sorted(
            pool.map(
                lambda _: send(
                    c, a["other"], path + "/actions", dict(action="approve", version=4)
                ).status_code,
                range(2),
            )
        ) == [200, 409]
    badge(c, True)
    if hasattr(repo, "db_path"):
        with pytest.raises(sqlite3.IntegrityError), repo.connect(write=True) as db:
            db.execute("DELETE FROM review_events")
    else:
        import psycopg

        with (
            pytest.raises(psycopg.errors.CheckViolation),
            repo.connect(write=True) as db,
        ):
            db.execute("DELETE FROM review_events")


def test_review_does_not_release_hold(reviews):
    c, a, _, _ = reviews
    report = send(
        c,
        a["driver"],
        "/api/bookings/1/listing-reports",
        {"category": "wrong_connector"},
    ).json()
    actions = "/api/operations/cases/" + report["id"] + "/actions"
    send(
        c, a["support"], actions, dict(action="assign", version=1, reviewer=4)
    ).raise_for_status()
    send(
        c,
        a["reviewer"],
        actions,
        dict(action="suspend", reason="connector_mismatch", version=2, revision=0),
    ).raise_for_status()
    approve(reviews)
    assert not any(s["id"] == 9 for s in c.get("/api/market").json()["stations"])
    assert not any(s["station"] == 9 for s in c.get("/api/discovery").json()["items"])
    assert (
        c.post(
            "/api/bookings",
            headers=a["driver"],
            json=dict(station=9, day="2026-12-26", start=12, hours=1),
        ).status_code
        == 409
    )


def test_expiry_while_assigned_and_rejected_retries(reviews):
    c, a, repo, now = reviews
    path = assigned(reviews)
    c.get(path + "/evidence", headers=a["staff"]).raise_for_status()
    now[0] += timedelta(seconds=60)
    assert c.get(path + "/evidence", headers=a["staff"]).status_code == 404
    assert (
        send(
            c, a["staff"], path + "/actions", dict(action="approve", version=2)
        ).status_code
        == 409
    )
    assert c.get(QUEUE, headers=a["staff"]).json()["items"] == []
    assert c.get(BASE, headers=a["host"]).json()["status"] == "Expired"
    with repo.connect() as db:
        assert not db.execute("SELECT 1 FROM review_evidence").fetchone()
    path = assigned(reviews)
    c.patch(
        "/api/stations/9", headers=a["host"], json={"title": "New demo name"}
    ).raise_for_status()
    assert c.get(path + "/evidence", headers=a["staff"]).status_code == 404
    assert c.get(BASE, headers=a["host"]).json()["status"] == "Unreviewed"


def test_v6_upgrade_keeps_old_listings_unreviewed(tmp_path):
    from backend.app.repo.migrations import REVIEW_TABLES

    repo = MarketRepo(tmp_path / "earlier.db")
    repo.init_schema()
    with repo.connect(write=True) as db:
        db.execute("DROP TABLE station_photos")
        for table in reversed(REVIEW_TABLES):
            db.execute(f"DROP TABLE {table}")
        db.execute("PRAGMA user_version=6")
    original = read_snapshot(repo.db_path)
    with TestClient(create_market_app(repo=repo)) as client:
        listings = client.get("/api/market").json()["stations"]
        assert len(listings) == 8 and all(not s["reviewed"] for s in listings)
    assert read_snapshot(next(tmp_path.glob("*.bak"))) == original
    upgraded = read_snapshot(repo.db_path)
    assert all(upgraded[table] == rows for table, rows in original.items())
    assert not any(upgraded[table] for table in REVIEW_TABLES)
