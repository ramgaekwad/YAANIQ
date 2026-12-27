"""A public checkout should support a disposable local demo."""

import sys
from functools import partial
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from backend import __main__ as launcher
from backend.app.services.arrivals import keys


def test_disposable_demo(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["backend", "--port", "8011"])
    monkeypatch.setenv("YAANIQ_VISIT_KEYS", "{}")
    monkeypatch.delenv("YAANIQ_COOKIE_SECURE", raising=False)
    monkeypatch.setattr(
        launcher, "TemporaryDirectory", partial(TemporaryDirectory, dir=tmp_path)
    )

    existing = tmp_path / "market.sqlite3"
    existing.write_bytes(b"leave existing database alone")
    runs = []

    def serve(app, **options):
        assert options["host"] == "127.0.0.1" and options["port"] == 8011
        assert not options["access_log"]
        runs.append(keys()["demo"])
        with TestClient(app) as client:
            assert len(client.get("/api/market").json()["stations"]) == 8
            assert client.get("/").status_code == 200
            assert client.get("/images/home-charge.jpg").status_code == 200
            assert (
                client.post(
                    "/api/account/register",
                    json={"name": "demo_driver", "password": "fictional-only"},
                ).status_code
                == 200
            )
            assert "yaaniq_demo_session" in client.cookies
            assert client.get("/api/market").json()["user"] == "demo_driver"

    monkeypatch.setattr(launcher.uvicorn, "run", serve)
    launcher.main()
    launcher.main()
    assert runs[0] != runs[1]
    assert list(tmp_path.iterdir()) == [existing]
    assert existing.read_bytes() == b"leave existing database alone"
