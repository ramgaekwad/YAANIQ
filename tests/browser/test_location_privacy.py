"""Exercise short-lived entrance views without storing private locations."""

from playwright.sync_api import expect
import pytest


@pytest.fixture
def driver(profile):
    page = profile(1280)
    page.clock.install(time="2026-12-17T03:30:00Z")
    snapshot = page.request.get("/api/market").json()
    snapshot.update(
        user="fictional",
        bookings=[
            dict(
                id=1,
                status="Confirmed",
                day="2026-12-17",
                start=9,
                end=10,
                title="Demo Court",
                amount=60,
                visit=dict(eligible=True, allowed_actions=["arrival-details"]),
            )
        ],
    )
    page.route("**/api/market", lambda route: route.fulfill(json=snapshot))
    page.goto("/#bookings")
    return page


def test_entrance_hidden_on_back_navigation_or_disconnection(driver):
    page = driver
    seen = []
    page.on("request", lambda req: seen.append((req.url, req.post_data)))
    page.route(
        "**/arrival-details",
        lambda route: route.fulfill(
            json=dict(entrance="Demo gate A", fictional=True, display_ms=10000)
        ),
    )
    for event in ["pagehide", "offline"]:
        page.click('[data-visit="arrival-details"]')
        expect(page.locator("#private-entrance")).to_have_text("Demo gate A")
        assert "Demo gate A" not in page.evaluate(
            "JSON.stringify([localStorage,sessionStorage,history.state])"
        )
        page.evaluate("name => window.dispatchEvent(new Event(name))", event)
        expect(page.locator("dialog")).not_to_be_visible()
        assert "Demo gate A" not in page.content()
    assert "Demo gate A" not in str(seen)


def test_entrance_short_server_window_and_stale_response(driver):
    page = driver
    page.clock.pause_at("2026-12-17T03:31:00Z")
    page.route(
        "**/arrival-details",
        lambda route: route.fulfill(
            json=dict(entrance="Demo gate B", fictional=True, display_ms=1000)
        ),
    )
    page.click('[data-visit="arrival-details"]')
    expect(page.locator("#private-entrance")).to_have_text("Demo gate B")
    page.clock.run_for(999)
    assert page.locator("#private-entrance").is_visible()
    page.clock.run_for(1)
    assert not page.locator("dialog").is_visible()
    page.clock.resume()
    assert "Demo gate B" not in page.content()

    # Simulate a delayed successful read even when the browser cannot abort it.
    page.evaluate("""() => {
        const original = window.fetch
        window.fetch = (url, options) => url.endsWith('/arrival-details')
          ? new Promise(resolve => {
              window.finishRead = () => resolve(Response.json({
                entrance:'Demo gate C', fictional:true, display_ms:10000
              }))
            })
          : original(url, options)
    }""")
    page.click('[data-visit="arrival-details"]')
    expect(page.locator("#entrance-view")).to_be_visible()
    page.keyboard.press("Escape")
    page.evaluate(
        "async () => { finishRead(); await new Promise(requestAnimationFrame) }"
    )
    expect(page.locator("dialog")).not_to_be_visible()
    assert "Demo gate C" not in page.content()
