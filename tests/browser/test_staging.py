"""Real loopback TLS, separate sessions and participant guidance."""

import socket
import ssl
import subprocess
import threading
import time

from playwright.sync_api import expect
import pytest
import uvicorn
import httpx

from backend.app.factory import create_market_app


@pytest.fixture
def stage(tmp_path):
    cert, key = tmp_path / "local.pem", tmp_path / "key.pem"
    subprocess.run(
        [
            "openssl",
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-keyout",
            str(key),
            "-out",
            str(cert),
            "-days",
            "1",
            "-subj",
            "/CN=127.0.0.1",
            "-addext",
            "subjectAltName=IP:127.0.0.1",
        ],
        check=True,
        capture_output=True,
    )
    app = create_market_app(tmp_path / "stage.db", staging=True)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        url = f"https://127.0.0.1:{sock.getsockname()[1]}"
        server = uvicorn.Server(
            uvicorn.Config(
                app,
                ssl_certfile=str(cert),
                ssl_keyfile=str(key),
                proxy_headers=False,
                access_log=False,
                log_level="error",
                ws="none",
            )
        )
        thread = threading.Thread(
            target=server.run, kwargs={"sockets": [sock]}, daemon=True
        )
        thread.start()
        try:
            deadline = time.monotonic() + 10
            with httpx.Client(
                verify=ssl.create_default_context(cafile=str(cert)), trust_env=False
            ) as c:
                while not server.started or not c.get(url + "/readyz").is_success:
                    assert thread.is_alive() and time.monotonic() < deadline
                    time.sleep(0.03)
            yield url
        finally:
            server.should_exit = True
            thread.join(timeout=10)
            assert not thread.is_alive()


def test_guide_and_local_only_browser(browser, stage):
    # Trust the disposable certificate only in this context. The fixture verifies it above.
    context = browser.new_context(ignore_https_errors=True)
    try:
        page = context.new_page()
        external, errors = [], []
        page.on("pageerror", lambda error: errors.append(str(error)))

        def local_only(route):
            if route.request.url.startswith(stage + "/"):
                route.continue_()
            else:
                external.append(route.request.url)
                route.abort()

        page.route("**/*", local_only)
        page.goto(stage + "#explore")
        expect(page.locator(".spot")).to_have_count(8)
        expect(page.locator("#locate")).to_be_hidden()
        expect(page.locator("#map")).to_have_attribute("data-mode", "illustration")
        guide = page.locator("#stage-guide")
        for width in [360, 1280]:
            page.set_viewport_size({"width": width, "height": 800})
            guide.focus()
            page.keyboard.press("Enter")
            expect(page.locator("#guide-step")).to_be_focused()
            expect(page.locator("dialog")).to_contain_text("No emergency dispatch")
            page.get_by_label("Walkthrough step").select_option(label="Check-in")
            page.get_by_label("Result", exact=True).select_option(label="Blocked")
            expect(page.locator("output")).to_have_text("Check-in · Blocked")
            for element in ("html", "header", "dialog"):
                assert page.locator(element).evaluate(
                    "e => e.scrollWidth <= e.clientWidth + 1"
                )
            page.keyboard.press("Escape")
            expect(guide).to_be_focused()
            expect(page.locator("output")).to_have_count(0)
        page.locator("#account").click()
        page.locator("#switch").click()
        page.get_by_label("Username").fill("fixture")
        page.get_by_label("Password").fill("only-fictional")
        page.locator("dialog form .primary").click()
        expect(page.locator("#account")).to_have_text("fixture")
        (cookie,) = context.cookies()
        assert (
            cookie["secure"] and cookie["httpOnly"] and cookie["sameSite"] == "Strict"
        )
        assert not external and not errors
    finally:
        context.close()
