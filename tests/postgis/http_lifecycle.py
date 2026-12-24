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


def test_host_units_and_discovery(market):
    c, repo, now, h, d, x, station = market
    path = f"/api/stations/{station}/units"

    def inventory():
        return next(
            s["units"]
            for s in c.get("/api/market", headers=h).json()["stations"]
            if s["id"] == station
        )

    first = inventory()[0]
    first.pop("unavailable")
    first["connectors"].append(dict(plug="CCS2", kw=25))
    layout = {"units": [first, dict(connectors=[dict(plug="Type 2", kw=11)])]}
    assert c.put(path, headers=x, json=layout).status_code == 404
    r = c.put(path, headers=h, json=layout)
    r.raise_for_status()
    a, b = sorted(r.json()["units"], key=lambda u: -len(u["connectors"]))
    booking = dict(
        station=station,
        day="2026-12-24",
        start=10,
        hours=2,
        unit_id=a["unit_id"],
        connector_id=a["connectors"][0]["connector_id"],
    )
    key = c.post("/api/bookings", headers=d, json=booking).json()["id"]
    action(c, h, key, "accept").raise_for_status()
    assert c.put(path, headers=h, json={"units": [b]}).status_code == 409
    assert (
        c.patch(f"/api/stations/{station}", headers=h, json={"area": 1}).status_code
        == 409
    )
    params = dict(
        lat=18.54, lon=73.89, radius_km=1, day=booking["day"], start=11, plug="Type 2"
    )

    def found(**values):
        response = c.get("/api/discovery", params=params | values)
        response.raise_for_status()
        return [i for i in response.json()["items"] if i["station"] == station]

    assert [i["unit_id"] for i in found()] == [b["unit_id"]]
    assert found(plug="CCS2") == []
    assert found(start=12, plug="CCS2")[0]["unit_id"] == a["unit_id"]
    assert found(min_kw=12) == found(max_price=59) == found(lat=18.59) == []
    assert found()[0]["distance_km"] == 0
    assert c.get("/api/discovery", params=params | {"lat": 120}).status_code == 422


def test_private_arrival_access(market):
    c, repo, now, h, d, x, station = market
    edit = f"/api/stations/{station}/arrival-details"
    body = {"entrance": "Demo gate B"}
    assert c.put(edit, headers=h, json=body).status_code == 404
    c.app.state.demo_arrivals = True
    assert c.put(edit, headers=x, json=body).status_code == 404
    c.put(edit, headers=h, json=body).raise_for_status()
    booking = dict(station=station, day="2026-12-24", start=10, hours=1)
    key = c.post("/api/bookings", headers=d, json=booking).json()["id"]
    action(c, h, key, "accept").raise_for_status()
    path = f"/api/bookings/{key}/arrival-details"
    assert c.get(path, headers=d).status_code == 403
    now[0] = now[0].replace(minute=45)
    for actor, status in [({}, 401), (h, 403), (x, 403), (d, 200)]:
        response = c.get(path, headers=actor)
        assert response.status_code == status
        assert response.headers["Cache-Control"] == "no-store"
        for surface in ("/api/market", "/api/discovery"):
            assert "Demo gate B" not in c.get(surface, headers=actor).text
    assert response.json()["entrance"] == "Demo gate B"
    action(c, d, key, "cancel").raise_for_status()
    assert c.get(path, headers=d).status_code == 403


def test_synthetic_radius_plan(trial_repo):
    with trial_repo.connect() as db:
        db.execute("""INSERT INTO stations(title,area,price,kind,plug,kw,buffer_minutes,opens,closes)
            SELECT 'Sample',mod(i,8),60,'Home','Type 2',7,0,7,22 FROM generate_series(1,5000) i""")
        db.execute("ANALYZE stations")
        result = db.execute("""EXPLAIN (ANALYZE, FORMAT JSON) SELECT id FROM stations
            WHERE archived=0 AND enabled=1 AND price<=100 AND
            ST_DWithin(public_point,ST_SetSRID(ST_MakePoint(73.89,18.54),4326)::geography,500,false)""").fetchone()[
            0
        ][0]
        assert result["Plan"]["Actual Rows"] == 626
        print(
            result["Plan"]["Node Type"],
            result["Execution Time"],
            "ms",
            result["Plan"]["Actual Rows"],
            "results",
        )


@pytest.mark.parametrize("ending", ["expire", "complete", "interrupt"])
def test_arrival_window_end(market, ending):
    from backend.app.repo import lifecycle

    c, repo, now, h, d, _, station = market
    c.app.state.demo_arrivals = True
    c.put(
        f"/api/stations/{station}/arrival-details",
        headers=h,
        json={"entrance": "Demo gate C"},
    ).raise_for_status()
    slot = dict(station=station, day="2026-12-24", start=10, hours=1)
    key = c.post("/api/bookings", headers=d, json=slot).json()["id"]
    path = f"/api/bookings/{key}/arrival-details"
    action(c, h, key, "accept").raise_for_status()
    now[0] = now[0].replace(minute=44, second=59)
    assert c.get(path, headers=d).status_code == 403
    now[0] = now[0].replace(hour=10, minute=0, second=0)
    if ending != "expire":
        code = action(c, d, key, "code").json()
        action(
            c, h, key, "start", {k: code[k] for k in ("version", "code")}
        ).raise_for_status()
    now[0] = now[0].replace(hour=11)
    if ending != "expire":
        assert c.get(path, headers=d).status_code == 200
        later = slot | {"start": 12}
        later.pop("station")
        result = c.get("/api/discovery", params=later)
        result.raise_for_status()
        assert station not in {s["station"] for s in result.json()["items"]}
        if ending == "complete":
            action(c, h, key, "complete").raise_for_status()
        else:
            with repo.connect_with_expiry(lambda: now[0], booking=key) as (db, stamp):
                lifecycle.transition(
                    db,
                    stamp,
                    key,
                    "interrupt",
                    operator="reviewer",
                    case="demo-incident",
                    reason="simulation_fault",
                )
        assert station in {
            s["station"] for s in c.get("/api/discovery", params=later).json()["items"]
        }
    assert c.get(path, headers=d).status_code == 403


def test_disposable_demo(monkeypatch):
    from backend.app.repo.postgres.demo import create_demo

    monkeypatch.delenv("YAANIQ_DEMO_GATES", raising=False)
    with TestClient(create_demo()) as client:
        state = client.get("/api/market").json()
        assert state["unit_editor"] and not state["demo_arrivals"]
        assert len(state["stations"]) == 8


def test_owner_can_revoke_entrance_and_clear_old_location(market, caplog):
    # Starlette may use either httpx or httpx2 for the test client.
    caplog.set_level("INFO")
    c, repo, now, host, driver, other, station = market
    edit = f"/api/stations/{station}/arrival-details"
    body = {"entrance": "Demo gate B"}
    assert c.delete(edit, headers=host).status_code == 404
    c.app.state.demo_arrivals = True
    invalid = c.put(edit, headers=host, json=body | {"lat": 18.512345})
    assert invalid.status_code == 422
    assert "18.512345" not in invalid.text
    c.put(edit, headers=host, json=body).raise_for_status()
    slot = dict(station=station, day="2026-12-24", start=10, hours=1)
    key = c.post("/api/bookings", headers=driver, json=slot).json()["id"]
    path = f"/api/bookings/{key}/arrival-details"
    now[0] = now[0].replace(minute=45)
    assert c.get(path, headers=driver).status_code == 403
    action(c, host, key, "accept").raise_for_status()
    for actor, status in [
        ({}, 401),
        (other, 404),
        (driver, 404),
        (host | {"Origin": "https://other.test"}, 403),
    ]:
        response = c.delete(edit, headers=actor)
        assert response.status_code == status
        assert response.headers["Cache-Control"] == "no-store"
    assert c.get(path, headers=driver).json()["display_ms"] == 10000
    now[0] = now[0].replace(hour=10, minute=59, second=59, microsecond=500000)
    assert c.get(path, headers=driver).json()["display_ms"] == 500
    for _ in range(2):
        response = c.delete(edit, headers=host)
        response.raise_for_status()
        assert response.headers["Cache-Control"] == "no-store"
    assert c.get(path, headers=driver).status_code == 403
    view = c.get("/api/market", headers=driver).json()["bookings"][0]
    assert "arrival-details" not in view["visit"]["allowed_actions"]
    assert path in caplog.text
    assert "Demo gate B" not in caplog.text and "18.512345" not in caplog.text
    now[0] = now[0].replace(hour=11, minute=0, second=0, microsecond=0)
    for method in ("PATCH", "DELETE"):
        c.put(edit, headers=host, json=body).raise_for_status()
        change = {"json": {"area": 1}} if method == "PATCH" else {}
        c.request(
            method, f"/api/stations/{station}", headers=host, **change
        ).raise_for_status()
        with repo.connect() as db:
            assert not db.execute(
                "SELECT 1 FROM arrival_details WHERE station=?", (station,)
            ).fetchone()


def test_postgres_enforces_booking_and_history_integrity(market):
    import psycopg

    c, repo, now, host, driver, _, station = market
    slot = dict(station=station, day="2026-12-24", start=10, hours=1)
    key = c.post("/api/bookings", headers=driver, json=slot).json()["id"]

    def rejected(statement, args=()):
        with pytest.raises(psycopg.errors.CheckViolation), repo.connect() as db:
            db.execute(statement, args)

    insert = """INSERT INTO bookings(driver,station,unit_id,connector_id,starts_at,ends_at,amount,status)
        SELECT driver,station,unit_id,connector_id,starts_at+interval '1 day',
               ends_at+interval '1 day'+?::interval,amount,? FROM bookings WHERE id=?"""
    for delta, state in [
        ("0 hours", "Completed"),
        ("5 minutes", "Requested"),
        ("4 hours", "Confirmed"),
    ]:
        rejected(insert, (delta, state, key))
    rejected("UPDATE bookings SET amount=1 WHERE id=?", (key,))
    rejected("UPDATE bookings SET status='Active' WHERE id=?", (key,))
    rejected("UPDATE bookings SET status='Confirmed' WHERE id=?", (key,))
    rejected(
        """INSERT INTO booking_events(booking_id,kind,actor_type,user_id,occurred_at,dedupe_key)
        SELECT id,'accepted','host',driver,1,'fake' FROM bookings WHERE id=?""",
        (key,),
    )
    open_visit = """INSERT INTO charging_sessions(booking_id,station_id,unit_id,started_at)
        SELECT id,station,unit_id,1 FROM bookings WHERE id=?"""
    rejected(open_visit, (key,))
    action(c, host, key, "accept").raise_for_status()
    rejected(open_visit, (key,))  # A missing status transition must fail at commit.
    now[0] = now[0].replace(hour=10)
    code = action(c, driver, key, "code").json()
    action(
        c, host, key, "start", {k: code[k] for k in ("version", "code")}
    ).raise_for_status()
    rejected("UPDATE charging_sessions SET started_at=0")
    rejected("UPDATE charging_sessions SET ended_at=started_at,outcome='Completed'")
    now[0] = now[0].replace(minute=20)
    action(c, host, key, "complete").raise_for_status()
    for table in ["booking_events", "session_history", "charging_sessions"]:
        rejected(f"UPDATE {table} SET id=id")
        rejected(f"DELETE FROM {table}")
    rejected("UPDATE bookings SET status='Confirmed' WHERE id=?", (key,))
    assert (
        c.get(f"/api/bookings/{key}/summary", headers=driver).json()["estimated_inr"]
        == 60
    )


def test_discovery_reads_under_lock_and_rechecks_on_reservation(market):
    from threading import Barrier

    c, repo, _, _, driver, other, _ = market
    slot = dict(day="2026-12-24", start=11, hours=1)

    def discover():
        response = c.get("/api/discovery", params=slot | {"area": 0})
        response.raise_for_status()
        return {item["station"] for item in response.json()["items"]}

    # A browser can see the prior committed snapshot even while the unit is locked.
    with repo.connect() as db:
        db.execute("SELECT unit_id FROM units WHERE station=1 FOR UPDATE")
        assert 1 in discover()
    barrier = Barrier(2, timeout=10)

    def reserve(actor):
        barrier.wait()
        return c.post(
            "/api/bookings", headers=actor, json=slot | {"station": 1}
        ).status_code

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(reserve, [driver, other])) == [201, 409]
    assert 1 not in discover()
    with repo.connect() as db:
        assert (
            db.execute(
                "SELECT count(*) FROM bookings WHERE station=1 AND status='Confirmed'"
            ).fetchone()[0]
            == 1
        )


def test_discovery_snapshot_matches_default_and_respects_exceptions(market, tmp_path):
    c, repo, now, _, _, _, station = market
    with TestClient(
        create_market_app(tmp_path / "trial.db", clock=lambda: now[0])
    ) as default:
        for filters in [
            {},
            dict(area=0, radius_km=5, plug="Type 2", day="2026-12-25"),
            dict(area=1, day="2026-12-24", start=15),
        ]:

            def results(client):
                response = client.get("/api/discovery", params=filters)
                response.raise_for_status()
                return [
                    {
                        **row,
                        "unit_id": None,
                        "connectors": [
                            {**p, "connector_id": None} for p in row["connectors"]
                        ],
                    }
                    for row in response.json()["items"]
                    if row["station"] != station
                ]

            assert results(c) == results(default)
    with repo.connect() as db:
        db.execute(
            "UPDATE station_schedules SET opens=12,closes=15 WHERE station_id=? AND weekday=3",
            (station,),
        )
        db.execute(
            "INSERT INTO station_blackouts VALUES (?,?)", (station, "2026-12-25")
        )

    def starts(day):
        rows = c.get("/api/discovery", params={"day": day}).json()["items"]
        return [item["starts"] for item in rows if item["station"] == station]

    assert starts("2026-12-24") == [[12, 13, 14]]
    assert starts("2026-12-25") == []
