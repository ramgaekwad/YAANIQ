"""Opt-in FastAPI tests against a disposable PostGIS assessment database."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest

from backend.app.factory import create_market_app
from backend.market import IST


@pytest.fixture
def market(trial_repo, monkeypatch):
    monkeypatch.setenv("YAANIQ_VISIT_KEYS", '{"test":"' + "ab" * 32 + '"}')
    assert trial_repo is not None, "Set YAANIQ_TEST_PORT to the disposable PostGIS port"
    repo = trial_repo
    now = [datetime(2026, 12, 24, 9, tzinfo=IST)]
    with TestClient(create_market_app(repo=repo, clock=lambda: now[0])) as c:

        def register(name):
            r = c.post(
                "/api/account/register", json=dict(name=name, password="fictional")
            )
            r.raise_for_status()
            c.cookies.clear()
            return {"Cookie": "yaaniq_session=" + r.cookies["yaaniq_session"]}

        host, driver, other = map(register, ["host", "driver", "other"])
        site = c.post(
            "/api/stations",
            headers=host,
            json=dict(
                title="Demo Courtyard",
                area=0,
                plug="Type 2",
                kw=7.4,
                price=60,
                opens=0,
                closes=24,
            ),
        )
        site.raise_for_status()
        yield c, repo, now, host, driver, other, site.json()["id"]


def action(c, user, key, op, body=None, token=None):
    return c.post(
        f"/api/bookings/{key}/{op}",
        headers=user | {"Idempotency-Key": token or str(uuid4())},
        json=body or {},
    )


def test_units_http(market):
    c, repo, now, h, d, x, station = market
    with repo.connect() as db:
        unit = db.inventory(station)[0]
        a = unit["unit_id"]
        type2 = unit["connectors"][0]["connector_id"]
        ccs, b, plug = uuid4(), uuid4(), uuid4()
        db.execute("INSERT INTO units VALUES (?,?,0)", (b, station))
        db.execute(
            "INSERT INTO connectors VALUES (?,?,'CCS2',25),(?,?,'Type 2',11)",
            (ccs, a, plug, b),
        )

    slot = dict(station=station, day="2026-12-24", start=10, hours=2)

    def reserve(actor, uid, connector):
        return c.post(
            "/api/bookings",
            headers=actor,
            json=slot | dict(unit_id=str(uid), connector_id=str(connector)),
        )

    assert c.post("/api/bookings", headers=d, json=slot).status_code == 422
    assert reserve(d, a, plug).status_code == 422
    first = reserve(d, a, type2).json()["id"]
    competitor = reserve(x, a, ccs).json()["id"]
    independent = reserve(x, b, plug).json()["id"]
    with ThreadPoolExecutor(2) as pool:
        results = list(
            pool.map(
                lambda key: action(c, h, key, "accept").status_code, [first, competitor]
            )
        )
    assert sorted(results) == [200, 409]
    winner = first if results[0] == 200 else competitor
    actor = d if winner == first else x
    assert action(c, h, independent, "accept").status_code == 200
    assert reserve(d, a, ccs).status_code == 409
    assert (
        c.patch(f"/api/stations/{station}", headers=h, json={"price": 85}).status_code
        == 200
    )
    state = c.get("/api/market", headers=h).json()
    assert len(next(s for s in state["stations"] if s["id"] == station)["units"]) == 2
    assert sorted(r["status"] for r in state["bookings"]) == [
        "Confirmed",
        "Confirmed",
        "Declined",
    ]
    assert {r["unit_id"] for r in state["busy"]} == {str(a), str(b)}
    now[0] = now[0].replace(hour=10)
    for key, user in [(winner, actor), (independent, x)]:
        result = action(c, user, key, "code")
        result.raise_for_status()
        code = {k: result.json()[k] for k in ("version", "code")}
        with ThreadPoolExecutor(2) as pool:
            starts = list(
                pool.map(
                    lambda _: action(c, h, key, "start", code).status_code, range(2)
                )
            )
        assert sorted(starts) == [201, 409]
    assert action(c, actor, winner, "cancel").status_code == 409
    now[0] = now[0].replace(hour=11)
    token = str(uuid4())
    summary = action(c, h, winner, "complete", token=token).json()
    assert summary["estimated_inr"] == 120
    assert action(c, h, winner, "complete", token=token).json() == summary
    assert c.get(f"/api/bookings/{winner}/summary", headers=actor).json() == summary
    assert action(c, h, independent, "complete").is_success


def test_legacy_expiry_and_cancellation(market):
    c, repo, now, h, d, x, station = market

    def reserve(start):
        return c.post(
            "/api/bookings",
            headers=d,
            json=dict(station=station, day="2026-12-24", start=start, hours=1),
        ).json()["id"]

    pending, unused, cancelled = map(reserve, [10, 11, 12])
    for key in (unused, cancelled):
        assert action(c, h, key, "accept").is_success
    assert action(c, d, cancelled, "cancel").is_success
    now[0] = now[0].replace(hour=12)
    assert action(c, h, pending, "accept").status_code == 409
    assert action(c, d, unused, "code").status_code == 409
    assert [
        b["status"] for b in c.get("/api/market", headers=h).json()["bookings"]
    ] == ["Cancelled", "Expired", "Expired"]


def test_midnight_overrun_and_buffer(market):
    c, repo, now, h, d, x, station = market
    with repo.connect() as db:
        unit = db.inventory(station)[0]
        a = unit["unit_id"]
        plug = unit["connectors"][0]["connector_id"]
        b, other = uuid4(), uuid4()
        db.execute("UPDATE units SET buffer_minutes=15 WHERE unit_id=?", (a,))
        db.execute("INSERT INTO units VALUES (?,?,0)", (b, station))
        db.execute("INSERT INTO connectors VALUES (?,?,'Type 2',11)", (other, b))

    def reserve(actor, on_a, day, hour):
        return c.post(
            "/api/bookings",
            headers=actor,
            json=dict(
                station=station,
                day=f"2026-12-{day}",
                start=hour,
                hours=1,
                unit_id=str(a if on_a else b),
                connector_id=str(plug if on_a else other),
            ),
        )

    first = reserve(d, True, 24, 23).json()["id"]
    assert action(c, h, first, "accept").is_success
    assert reserve(x, True, 25, 0).status_code == 409
    following = reserve(x, True, 25, 1).json()["id"]
    sibling = reserve(x, False, 25, 1).json()["id"]
    for key in (following, sibling):
        assert action(c, h, key, "accept").is_success
    now[0] = now[0].replace(hour=23)
    issued = action(c, d, first, "code").json()
    code = {k: issued[k] for k in ("version", "code")}
    assert action(c, x, first, "start", code).status_code == 403
    assert action(c, h, first, "start", code).is_success
    now[0] = now[0].replace(day=25, hour=1)
    state = c.get("/api/market", headers=x).json()
    site = next(s for s in state["stations"] if s["id"] == station)
    assert not site["unavailable"]
    assert {u["unit_id"]: u["unavailable"] for u in site["units"]} == {
        str(a): True,
        str(b): False,
    }
    assert {r["id"]: r["visit"]["blocked"] for r in state["bookings"]} == {
        following: True,
        sibling: False,
    }
    assert action(c, x, sibling, "cancel").status_code == 409
    assert action(c, h, first, "complete").is_success
    assert action(c, x, following, "cancel").is_success


def test_post_lock_deadline(market, monkeypatch):
    from threading import Event
    from backend.app.repo.postgres.runtime import Connection

    c, repo, now, h, d, _, station = market
    key = c.post(
        "/api/bookings",
        headers=d,
        json=dict(station=station, day="2026-12-24", start=10, hours=1),
    ).json()["id"]
    entered = Event()
    lock = Connection.lock

    def observed(self, *args):
        entered.set()
        return lock(self, *args)

    monkeypatch.setattr(Connection, "lock", observed)
    with ThreadPoolExecutor(1) as pool:
        with repo.connect() as db:
            db.execute(
                "SELECT unit_id FROM units WHERE station=? FOR UPDATE", (station,)
            )
            future = pool.submit(action, c, h, key, "accept")
            assert entered.wait(5)
            now[0] = now[0].replace(hour=10)
        assert future.result().status_code == 409
    assert c.get("/api/market", headers=d).json()["bookings"][0]["status"] == "Expired"


def test_code_expiry_replay_and_cancellation(market):
    c, repo, now, h, d, x, station = market

    def book(start):
        booking = c.post(
            "/api/bookings",
            headers=d,
            json=dict(station=station, day="2026-12-24", start=start, hours=1),
        )
        booking.raise_for_status()
        key = booking.json()["id"]
        action(c, h, key, "accept").raise_for_status()
        return key

    first, second = book(10), book(11)
    now[0] = now[0].replace(minute=45)
    old = action(c, d, first, "code").json()
    expired = {k: old[k] for k in ("version", "code")}
    now[0] = now[0].replace(hour=10, minute=0)
    assert action(c, h, first, "start", expired).status_code == 410
    new = action(c, d, first, "code").json()
    digits = {k: new[k] for k in ("version", "code")}
    assert action(c, h, first, "start", expired).status_code == 409
    assert action(c, h, first, "start", digits).status_code == 201
    assert action(c, h, first, "start", digits).status_code == 409
    assert action(c, h, first, "complete").is_success
    assert c.get(f"/api/bookings/{first}/summary", headers=x).status_code == 403
    now[0] = now[0].replace(minute=50)
    assert action(c, d, second, "code").status_code == 201
    assert action(c, d, second, "cancel").is_success
    with repo.connect() as db:
        assert (
            db.execute(
                "SELECT invalidation_reason FROM arrival_codes WHERE booking_id=?",
                (second,),
            ).fetchone()[0]
            == "revoked"
        )
