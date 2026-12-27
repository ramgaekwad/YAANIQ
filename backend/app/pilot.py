"""T13. Run a deterministic fictional journey and restore drill in a private directory."""

from base64 import b64encode
from contextlib import closing
from datetime import datetime
import json
import os
from pathlib import Path
import secrets
import sqlite3
from tempfile import TemporaryDirectory
from uuid import uuid4

from fastapi.testclient import TestClient

from .core.config import IST, ROOT
from .factory import create_market_app
from .repo.deliveries import drain
from .repo.market_repo import MarketRepo
from .repo.migrations import validate_schema
from .repo.moderation import provision
from .restore_reviews import restore

START = datetime(2026, 12, 25, 9, tzinfo=IST)
END = START.replace(hour=11, minute=45)
PRESERVED = (
    "stations",
    "station_photos",
    "station_schedules",
    "station_blackouts",
    "bookings",
    "charging_sessions",
    "session_history",
    "notifications",
    "listing_holds",
    "moderation_deliveries",
    "operation_receipts",
    "moderation_receipts",
    "visit_receipts",
)


def require(condition, step):
    if not condition:
        raise RuntimeError(f"Rehearsal stopped at {step}. Defer the pilot.")


def post(client, headers, path, body=None, expected=200):
    response = client.post(
        "/api/" + path,
        headers=headers | {"Idempotency-Key": str(uuid4())},
        json=body if body is not None else {},
    )
    require(
        response.status_code == expected,
        f"{path.split('/')[0]} HTTP {response.status_code}",
    )
    return response.json()


def credentials(name):
    return dict(name=name, password="fictional-only")


def exercise(path, *, staging=False):
    now = START
    repo = MarketRepo(path)
    # Freeze delivery only for the snapshot drill. Browser staging has a live worker.
    app = create_market_app(
        path, clock=lambda: now, staging=staging, delivery_worker=staging
    )
    origin = "https://127.0.0.1:8443"
    cookie = app.state.cookie_name
    with TestClient(app, base_url=origin, headers={"Origin": origin}) as client:
        actors = {}
        for name in ("host", "driver", "second", "support", "reviewer"):
            post(client, {}, "account/register", credentials(name))
            actors[name] = {"Cookie": cookie + "=" + client.cookies[cookie]}
            client.cookies.clear()
        host, driver = actors["host"], actors["driver"]
        with repo.connect(write=True) as db:
            provision(db, now, "support", "support", True)
            reviewer = provision(db, now, "reviewer", "reviewer", True)
            provision(db, now, "reviewer", "evidence_reviewer", True)
        site = post(
            client,
            host,
            "stations",
            dict(
                title="Example Court",
                photo=b64encode((ROOT / "web/images/terrace.jpg").read_bytes()).decode(
                    "ascii"
                ),
                area=0,
                plug="Type 2",
                kw=7,
                price=60,
                opens=7,
                closes=22,
            ),
            201,
        )["id"]
        require(
            client.get(f"/api/stations/{site}/photo").status_code == 200,
            "published station photo",
        )
        slot = dict(station=site, day=now.date().isoformat(), start=10, hours=1)
        visits = []
        for hour in (10, 12):
            booking = post(client, driver, "bookings", dict(slot, start=hour), 201)
            ref = f"bookings/{booking['id']}"
            post(client, host, ref + "/accept")
            visits.append(ref)
        post(client, driver, "bookings", dict(slot, start=15), 201)
        conflict = post(client, actors["second"], "bookings", slot, 409)
        require("already booked" in conflict["detail"], "competing slot")

        now = START.replace(hour=10)
        code = post(client, driver, visits[0] + "/code", expected=201)
        post(
            client,
            host,
            visits[0] + "/start",
            dict(code=code["code"], version=code["version"]),
            201,
        )
        now = START.replace(hour=11)
        finished = post(client, host, visits[0] + "/complete")
        received = client.get("/api/" + visits[0] + "/summary", headers=driver)
        require(
            received.status_code == 200
            and received.json() == finished
            and finished["status"] == "Completed"
            and finished["estimated_inr"] == 60,
            "participant summaries",
        )

        now = END
        post(client, driver, visits[1] + "/code", expected=201)
        post(
            client,
            host,
            f"stations/{site}/reviews",
            dict(revision=0, permission_record="demo_permission", checklist="type2"),
        )
        report = post(
            client,
            driver,
            visits[0] + "/listing-reports",
            dict(category="wrong_connector"),
        )
        actions = f"operations/cases/{report['id']}/actions"
        post(
            client,
            actors["support"],
            actions,
            dict(action="assign", reviewer=reviewer, version=1),
        )
        post(
            client,
            actors["reviewer"],
            actions,
            dict(action="suspend", version=2, revision=0, reason="connector_mismatch"),
        )
        return actors, dict(slot, start=16)


def baseline(db):
    # This fresh database contains exactly one closed exercise window.
    requested, confirmed, checked, completed, hours, hosts = db.execute("""
        SELECT count(*), sum(confirmed), sum(checked), sum(completed),
               sum((end_hour-start_hour)*confirmed),count(distinct case when confirmed then owner end)
        FROM (SELECT b.id, b.start_hour, b.end_hour,s.owner,
              max(e.to_status='Confirmed') confirmed,max(e.to_status='Active') checked,
              max(e.to_status='Completed') completed
              FROM bookings b JOIN stations s ON b.station=s.id
              JOIN booking_events e ON e.booking_id=b.id GROUP BY b.id)
    """).fetchone()
    # The script checks one rejected competing request and one paired summary.
    return {
        "request_to_confirmation": [confirmed, requested],
        "confirmation_to_check_in": [checked, confirmed],
        "completed_walkthroughs": [completed, 1],
        "rejected_slot_conflicts": [1, requested + 1],
        "reserved_hours_per_active_host": [hours, hosts],
    }


def compare(original, recovered):
    with (
        MarketRepo(original).connect() as source,
        MarketRepo(recovered).connect() as target,
    ):
        validate_schema(target)
        for table in PRESERVED:
            sql = f"SELECT * FROM {table} ORDER BY rowid"
            require(
                source.execute(sql).fetchall() == target.execute(sql).fetchall(), table
            )
        for table in ("booking_events", "review_events", "moderation_events"):
            prior = set(map(tuple, source.execute(f"SELECT * FROM {table}")))
            require(
                prior <= set(map(tuple, target.execute(f"SELECT * FROM {table}"))),
                table,
            )
        for table in ("staff_grants", "evidence_grants", "sessions", "review_evidence"):
            require(
                source.execute(f"SELECT 1 FROM {table}").fetchone()
                and not target.execute(f"SELECT 1 FROM {table}").fetchone(),
                table,
            )
        live = "SELECT 1 FROM arrival_codes WHERE consumed_at IS NULL AND invalidated_at IS NULL"
        require(
            source.execute(live).fetchone() and not target.execute(live).fetchone(),
            "arrival revocation",
        )
        require(
            target.execute(
                "SELECT 1 FROM listing_reviews WHERE status='Invalidated'"
            ).fetchone(),
            "review cleanup",
        )
        require(
            target.execute(
                "SELECT 1 FROM report_cases WHERE outcome='suspended' AND reviewer IS NULL"
            ).fetchone(),
            "hold reassignment",
        )
        return baseline(target)


def run():
    with TemporaryDirectory(prefix="yaaniq-drill-") as directory:
        root = Path(directory)
        source, backup, candidate, recovered = [
            root / name for name in ("source", "backup", "candidate", "recovered")
        ]
        actors, slot = exercise(source)
        # Stop all writers before taking the snapshot. Break only the candidate.
        with (
            closing(sqlite3.connect(source)) as original,
            closing(sqlite3.connect(backup)) as snapshot,
            closing(sqlite3.connect(candidate)) as trial,
        ):
            original.backup(snapshot)
            validate_schema(snapshot)
            require(
                list(original.iterdump()) == list(snapshot.iterdump()),
                "snapshot comparison",
            )
            snapshot.backup(trial)
            with trial:
                trial.execute("DELETE FROM listing_holds")
            require(
                trial.execute("SELECT count(*) FROM listing_holds").fetchone()[0] == 0
                and snapshot.execute("SELECT count(*) FROM listing_holds").fetchone()[0]
                == 1,
                "candidate divergence",
            )
        restore(backup, recovered, reset_access=True, clock=lambda: END)
        metrics = compare(source, recovered)
        repo = MarketRepo(recovered)
        with TestClient(
            create_market_app(repo=repo, clock=lambda: END, delivery_worker=False),
            base_url="https://localhost",
        ) as client:
            require(
                client.get(
                    "/api/operations/cases", headers=actors["support"]
                ).status_code
                == 401,
                "old session",
            )
            post(client, {}, "account/login", credentials("support"))
            require(client.get("/api/operations/cases").status_code == 403, "old grant")
            client.cookies.clear()
            post(client, {}, "account/login", credentials("second"))
            blocked = post(client, {}, "bookings", slot, 409)
            require(blocked["detail"] == "Listing unavailable.", "held listing")
            delivered = drain(repo, lambda: END)
            require(
                delivered == 2 and drain(repo, lambda: END) == 0,
                "delivery replay",
            )
        return dict(
            fictional=True,
            decision="defer",
            window=[START.isoformat(), END.isoformat()],
            metrics=metrics,
            recovery="passed",
            queued_alerts_delivered=delivered,
        )


if __name__ == "__main__":
    os.environ["YAANIQ_VISIT_KEYS"] = json.dumps({"drill": secrets.token_hex(32)})
    print(json.dumps(run(), indent=2))
