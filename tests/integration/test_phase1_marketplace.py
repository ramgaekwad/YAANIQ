"""Integration tests for Phase 0/Phase 1 marketplace behaviors, regressions R1-R3, and smoke checks."""

from datetime import datetime, timedelta
import sqlite3

from fastapi.testclient import TestClient
import pytest

from backend.app.core.config import IST
from backend.app.core.security import hash_password
from backend.market import create_market


@pytest.fixture
def env(tmp_path):
    current = [datetime(2026, 12, 17, 10, 0, tzinfo=IST)]
    db_path = tmp_path / "market_test.db"

    def clock():
        return current[0]

    with TestClient(create_market(db_path, clock=clock)) as client:
        yield client, db_path, current


def authenticate(
    client: TestClient, name: str, password: str, action: str
) -> dict[str, str]:
    res = client.post(
        f"/api/account/{action}", json={"name": name, "password": password}
    )
    assert res.status_code == 200
    token = client.cookies["yaaniq_session"]
    client.cookies.clear()
    return {"Cookie": "yaaniq_session=" + token}


def register(client, name, password="example-only"):
    return authenticate(client, name, password, "register")


def login(client, name):
    return authenticate(client, name, "example-only", "login")


def full_week(
    opens: int = 0,
    closes: int = 24,
    overrides: dict[int, tuple[int, int, bool]] | None = None,
):
    overrides = overrides or {}
    days = []
    for wd in range(7):
        o, c, cl = overrides.get(wd, (opens, closes, False))
        days.append({"weekday": wd, "opens": o, "closes": c, "closed": cl})
    return days


def test_browser_assets_and_initial_market_smoke(env):
    client, _, _ = env
    page = client.get("/")
    assert page.status_code == 200
    assert "<title>YAANIQ" in page.text
    assert client.get("/openapi.json").json()["info"]["title"] == "YAANIQ Charging"
    js = client.get("/market.js")
    assert js.status_code == 200 and "const paths" in js.text
    css = client.get("/style.css")
    assert css.status_code == 200 and ".spot" in css.text
    market = client.get("/api/market")
    assert market.status_code == 200
    assert len(market.json()["stations"]) == 8


def test_session_tokens_stored_hashed_and_demo_host_security(env):
    client, db_path, _ = env
    auth = register(client, "alice")
    raw_token = auth["Cookie"].split("=", 1)[1]

    # Reserved system account demo_host cannot be registered or logged into.
    assert (
        client.post(
            "/api/account/register",
            json={"name": "demo_host", "password": "example-only"},
        ).status_code
        == 409
    )
    assert (
        client.post(
            "/api/account/login", json={"name": "demo_host", "password": "example-only"}
        ).status_code
        == 401
    )

    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    tokens = [r["token"] for r in conn.execute("SELECT token FROM sessions").fetchall()]
    assert raw_token not in tokens
    assert len(tokens) == 1 and len(tokens[0]) == 64

    demo_host = conn.execute(
        "SELECT id, is_system FROM users WHERE name='demo_host'"
    ).fetchone()
    assert demo_host is not None and demo_host["is_system"] == 1
    homes = conn.execute(
        "SELECT owner, instant FROM stations WHERE kind='Home'"
    ).fetchall()
    assert len(homes) == 5
    assert all(h["owner"] == demo_host["id"] and h["instant"] == 1 for h in homes)
    conn.close()


def test_legacy_db_upgrade_does_not_transfer_seeded_homes_to_existing_demo_host(
    tmp_path,
):
    db_path = tmp_path / "legacy.db"
    conn = sqlite3.connect(db_path)
    conn.executescript(
        """
        CREATE TABLE users(id INTEGER PRIMARY KEY, name TEXT UNIQUE COLLATE NOCASE, salt BLOB, digest BLOB);
        CREATE TABLE sessions(token TEXT PRIMARY KEY, uid INTEGER REFERENCES users, expires INTEGER);
        CREATE TABLE stations(id INTEGER PRIMARY KEY, owner INTEGER REFERENCES users, title TEXT, area INTEGER,
         plug TEXT, kw REAL, price INTEGER, kind TEXT, opens INTEGER, closes INTEGER, enabled INTEGER DEFAULT 1);
        CREATE TABLE bookings(id INTEGER PRIMARY KEY, driver INTEGER REFERENCES users, station INTEGER REFERENCES stations,
         day TEXT, start INTEGER, end INTEGER, amount INTEGER, status TEXT);
        """
    )
    salt, digest = hash_password("legacy-user-pass")
    conn.execute(
        "INSERT INTO users(id, name, salt, digest) VALUES(1, 'demo_host', ?, ?)",
        (salt, digest),
    )
    conn.execute(
        "INSERT INTO stations(id, owner, title, area, plug, kw, price, kind, opens, closes) VALUES(1, NULL, 'Gulmohar Residency', 0, 'Type 2', 7.4, 65, 'Home', 7, 23)"
    )
    conn.commit()
    conn.close()

    with TestClient(create_market(db_path)) as client:
        # Legacy non-system demo_host user can still log in, but does NOT get ownership of seeded home 1.
        login = client.post(
            "/api/account/login",
            json={"name": "demo_host", "password": "legacy-user-pass"},
        )
        assert login.status_code == 200
        stations = {s["id"]: s for s in client.get("/api/market").json()["stations"]}
        assert stations[1]["mine"] == 0
        assert stations[1]["instant"] == 1


@pytest.mark.parametrize("buffer_minutes", [15, 30])
def test_r1_cross_midnight_buffer_conflicts_forward_reverse_and_pending(
    env, buffer_minutes
):
    client, _, _ = env
    host = register(client, "host_r1")
    d1 = register(client, "driver_r1a")
    d2 = register(client, "driver_r1b")

    sid = client.post(
        "/api/stations",
        json={
            "title": "All Night Spot",
            "area": 0,
            "plug": "Type 2",
            "kw": 7.4,
            "price": 60,
            "opens": 0,
            "closes": 24,
            "buffer_minutes": buffer_minutes,
        },
        headers=host,
    ).json()["id"]

    # Both drivers request adjacent slots across midnight before either is accepted.
    r_dec18 = client.post(
        "/api/bookings",
        json={"station": sid, "day": "2026-12-18", "start": 23, "hours": 1},
        headers=d1,
    )
    r_dec19 = client.post(
        "/api/bookings",
        json={"station": sid, "day": "2026-12-19", "start": 0, "hours": 1},
        headers=d2,
    )
    assert r_dec18.status_code == 201 and r_dec19.status_code == 201

    # Confirming Dec 18 23-24 auto-declines Dec 19 00-01 and blocks new Dec 19 00-01 requests.
    assert (
        client.post(
            f"/api/bookings/{r_dec18.json()['id']}/accept", headers=host
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/bookings/{r_dec19.json()['id']}/accept", headers=host
        ).status_code
        == 409
    )
    assert (
        client.post(
            "/api/bookings",
            json={"station": sid, "day": "2026-12-19", "start": 0, "hours": 1},
            headers=d2,
        ).status_code
        == 409
    )
    # 01:00 on Dec 19 satisfies the 15m/30m buffer after 00:00.
    assert (
        client.post(
            "/api/bookings",
            json={"station": sid, "day": "2026-12-19", "start": 1, "hours": 1},
            headers=d2,
        ).status_code
        == 201
    )

    # Reversed order on a fresh 00-24 home: confirm Dec 19 00-01 first, then Dec 18 23-24 must fail.
    sid2 = client.post(
        "/api/stations",
        json={
            "title": "All Night Reverse",
            "area": 1,
            "plug": "Type 2",
            "kw": 7.4,
            "price": 60,
            "opens": 0,
            "closes": 24,
            "buffer_minutes": buffer_minutes,
        },
        headers=host,
    ).json()["id"]
    rev = client.post(
        "/api/bookings",
        json={"station": sid2, "day": "2026-12-19", "start": 0, "hours": 1},
        headers=d1,
    )
    assert rev.status_code == 201
    assert (
        client.post(
            f"/api/bookings/{rev.json()['id']}/accept", headers=host
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/api/bookings",
            json={"station": sid2, "day": "2026-12-18", "start": 23, "hours": 1},
            headers=d2,
        ).status_code
        == 409
    )


def test_r1_zero_buffer_allows_cross_midnight_adjacency(env):
    client, _, _ = env
    host = register(client, "host_z")
    d1 = register(client, "driver_z1")
    sid = client.post(
        "/api/stations",
        json={
            "title": "Zero Buffer Spot",
            "area": 0,
            "plug": "Type 2",
            "kw": 7.4,
            "price": 60,
            "opens": 0,
            "closes": 24,
            "buffer_minutes": 0,
        },
        headers=host,
    ).json()["id"]
    b1 = client.post(
        "/api/bookings",
        json={"station": sid, "day": "2026-12-18", "start": 23, "hours": 1},
        headers=d1,
    )
    assert b1.status_code == 201
    assert (
        client.post(f"/api/bookings/{b1.json()['id']}/accept", headers=host).status_code
        == 200
    )
    b2 = client.post(
        "/api/bookings",
        json={"station": sid, "day": "2026-12-19", "start": 0, "hours": 1},
        headers=d1,
    )
    assert b2.status_code == 201


def test_r2_incompatible_edits_and_blackouts_blocked_while_price_change_succeeds(env):
    client, _, _ = env
    host = register(client, "host_r2")
    driver = register(client, "driver_r2")

    sid = client.post(
        "/api/stations",
        json={
            "title": "Spec Guard Bay",
            "area": 2,
            "plug": "Type 2",
            "kw": 7.4,
            "price": 60,
            "opens": 7,
            "closes": 22,
        },
        headers=host,
    ).json()["id"]

    req = client.post(
        "/api/bookings",
        json={"station": sid, "day": "2026-12-18", "start": 10, "hours": 2},
        headers=driver,
    )
    assert req.status_code == 201
    bid = req.json()["id"]
    assert client.post(f"/api/bookings/{bid}/accept", headers=host).status_code == 200

    # Changing plug, kW, area, or adding a blackout on Dec 18 fails with 409 and preserves listing.
    bad_plug = client.patch(f"/api/stations/{sid}", json={"plug": "CCS2"}, headers=host)
    assert bad_plug.status_code == 409 and "1 live booking" in bad_plug.json()["detail"]

    assert (
        client.patch(f"/api/stations/{sid}", json={"kw": 22}, headers=host).status_code
        == 409
    )
    assert (
        client.patch(f"/api/stations/{sid}", json={"area": 4}, headers=host).status_code
        == 409
    )

    bad_blackout = client.put(
        f"/api/stations/{sid}/schedule",
        json={"days": full_week(7, 22), "blackouts": ["2026-12-18"]},
        headers=host,
    )
    assert bad_blackout.status_code == 409

    # Harmless price edit succeeds and keeps existing booking quote frozen at ₹120 and plug Type 2.
    assert (
        client.patch(
            f"/api/stations/{sid}", json={"price": 90}, headers=host
        ).status_code
        == 200
    )
    market = client.get("/api/market", headers=driver).json()
    st = next(s for s in market["stations"] if s["id"] == sid)
    assert st["plug"] == "Type 2" and st["price"] == 90
    booking = next(b for b in market["bookings"] if b["id"] == bid)
    assert (
        booking["amount"] == 120
        and booking["plug"] == "Type 2"
        and booking["price"] == 60
    )


def test_r3_patch_preserves_weekday_overrides_and_blackouts_until_explicit_reset(env):
    client, _, _ = env
    host = register(client, "host_r3")

    sid = client.post(
        "/api/stations",
        json={
            "title": "Override Bay",
            "area": 0,
            "plug": "Type 2",
            "kw": 7.4,
            "price": 60,
            "opens": 0,
            "closes": 24,
        },
        headers=host,
    ).json()["id"]

    # Incomplete PUT schedule rejected with 422.
    assert (
        client.put(
            f"/api/stations/{sid}/schedule",
            json={
                "days": [{"weekday": 4, "opens": 9, "closes": 17, "closed": False}],
                "blackouts": [],
            },
            headers=host,
        ).status_code
        == 422
    )

    # Set Friday (4) to 09-17, Saturday (5) closed, and a blackout date.
    assert (
        client.put(
            f"/api/stations/{sid}/schedule",
            json={
                "days": full_week(0, 24, {4: (9, 17, False), 5: (0, 24, True)}),
                "blackouts": ["2026-12-25"],
            },
            headers=host,
        ).status_code
        == 200
    )

    # 1) Price alone preserves Friday 09-17, Saturday closed, and blackouts.
    assert (
        client.patch(
            f"/api/stations/{sid}", json={"price": 75}, headers=host
        ).status_code
        == 200
    )
    # 2) Resending unchanged defaults (opens=0, closes=24) preserves Friday 09-17.
    assert (
        client.patch(
            f"/api/stations/{sid}",
            json={"price": 80, "opens": 0, "closes": 24},
            headers=host,
        ).status_code
        == 200
    )
    # 3) Changing default hours (06-22) updates inherited days only; Friday & Saturday overrides stay intact.
    assert (
        client.patch(
            f"/api/stations/{sid}", json={"opens": 6, "closes": 22}, headers=host
        ).status_code
        == 200
    )

    st = next(
        s
        for s in client.get("/api/market", headers=host).json()["stations"]
        if s["id"] == sid
    )
    sched = {d["weekday"]: d for d in st["schedule"]}
    assert (sched[0]["opens"], sched[0]["closes"], sched[0]["closed"]) == (6, 22, False)
    assert (sched[4]["opens"], sched[4]["closes"], sched[4]["closed"]) == (9, 17, False)
    assert sched[5]["closed"] is True
    assert st["blackouts"] == ["2026-12-25"]

    # 4) Explicit reset_schedule resets all weekdays to the listing defaults.
    assert (
        client.patch(
            f"/api/stations/{sid}",
            json={"opens": 6, "closes": 22, "reset_schedule": True},
            headers=host,
        ).status_code
        == 200
    )
    st_after = next(
        s
        for s in client.get("/api/market", headers=host).json()["stations"]
        if s["id"] == sid
    )
    assert all(
        (d["opens"], d["closes"], d["closed"], d["overridden"]) == (6, 22, False, False)
        for d in st_after["schedule"]
    )


def test_due_bookings_expire_automatically_so_archive_is_not_blocked_forever(env):
    client, _, current = env
    host = register(client, "host_exp")
    driver = register(client, "driver_exp")

    sid = client.post(
        "/api/stations",
        json={
            "title": "Expiry Bay",
            "area": 3,
            "plug": "Type 2",
            "kw": 7.4,
            "price": 100,
            "opens": 8,
            "closes": 20,
        },
        headers=host,
    ).json()["id"]

    # Request Dec 18 10:00-12:00 and confirm it; request 14:00-15:00 and leave Requested.
    b_conf = client.post(
        "/api/bookings",
        json={"station": sid, "day": "2026-12-18", "start": 10, "hours": 2},
        headers=driver,
    ).json()["id"]
    assert (
        client.post(f"/api/bookings/{b_conf}/accept", headers=host).status_code == 200
    )
    b_req = client.post(
        "/api/bookings",
        json={"station": sid, "day": "2026-12-18", "start": 14, "hours": 1},
        headers=driver,
    ).json()["id"]

    # While still Dec 17 10:00, archive is blocked.
    assert client.delete(f"/api/stations/{sid}", headers=host).status_code == 409

    # Advance clock to Dec 18 12:00: b_conf ended (12:00), b_req still starts at 14:00 -> still blocks archive.
    current[0] = datetime(2026, 12, 18, 12, 0, tzinfo=IST)
    # Both original sessions are now 26 hours old.
    host = login(client, "host_exp")
    driver = login(client, "driver_exp")
    assert client.delete(f"/api/stations/{sid}", headers=host).status_code == 409

    # Advance clock to Dec 18 14:00: both are now Expired -> archive succeeds.
    current[0] = datetime(2026, 12, 18, 14, 0, tzinfo=IST)
    assert client.delete(f"/api/stations/{sid}", headers=host).status_code == 200
    bookings = {
        b["id"]: b for b in client.get("/api/market", headers=driver).json()["bookings"]
    }
    assert bookings[b_conf]["status"] == "Expired"
    assert bookings[b_req]["status"] == "Expired"


def test_expiry_persists_in_db_immediately_even_when_late_approval_is_rejected(env):
    client, db_path, current = env
    host = register(client, "host_late")
    driver = register(client, "driver_late")

    sid = client.post(
        "/api/stations",
        json={
            "title": "Late Accept Bay",
            "area": 0,
            "plug": "Type 2",
            "kw": 7.4,
            "price": 60,
            "opens": 8,
            "closes": 20,
        },
        headers=host,
    ).json()["id"]

    # At 10:00 IST on Dec 17, driver requests an 11:00-12:00 booking.
    req = client.post(
        "/api/bookings",
        json={"station": sid, "day": "2026-12-17", "start": 11, "hours": 1},
        headers=driver,
    )
    assert req.status_code == 201
    bid = req.json()["id"]

    # Clock reaches 11:00 IST -> host attempts approval -> rejected with 409.
    current[0] = datetime(2026, 12, 17, 11, 0, tzinfo=IST)
    assert client.post(f"/api/bookings/{bid}/accept", headers=host).status_code == 409

    # Check SQLite immediately (before any /api/market refresh): status must already be Expired.
    conn = sqlite3.connect(db_path)
    status = conn.execute("SELECT status FROM bookings WHERE id=?", (bid,)).fetchone()[
        0
    ]
    notes = conn.execute(
        "SELECT message FROM notifications WHERE booking_id=?", (bid,)
    ).fetchall()
    conn.close()
    assert status == "Expired"
    assert any("expired" in row[0].lower() for row in notes)


def test_validation_boundaries_and_notifications(env):
    client, _, _ = env
    host = register(client, "host_v")
    driver = register(client, "driver_v")

    # Static validation (422): invalid kw, invalid price, invalid buffer, closes <= opens.
    base = {
        "title": "Valid Spot",
        "area": 0,
        "plug": "Type 2",
        "kw": 7.4,
        "price": 60,
        "opens": 8,
        "closes": 20,
    }
    for bad in (
        {"kw": 0},
        {"kw": 351},
        {"price": 0},
        {"price": 5001},
        {"buffer_minutes": 10},
        {"opens": 20, "closes": 20},
    ):
        assert (
            client.post("/api/stations", json=base | bad, headers=host).status_code
            == 422
        )

    sid = client.post(
        "/api/stations", json=base | {"buffer_minutes": 15}, headers=host
    ).json()["id"]

    # Day +8 returns 409; day +7 succeeds.
    assert (
        client.post(
            "/api/bookings",
            json={
                "station": sid,
                "day": (datetime(2026, 12, 17, tzinfo=IST) + timedelta(days=8))
                .date()
                .isoformat(),
                "start": 10,
                "hours": 1,
            },
            headers=driver,
        ).status_code
        == 409
    )
    b_day7 = client.post(
        "/api/bookings",
        json={"station": sid, "day": "2026-12-24", "start": 10, "hours": 1},
        headers=driver,
    )
    assert b_day7.status_code == 201

    # Pause declines pending request and notifies driver; read / read-all work cleanly.
    assert client.post(f"/api/stations/{sid}/pause", headers=host).status_code == 200
    notes = client.get("/api/notifications", headers=driver).json()["notifications"]
    assert any("paused" in n["message"] for n in notes)
    assert (
        client.post(
            f"/api/notifications/{notes[0]['id']}/read", headers=driver
        ).status_code
        == 200
    )
    assert client.post("/api/notifications/read-all", headers=driver).status_code == 200
    assert all(
        n["read_at"] is not None
        for n in client.get("/api/notifications", headers=driver).json()[
            "notifications"
        ]
    )


@pytest.mark.parametrize("source", ["register", "login"])
def test_session_deadline_and_replay(env, source):
    client, _, current = env
    # Deliberately independent of the machine's wall clock.
    current[0] = datetime(2001, 1, 1, 10, 30, tzinfo=IST)
    session = register(client, "clock_user")
    if source == "login":
        current[0] += timedelta(hours=3)
        session = login(client, "clock_user")

    deadline = current[0] + timedelta(hours=24)
    current[0] = deadline - timedelta(microseconds=1)
    assert client.get("/api/notifications", headers=session).status_code == 200
    assert client.get("/api/market", headers=session).json()["user"] == "clock_user"

    for current[0] in (deadline, deadline + timedelta(seconds=1)):
        assert_signed_out(client, session)
    renewed = login(client, "clock_user")
    assert renewed != session
    assert client.get("/api/notifications", headers=renewed).status_code == 200
    assert_signed_out(client, session)


def assert_signed_out(client, headers):
    market = client.get("/api/market", headers=headers).json()
    assert market["user"] is None
    assert market["notifications"] == market["bookings"] == []
    assert not any(s["mine"] for s in market["stations"])
    assert client.get("/api/notifications", headers=headers).status_code == 401
    assert (
        client.post("/api/notifications/read-all", headers=headers).status_code == 401
    )
    assert client.post("/api/stations/1/pause", headers=headers).status_code == 401
    assert (
        client.post(
            "/api/bookings",
            headers=headers,
            json={"station": 1, "day": market["now"][:10], "start": 15, "hours": 1},
        ).status_code
        == 401
    )


def test_logout_revokes_only_presented_token(env):
    client, _, _ = env
    first = register(client, "two_devices")
    second = login(client, "two_devices")
    response = client.post("/api/logout", headers=first)
    assert response.status_code == 200
    assert "Max-Age=0" in response.headers["set-cookie"]
    assert_signed_out(client, first)
    assert client.get("/api/notifications", headers=second).status_code == 200


def test_anonymous_and_invalid_cookie(env):
    client, _, _ = env
    assert_signed_out(client, {})
    assert_signed_out(client, {"Cookie": "yaaniq_session=unknown"})


def test_account_validation_and_distinct_salts(env):
    client, db_path, _ = env
    register(client, "First")
    register(client, "Second")
    assert (
        client.post(
            "/api/account/register", json={"name": "FIRST", "password": "example-only"}
        ).status_code
        == 409
    )
    for password in ("1234567", "x" * 129):
        assert (
            client.post(
                "/api/account/register", json={"name": "third", "password": password}
            ).status_code
            == 422
        )
    assert (
        client.post(
            "/api/account/login", json={"name": "first", "password": "wrong-password"}
        ).status_code
        == 401
    )
    with sqlite3.connect(db_path) as conn:
        rows = conn.execute(
            "SELECT salt, digest FROM users WHERE is_system=0"
        ).fetchall()
    conn.close()
    assert len(rows) == 2
    assert rows[0][0] != rows[1][0]
    assert rows[0][1] != rows[1][1]


def test_owner_controls_and_booking_boundaries(env):
    client, _, _ = env
    host, driver = register(client, "host"), register(client, "driver")
    listing = dict(
        title="Demo Court",
        area=0,
        plug="Type 2",
        kw=350,
        price=5000,
        opens=7,
        closes=20,
    )
    for bad in ({"plug": "other"}, {"area": -1}, {"area": 8}, {"closes": 25}):
        assert (
            client.post("/api/stations", json=listing | bad, headers=host).status_code
            == 422
        )
    key = client.post("/api/stations", json=listing, headers=host).json()["id"]
    path = f"/api/stations/{key}"
    schedule = dict(days=full_week(7, 20), blackouts=[])
    assert (
        client.put(path + "/schedule", json=schedule, headers=driver).status_code == 404
    )
    assert client.patch(path, json={"price": 1}, headers=driver).status_code == 404
    assert client.delete(path, headers=driver).status_code == 404
    for action in ("pause", "resume"):
        assert client.post(path + "/" + action, headers=driver).status_code == 404
    slot = dict(station=key, day="2026-12-18", start=16, hours=4)
    for invalid in (
        {"hours": 0},
        {"hours": 5},
        {"hours": 1.5},
        {"price": 1},
        {"amount": 1},
    ):
        assert (
            client.post(
                "/api/bookings", json=slot | invalid, headers=driver
            ).status_code
            == 422
        )
    assert (
        client.post(
            "/api/bookings", json=slot | {"start": 17}, headers=driver
        ).status_code
        == 409
    )
    booking = client.post("/api/bookings", json=slot, headers=driver).json()["id"]
    assert (
        client.post(f"/api/bookings/{booking}/accept", headers=host).status_code == 200
    )
    pending = client.post("/api/bookings", json=slot | {"start": 12}, headers=driver)
    assert pending.status_code == 201
    for action in ("pause", "resume"):
        assert client.post(path + "/" + action, headers=host).status_code == 200
    result = client.get("/api/market", headers=driver).json()
    assert [b["status"] for b in result["bookings"]] == ["Declined", "Confirmed"]
    assert result["bookings"][1]["amount"] == 20000
    note = result["notifications"][0]["id"]
    assert (
        client.post(f"/api/notifications/{note}/read", headers=host).status_code == 404
    )
    assert client.delete(path, headers=host).status_code == 409


def test_location_fields_stay_out_of_titles_and_validation_errors(env):
    client, path, _ = env
    host = register(client, "privacy_host")
    listing = dict(
        title="Demo Court", area=0, plug="Type 2", kw=7.4, price=60, opens=7, closes=20
    )
    sid = client.post("/api/stations", json=listing, headers=host).json()["id"]
    for field, value in [
        ("title", "Flat 23, Example Road"),
        ("title", "Demo gate B"),
        ("title", "18.512345, 73.812345"),
        ("title", "A-103 Example Court"),
        ("title", "18.54, 73.89"),
        ("title", "Call 99999 99999"),
        ("title", "फ्लॅट १२३"),
        ("address", "Example Street"),
        ("lat", 18.512345),
    ]:
        update = {field: value}
        for response in (
            client.post("/api/stations", headers=host, json=listing | update),
            client.patch(f"/api/stations/{sid}", headers=host, json=update),
        ):
            assert response.status_code == 422
            assert str(value) not in response.text
    with sqlite3.connect(path) as db:
        assert (
            db.execute("SELECT title FROM stations WHERE id=?", (sid,)).fetchone()[0]
            == "Demo Court"
        )


def test_legacy_private_title_hidden_from_listings_bookings_and_alerts(env):
    client, path, _ = env
    driver = register(client, "privacy_driver")
    legacy = "Flat 42, Example Road"
    with sqlite3.connect(path) as db:
        db.execute("UPDATE stations SET title=? WHERE id=1", (legacy,))
    client.post(
        "/api/bookings",
        headers=driver,
        json=dict(station=1, day="2026-12-18", start=10, hours=1),
    ).raise_for_status()
    for surface in ("/api/market", "/api/discovery", "/api/notifications"):
        response = client.get(surface, headers=driver)
        response.raise_for_status()
        assert response.headers["Cache-Control"] == "no-store"
        assert legacy not in response.text
        assert "Demo charger" in response.text


def test_station_photo(env):
    from base64 import b64encode
    from io import BytesIO
    from PIL import Image

    client, _, _ = env
    host = register(client, "photohost")
    other = register(client, "otherhost")

    def picture(color):
        stream = BytesIO()
        img = Image.new("RGB", (96, 60), color)
        exif = Image.Exif()
        exif[270] = "private metadata"
        img.save(stream, "JPEG", exif=exif)
        return b64encode(stream.getvalue()).decode()

    station = dict(
        title="Photo Court", area=1, plug="Type 2", kw=7.4, price=60, opens=8, closes=20
    )
    assert (
        client.post(
            "/api/stations", headers=host, json=dict(station, photo="not a photo")
        ).status_code
        == 422
    )
    res = client.post(
        "/api/stations", headers=host, json=dict(station, photo=picture("blue"))
    )
    assert res.status_code == 201
    key = res.json()["id"]
    path = f"/api/stations/{key}"
    url = path + "/photo"

    def revision():
        return next(
            s["photo_revision"]
            for s in client.get("/api/market").json()["stations"]
            if s["id"] == key
        )

    original = revision()
    photo = client.get(url)
    assert photo.headers["content-type"] == "image/jpeg"
    assert not Image.open(BytesIO(photo.content)).getexif()
    assert client.patch(path, headers=other, json={"photo": None}).status_code == 404
    assert client.patch(path, headers=host, json={"price": 72}).status_code == 200
    assert revision() == original
    assert (
        client.patch(path, headers=host, json={"photo": picture("red")}).status_code
        == 200
    )
    assert revision() != original and client.get(url).content != photo.content
    assert client.post(path + "/pause", headers=host).status_code == 200
    assert client.get(url).status_code == 404
    assert client.get(url, headers=host).status_code == 200
    assert client.patch(path, headers=host, json={"photo": None}).status_code == 200
    assert client.get(url, headers=host).status_code == 404
