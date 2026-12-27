"""Run the real ASGI app on loopback with a disposable database per test."""

import asyncio
from datetime import datetime
import os
import socket
import sys
import threading
import time

import pytest
import uvicorn
from playwright.sync_api import sync_playwright

from backend.market import IST
from backend.app.factory import create_market_app


@pytest.fixture(scope="session")
def browser():
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            channel=os.getenv("YAANIQ_BROWSER_CHANNEL")
        )
        yield browser
        browser.close()


@pytest.fixture
def market_clock():
    return [datetime(2026, 12, 17, 9, tzinfo=IST)]


@pytest.fixture
def server(tmp_path, market_clock, trial_repo, request):
    # Thursday, so tomorrow is Friday regardless of the runner's time zone.
    app = create_market_app(
        tmp_path / "browser.db",
        lambda: market_clock[0],
        repo=trial_repo,
        demo_arrivals=getattr(request, "param", False),
    )
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(app, log_level="error", ws="none"))

        def run_server():
            if sys.platform == "win32":
                # The Windows proactor can hang on shutdown when the browser
                # closes an in-flight tile or image request (WinError 10054).
                with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
                    runner.run(server.serve(sockets=[sock]))
            else:
                server.run(sockets=[sock])

        thread = threading.Thread(target=run_server, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 10
            while not server.started:
                assert thread.is_alive() and time.monotonic() < deadline, (
                    "Server startup failed"
                )
                time.sleep(0.02)
            yield f"http://127.0.0.1:{port}"
        finally:
            server.should_exit = True
            thread.join(timeout=10)
            assert not thread.is_alive()


@pytest.fixture
def profile(browser, server):
    contexts = []
    errors = []

    def create(width, *, street=False):
        context = browser.new_context(
            base_url=server, viewport={"width": width, "height": 800}
        )
        contexts.append(context)
        # No live tile traffic in CI. Most journeys exercise the local fallback.
        if not street:
            context.route("**/vendor/maplibre-gl/maplibre-gl.js", lambda r: r.abort())
        context.route("https://tiles.openfreemap.org/**", lambda r: r.abort())
        page = context.new_page()
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("dialog", lambda dialog: dialog.accept())
        page.set_default_timeout(6000)
        return page

    yield create
    for context in contexts:
        context.close()
    assert not errors, errors
