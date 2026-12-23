"""Public Pune discovery contract on the default SQLite demo."""

from datetime import datetime

from fastapi.testclient import TestClient

from backend.market import IST, create_market


def test_neighbourhood_search(tmp_path):
    now = datetime(2026, 12, 24, 9, tzinfo=IST)
    with TestClient(create_market(tmp_path / "geo.db", lambda: now)) as c:

        def lookup(**params):
            response = c.get("/api/discovery", params=params)
            response.raise_for_status()
            assert response.headers["cache-control"] == "no-store"
            return response.json()["items"]

        local = lookup(area=0, day="2026-12-24", start=10, hours=2)
        assert len(local) == 1 and local[0]["estimated_inr"] == 130
        station = next(
            s
            for s in c.get("/api/market").json()["stations"]
            if s["id"] == local[0]["station"]
        )
        assert (
            station["public_point"]
            == local[0]["public_point"]
            == {"lat": 18.54, "lon": 73.89}
        )
        assert local[0]["starts"] == [10] and local[0]["precision"] == "neighbourhood"
        nearby = lookup(area=0, radius_km=2)
        assert nearby == lookup(lat=18.54, lon=73.89, radius_km=2)
        assert len(nearby) > 1 and nearby[0]["distance_km"] == 0
        assert all(r["distance_km"] <= 2 for r in nearby)
        assert all("driver" not in r and "owner" not in r for r in nearby)
        assert not lookup(day="2026-12-24", start=9)
        assert not lookup(area=0, plug="CCS2")
        assert not lookup(area=0, min_kw=8)
        assert not lookup(area=0, max_price=64)
        for params in [
            dict(area=8),
            dict(radius_km=10),
            dict(lat=0),
            dict(start=10),
            dict(area=1, radius_km=51),
            dict(lon=181, lat=0, radius_km=1),
        ]:
            assert c.get("/api/discovery", params=params).status_code == 422
        c.post(
            "/api/account/register", json={"name": "driver", "password": "fictional"}
        ).raise_for_status()
        slot = dict(day="2026-12-24", start=10, hours=2)
        c.post("/api/bookings", json=slot | dict(station=1)).raise_for_status()
        assert not lookup(area=0, **slot)
        assert lookup(area=0, **(slot | dict(start=12)))
