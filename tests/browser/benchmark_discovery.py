"""Opt-in real HTTP load check using the loopback server and disposable PostGIS."""

from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
import json
from math import ceil
from statistics import median
from time import perf_counter
from urllib.parse import urlsplit

import pytest


def populate(repo, first, last):
    with repo.connect() as db:
        db.execute(
            """INSERT INTO stations(title,area,price,kind,plug,kw,buffer_minutes,opens,closes)
            SELECT 'Sample',mod(i,8),60,'Home','Type 2',7,0,7,22
            FROM generate_series(?::int,?::int) i""",
            (first, last),
        )
        # One in ten matches has a conflicting booking. The fixture starts with eight listings.
        db.execute(
            """INSERT INTO bookings(driver,station,unit_id,connector_id,starts_at,ends_at,amount,status)
            SELECT 1,u.station,u.unit_id,c.connector_id,
                   '2026-12-18 10:00+05:30','2026-12-18 11:00+05:30',60,'Confirmed'
            FROM units u JOIN connectors c USING(unit_id)
            WHERE u.station BETWEEN ? AND ? AND mod(u.station-8,80)=0""",
            (first + 8, last + 8),
        )
        for table in ("stations", "units", "connectors", "bookings"):
            db.execute("ANALYZE " + table)


@pytest.mark.parametrize("size", [5000, 10000, 50000])
def test_discovery_load(server, trial_repo, size):
    assert trial_repo is not None, "Use the disposable PostGIS service"
    populate(trial_repo, 1, size)
    host = urlsplit(server)
    expected = set(range(16, size + 9, 8)) - set(range(88, size + 9, 80))

    def request(_):
        conn = HTTPConnection(host.hostname, host.port, timeout=120)
        try:
            start = perf_counter()
            conn.request(
                "GET",
                "/api/discovery?area=0&radius_km=0.5&plug=Type%202&day=2026-12-18&start=10&hours=1",
            )
            response = conn.getresponse()
            body = response.read()
            elapsed = (perf_counter() - start) * 1000
        finally:
            conn.close()
        assert response.status == 200
        items = json.loads(body)["items"]
        assert len(items) == len(expected) + 1
        assert {item["station"] for item in items} == expected | {1}
        assert all(item["starts"] == [10] for item in items)
        return elapsed

    warmup = request(0)
    print(f"\n{size} warmup_ms={warmup:.1f}", flush=True)
    with ThreadPoolExecutor(4) as pool:
        start = perf_counter()
        times = sorted(pool.map(request, range(20)))
        duration = perf_counter() - start
    print(
        f"{size} matches={len(expected) + 1} median_ms={median(times):.1f} p95_ms={times[ceil(0.95 * len(times)) - 1]:.1f} max_ms={max(times):.1f} rps={len(times) / duration:.2f}",
        flush=True,
    )
