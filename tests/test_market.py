from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from backend.market import IST, create_market


@pytest.fixture
def market(tmp_path):
    with TestClient(create_market(tmp_path / "test.db")) as client:
        yield client


def register(client, name):
    r = client.post(
        "/api/account/register", json={"name": name, "password": "example-only"}
    )
    assert r.status_code == 200
    token = client.cookies["yaaniq_session"]
    client.cookies.clear()
    return {"Cookie": "yaaniq_session=" + token}


def slot(station, start=10):
    day = (datetime.now(IST) + timedelta(days=1)).date().isoformat()
    return dict(station=station, start=start, day=day, hours=2)


def test_explore_and_accounts(market):
    assert market.get("/").status_code == 200
    assert len(market.get("/api/market").json()["stations"]) == 8
    assert market.post("/api/bookings", json=slot(1)).status_code == 401
    auth = register(market, "driver")
    assert market.post("/api/bookings", json=slot(2), headers=auth).status_code == 403
    assert (
        market.post("/api/bookings", json=slot(1, 22), headers=auth).status_code == 409
    )
    assert market.post("/api/bookings", json=slot(1), headers=auth).status_code == 201
    market.post("/api/logout", headers=auth)
    assert market.get("/api/market", headers=auth).json()["user"] is None
    market.post(
        "/api/account/login", json={"name": "driver", "password": "example-only"}
    )
    assert market.get("/api/market").json()["bookings"][0]["amount"] == 130


def test_host_approval(market):
    host, a, b = [register(market, name) for name in ("host", "anya", "rohan")]
    payload = dict(
        title="Demo Court", area=0, plug="Type 2", kw=7.4, price=40, opens=7, closes=20
    )
    key = market.post("/api/stations", json=payload, headers=host).json()["id"]
    pause = f"/api/stations/{key}/pause"
    assert market.post(pause, headers=a).status_code == 404
    assert market.post("/api/bookings", json=slot(key), headers=host).status_code == 403
    bookings = [
        market.post("/api/bookings", json=slot(key), headers=h).json() for h in (a, b)
    ]
    assert all(row["status"] == "Requested" for row in bookings)
    assert len(market.get("/api/market", headers=a).json()["bookings"]) == 1
    first, second = [f"/api/bookings/{row['id']}" for row in bookings]
    assert market.post(first + "/accept", headers=a).status_code == 403
    assert market.post(first + "/accept", headers=host).status_code == 200
    assert market.post(second + "/accept", headers=host).status_code == 409
    assert (
        market.get("/api/market", headers=b).json()["bookings"][0]["status"]
        == "Declined"
    )
    assert market.post(first + "/cancel", headers=b).status_code == 403
    assert market.post(first + "/cancel", headers=a).status_code == 200
    assert market.post("/api/bookings", json=slot(key), headers=b).status_code == 201
    assert market.post(pause, headers=host).status_code == 200
    assert (
        market.post("/api/bookings", json=slot(key, 14), headers=a).status_code == 409
    )


def test_concurrent_reservations(market):
    actors = [register(market, name) for name in ("first", "second")]

    def reserve(actor):
        return market.post("/api/bookings", json=slot(1), headers=actor).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(reserve, actors)) == [201, 409]
    assert (
        market.post("/api/bookings", json=slot(1, 11), headers=actors[0]).status_code
        == 409
    )
    assert (
        market.post("/api/bookings", json=slot(1, 12), headers=actors[0]).status_code
        == 201
    )


def test_concurrent_host_approvals(market):
    host, a, b = [register(market, name) for name in ("host", "anya", "rohan")]
    listing = dict(
        title="Demo Court", area=0, plug="Type 2", kw=7.4, price=60, opens=7, closes=20
    )
    key = market.post("/api/stations", json=listing, headers=host).json()["id"]
    ids = [
        market.post("/api/bookings", json=slot(key, start), headers=actor).json()["id"]
        for actor, start in [(a, 10), (b, 11)]
    ]

    def accept(booking):
        return market.post(f"/api/bookings/{booking}/accept", headers=host).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(accept, ids)) == [200, 409]
    history = market.get("/api/market", headers=host).json()["bookings"]
    assert sorted(row["status"] for row in history) == ["Confirmed", "Declined"]
    for actor, booking in zip([a, b], ids):
        result = market.get("/api/market", headers=actor).json()
        assert [note["booking_id"] for note in result["notifications"]] == [booking]
