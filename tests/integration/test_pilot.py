"""R12 operating checks with disposable accounts only."""

import json
import secrets
from time import monotonic
import pytest
from fastapi.testclient import TestClient

from backend.app import pilot
from backend.app.api import discovery
from backend.app.factory import create_market_app
from backend.app.core.staging import database_ready
from backend.app.repo.deliveries import MAX_ATTEMPTS
from backend.app.repo.market_repo import MarketRepo
from backend.app.restore_reviews import restore


ORIGIN = "https://127.0.0.1:8443"


def test_staging_isolation_and_sessions(tmp_path):
    path = tmp_path / "stage.db"
    app = create_market_app(path, staging=True)
    with TestClient(app, base_url=ORIGIN) as c:
        assert c.get("/docs").status_code == 404
        assert c.get("http://127.0.0.1/").status_code == 403
        assert c.get("/", headers={"Host": "other.invalid"}).status_code == 400
        route = "/api/account/register"
        for headers in ({}, {"Origin": "https://127.0.0.1:8444"}):
            assert (
                c.post(
                    route, headers=headers, json=pilot.credentials("test")
                ).status_code
                == 403
            )
        c.headers["Origin"] = ORIGIN
        result = c.post(route, json=pilot.credentials("test"))
        assert result.status_code == 200
        cookie = result.headers["set-cookie"].lower()
        for attribute in (
            "__host-yaaniq_stage=",
            "secure",
            "httponly",
            "samesite=strict",
            "path=/",
        ):
            assert attribute in cookie
        assert c.get("/api/market").json()["user"] == "test"
        token = c.cookies[app.state.cookie_name]
        other = c.get("/api/market", headers={"cookie": "yaaniq_session=" + token})
        assert other.json()["user"] is None
        assert other.json()["staging"] is True
        assert other.headers["cache-control"] == "no-store"
        assert "geolocation=()" in other.headers["permissions-policy"]
        assert "frame-ancestors 'none'" in other.headers["content-security-policy"]
        assert c.post("/api/logout").status_code == 200
        assert not c.cookies
    with pytest.raises(ValueError):
        create_market_app(path, staging=True)
    with TestClient(create_market_app(tmp_path / "ordinary")) as ordinary:
        assert "staging" not in ordinary.get("/api/market").json()
        assert ordinary.get("/readyz").status_code == 404


def test_readiness_and_redacted_failure(tmp_path, monkeypatch, caplog):
    path = tmp_path / "stage.db"
    assert not database_ready(path) and not path.exists()
    app = create_market_app(path, staging=True)

    def fail(*args):
        raise RuntimeError("private-fixture")

    with TestClient(app, base_url=ORIGIN) as c:
        monkeypatch.setattr(discovery, "search", fail)
        failed = c.get("/api/discovery", headers={"cookie": "secret=private-fixture"})
        assert failed.status_code == 500
        assert "private-fixture" not in failed.text + caplog.text
        assert "Staging request failed (500)" in caplog.text
        assert database_ready(path)
        # Exercise a missed heartbeat independently of the background thread.
        monkeypatch.setattr(
            "backend.app.core.staging.monotonic", lambda: monotonic() + 60
        )
        check = c.get("/readyz")
        assert check.status_code == 503
        assert check.json() == dict(ready=False, requests=1, server_errors=1)


def test_cross_account_staging_journey(tmp_path, monkeypatch):
    monkeypatch.setenv(
        "YAANIQ_VISIT_KEYS", json.dumps({"simulation": secrets.token_hex(32)})
    )
    path = tmp_path / "stage.db"
    pilot.exercise(path, staging=True)
    with MarketRepo(path).connect() as db:
        assert pilot.baseline(db)["completed_walkthroughs"] == [1, 1]
        assert (
            db.execute(
                "SELECT count(*) FROM listing_holds WHERE released_at IS NULL"
            ).fetchone()[0]
            == 1
        )


def test_rehearse_rollback_and_outcomes(monkeypatch):
    monkeypatch.setenv(
        "YAANIQ_VISIT_KEYS", json.dumps({"simulation": secrets.token_hex(32)})
    )
    result = pilot.run()
    assert result["decision"] == "defer" and result["fictional"]
    assert result["queued_alerts_delivered"] == 2
    assert result["metrics"] == {
        "request_to_confirmation": [2, 3],
        "confirmation_to_check_in": [1, 2],
        "completed_walkthroughs": [1, 1],
        "rejected_slot_conflicts": [1, 4],
        "reserved_hours_per_active_host": [2, 1],
    }


def test_restore_rejects_divergence_and_overwrite(tmp_path, monkeypatch):
    monkeypatch.setenv(
        "YAANIQ_VISIT_KEYS", json.dumps({"simulation": secrets.token_hex(32)})
    )
    source, target = tmp_path / "old", tmp_path / "copy"
    pilot.exercise(source)
    restore(source, target, reset_access=True, clock=lambda: pilot.END)
    with pytest.raises(FileExistsError):
        restore(source, target, reset_access=True)
    with MarketRepo(target).connect(write=True) as db:
        db.execute("DELETE FROM listing_holds")
    with pytest.raises(RuntimeError, match="listing_holds"):
        pilot.compare(source, target)
    assert database_ready(source)
    with MarketRepo(source).connect(write=True) as db:
        db.execute("UPDATE moderation_deliveries SET attempts=?", (MAX_ATTEMPTS,))
    assert not database_ready(source)
