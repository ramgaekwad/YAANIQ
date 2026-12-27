"""Phase 1 release journeys, using real forms, sessions, and HTTP requests."""

import sys

from playwright.sync_api import expect
import pytest

# Allow for Chrome navigation and the write followed by a fresh market read
# on the Docker trial. Keep individual UI action and assertion limits intact.
NETWORK_TIMEOUT_MS = 15_000


def fits(page):
    for element in page.locator(
        "html, header, nav, dialog[open], .dash, .actions, .sched-row"
    ).all():
        assert element.evaluate("el => el.scrollWidth <= el.clientWidth + 1"), (
            element.inner_text()
        )


class User:
    def __init__(self, page, width, name):
        self.page = page
        self.keyboard = width in (360, 1280)
        self.name = name
        self.loads = []
        page.on(
            "response",
            lambda r: self.loads.append(r.status)
            if r.url.endswith("/api/market")
            else None,
        )
        # Wait for the marketplace itself below, independently of listing images.
        page.set_default_navigation_timeout(NETWORK_TIMEOUT_MS)
        page.goto("/#explore", wait_until="domcontentloaded")
        expect(page.locator(".spot")).to_have_count(8)
        assert self.loads == [200]
        fits(page)
        self.sign_in(register=True)

    def reach(self, selector):
        target = self.page.locator(selector)
        target.wait_for()
        if self.keyboard:
            for _ in range(60):
                if target.evaluate("el => document.activeElement === el"):
                    break
                self.page.keyboard.press("Tab")
            expect(target).to_be_focused()
        return target

    def activate(self, selector):
        self.press(self.reach(selector))

    def press(self, target):
        if self.keyboard:
            self.page.keyboard.press("Enter")
        else:
            target.click()

    def fill(self, name, text):
        target = self.reach(f'[name="{name}"]')
        if self.keyboard:
            self.page.keyboard.press("ControlOrMeta+a")
            self.page.keyboard.type(text)
        else:
            target.fill(text)

    def select(self, name, index):
        target = self.reach(f'[name="{name}"]')
        if self.keyboard and sys.platform == "darwin":
            # macOS opens a native picker on ArrowDown. Use keyboard type-ahead.
            if target.evaluate("s => s.selectedIndex") != index:
                label = target.locator("option").nth(index).inner_text()
                self.page.keyboard.type(label.split()[0])
        elif self.keyboard:
            self.page.keyboard.press("Home")
            for _ in range(index):
                self.page.keyboard.press("ArrowDown")
        else:
            target.select_option(index=index)
        assert target.evaluate("s => s.selectedIndex") == index

    def save(self, selector="dialog form .primary"):
        target = self.reach(selector)
        with self.page.expect_response(
            "**/api/market", timeout=NETWORK_TIMEOUT_MS
        ) as response:
            self.press(target)
        assert response.value.ok
        expect(self.page.locator("#main")).to_have_attribute("aria-busy", "false")
        expect(self.page.locator("dialog")).not_to_be_visible()

    def sign_in(self, register=False):
        self.activate("#account")
        if register:
            self.activate("#switch")
        self.fill("name", self.name)
        self.fill("password", "example-only")
        self.save()
        expect(self.page.locator("#account")).to_have_text(self.name)

    def logout(self):
        self.activate("#account")
        self.save('[data-action="logout"]')
        expect(self.page.locator("#account")).to_have_text("Sign in")
        expect(self.page.locator("article")).to_have_count(0)

    def visit(self, section):
        self.activate(f'nav a[href="#{section}"]')
        # Let keyboard-driven hash navigation settle before reloading. Check
        # the fresh response as well as the screen it actually populated.
        main = self.page.locator("main")
        expect(main).to_have_attribute("data-page", section)
        with self.page.expect_response("**/api/market") as response:
            self.page.reload()
        assert response.value.ok
        expect(main).to_have_attribute("data-page", section)
        expect(main.locator("h1")).to_be_visible()

    def find(self):
        self.visit("explore")
        search = self.reach("input[type=search]")
        if self.keyboard:
            self.page.keyboard.type("demo court")
        else:
            search.fill("demo court")
        expect(self.page.locator(".spot")).to_have_count(1)
        expect(self.page.locator(".pin")).to_have_count(1)
        self.activate(".spot")
        self.select("day", 1)
        self.select("hours", 1)
        fits(self.page)
        return self.page.locator('[name=start] option[value="10"]')

    def request(self):
        expect(self.find()).to_have_count(1)
        self.select("start", 3)  # 07:00 opening
        expect(self.page.locator("[name=start]")).to_have_value("10")
        expect(self.page.locator("#quote-copy")).to_contain_text(
            "Estimated cost ₹120. Arrange payment directly with the host outside YAANIQ."
        )
        self.save()
        expect(self.page.locator("article")).to_contain_text("Requested")


@pytest.mark.parametrize("width", [360, 390, 768, 1280, 1440])
def test_booking_journey(profile, width):
    host, winner, other = [
        User(profile(width), width, name) for name in ("host", "anya", "rohan")
    ]
    h = host.page
    host.visit("host")
    host.activate("#publish")
    host.fill("title", "Demo Court")
    fits(h)
    host.save()
    expect(h.locator("[data-edit]")).to_have_count(1)
    fits(h)
    winner.request()
    other.request()

    host.visit("alerts")
    expect(h.locator(".badge")).to_have_text("2")
    expect(h.locator(".unread")).to_have_count(2)
    host.save("article:first-of-type [data-action]")
    expect(h.locator(".badge")).to_have_text("1")
    host.save('[data-action="notifications/read-all"]')
    expect(h.locator(".badge")).to_have_count(0)
    host.visit("host")
    host.save('[data-action="bookings/1/accept"]')
    expect(h.locator("article:has-text('Confirmed')")).to_have_count(1)
    expect(h.locator("article:has-text('Declined')")).to_have_count(1)
    host.activate("[data-edit]")
    host.fill("price", "85")
    host.save()

    for user, booking, outcome, message in [
        (winner, 1, "Confirmed", "was accepted"),
        (other, 2, "Declined", "was declined"),
    ]:
        user.visit("alerts")
        expect(user.page.locator(".badge")).to_have_text("1")
        note = user.page.locator("article")
        expect(note).to_have_count(1)
        expect(note).to_contain_text(f"Booking #{booking} ")
        expect(note).to_contain_text(message)
        user.visit("bookings")
        history = user.page.locator("article")
        expect(history).to_have_count(1)
        expect(history).to_contain_text(outcome)
        expect(history).to_contain_text("Estimated cost ₹120")
        fits(user.page)

    expect(other.find()).to_have_count(0)
    other.page.keyboard.press("Escape")
    winner.save('[data-action$="/cancel"]')
    expect(winner.page.locator("article")).to_contain_text("Cancelled")
    expect(other.find()).to_have_count(1)
    other.page.keyboard.press("Escape")
    host.visit("alerts")
    expect(h.locator(".unread")).to_contain_text("cancelled by the driver")

    host.visit("host")
    host.save('[data-action$="/pause"]')
    other.page.reload()
    expect(other.page.locator(".spot")).to_have_count(8)
    expect(other.page.locator(".spot:has-text('Demo Court')")).to_have_count(0)
    host.save('[data-action$="/resume"]')
    expect(other.find()).to_have_count(1)
    other.page.keyboard.press("Escape")
    # Switch back from the driver's search before editing the host's schedule.
    h.bring_to_front()
    host.activate("[data-schedule]")
    fits(h)
    host.select("opens_4", 11)
    with h.expect_response(
        "**/api/stations/*/schedule", timeout=NETWORK_TIMEOUT_MS
    ) as saved:
        host.save()
    assert saved.value.request.method == "PUT" and saved.value.ok
    expect(other.find()).to_have_count(0)
    expect(other.page.locator("[name=start]")).to_have_value("11")
    other.page.keyboard.press("Escape")

    winner.logout()
    winner.sign_in()
    expect(winner.page.locator("article")).to_contain_text("Cancelled")
    winner.logout()


def test_mobile_nav_with_unread_alerts(profile):
    page = profile(320)
    state = page.request.get("/api/market").json()
    state["user"] = "anya"
    state["notifications"] = [{"read_at": None} for _ in range(12)]
    page.route("**/api/market", lambda route: route.fulfill(json=state))
    page.goto("/#bookings")
    expect(page.locator("#nav-alerts .badge")).to_have_text("12")
    for width in (320, 360, 390):
        page.set_viewport_size({"width": width, "height": 800})
        fits(page)
        for link in page.locator("nav a").all():
            expect(link).to_be_in_viewport(ratio=1)
            assert link.evaluate("el => el.scrollHeight <= el.clientHeight + 1")


def test_filters_empty_results_and_focus(profile):
    page = profile(360)
    page.goto("/#explore")
    search = page.get_by_role("searchbox", name="Search area or station")
    search.fill("not a station")
    expect(page.locator(".empty")).to_be_visible()
    expect(page.locator(".pin")).to_have_count(0)
    search.fill("Kalyani Nagar")
    expect(page.locator(".spot")).to_have_count(1)
    expect(page.locator(".spot")).to_contain_text("Riverside Plaza")
    search.fill("")
    page.click("[data-kind=Public]")
    expect(page.locator(".spot")).to_have_count(3)
    page.select_option("#plug", "CCS2")
    expect(page.locator(".spot")).to_have_count(2)
    stations = page.request.get("/api/market").json()["stations"]
    expected = [
        s["units"][0]["unit_id"] if "units" in s else str(s["id"])
        for s in stations
        if s["id"] in (2, 5)
    ]
    for selector in [".spot", ".pin"]:
        ids = page.locator(selector).evaluate_all(
            "nodes => nodes.map(n => n.dataset.spot)"
        )
        assert ids == expected
        origin = page.locator(selector).last
        origin.focus()
        page.keyboard.press("Enter")
        dialog = page.get_by_role("dialog", name="Orchid Square")
        expect(dialog).to_contain_text("Public demo station")
        expect(dialog.locator("form")).to_have_count(0)
        page.keyboard.press("Escape")
        expect(origin).to_be_focused()


def test_loading_retry_poll_and_modal(profile):
    page = profile(390)
    page.clock.install()
    held = []
    page.route("**/api/market", lambda route: held.append(route), times=1)
    page.goto("/#explore")
    expect(page.get_by_text("Loading chargers…")).to_be_visible()
    expect(page.locator("#account")).to_be_disabled()
    held[0].fulfill(status=503, json={"detail": "Temporarily unavailable"})
    expect(page.get_by_role("alert")).to_contain_text("Could not load")
    page.get_by_role("button", name="Retry").click()
    expect(page.locator(".spot")).to_have_count(8)

    search = page.get_by_role("searchbox")
    search.fill("Palm")
    page.route("**/api/market", lambda route: route.abort(), times=1)
    page.clock.fast_forward(20000)
    expect(page.locator("#toast")).to_contain_text("Refresh failed")
    expect(search).to_be_focused()
    expect(search).to_have_value("Palm")
    page.keyboard.press("Tab")
    page.click(".spot")
    polls = []
    page.on(
        "request",
        lambda req: polls.append(req.url) if req.url.endswith("/api/market") else None,
    )
    page.clock.fast_forward(20000)
    expect(page.locator("dialog")).to_be_visible()
    assert not polls
    page.keyboard.press("Escape")
    with page.expect_response("**/api/market") as response:
        page.clock.fast_forward(20000)
    assert response.value.ok
    expect(page.locator(".spot")).to_have_count(1)


def test_failed_form_and_logout_refresh(profile):
    page = profile(768)
    user = User(page, 768, "testhost")
    user.visit("host")
    user.activate("#publish")
    user.fill("title", "Keep this title")
    page.select_option("[name=closes]", "6")
    user.activate("form .primary")
    expect(page.get_by_role("alert")).to_contain_text("Closing time")
    expect(page.get_by_label("Listing name")).to_have_value("Keep this title")
    expect(page.locator("form .primary")).to_be_enabled()
    page.select_option("[name=closes]", "18")
    user.save()
    expect(page.locator("article")).to_have_count(1)
    user.activate("#account")
    page.route("**/api/market", lambda route: route.abort(), times=1)
    user.activate('[data-action="logout"]')
    expect(page.locator("#retry")).to_be_visible()
    expect(page.locator("article")).to_have_count(0)
    expect(page.locator("#account")).to_have_text("Sign in")
    page.click("#retry")
    expect(page.locator("#enter")).to_be_visible()


def test_desktop_visit(profile, market_clock, monkeypatch):
    market_clock[0] = market_clock[0].replace(hour=14)
    monkeypatch.setenv("YAANIQ_VISIT_KEYS", '{"test":"' + "ab" * 32 + '"}')
    host = User(profile(1440), 1440, "host")
    driver = User(profile(1280), 1280, "driver")
    host.visit("host")
    host.activate("#publish")
    host.fill("title", "Demo Court")
    host.save()
    driver.request()
    host.page.reload()
    host.save('[data-action="bookings/1/accept"]')
    expect(host.page.locator("#booking-1")).to_contain_text("Confirmed")
    host.activate("[data-edit]")
    host.fill("price", "85")
    host.save()
    market_clock[0] = market_clock[0].replace(day=18, hour=10)
    # The arrival code is deliberately hidden if the driver tab is backgrounded.
    driver.page.bring_to_front()
    driver.page.reload()
    driver.activate('[data-visit="code"]')
    with driver.page.expect_response("**/api/bookings/1/code") as issued:
        driver.activate("dialog form .primary")
    assert issued.value.status == 201
    digits = driver.page.locator("#arrival strong").inner_text()
    assert len(digits) == 6
    driver.page.keyboard.press("Escape")
    expect(driver.page.locator("#arrival")).to_have_count(0)
    host.page.reload()
    host.activate('[data-visit="start"]')
    wrong = "000000" if digits != "000000" else "000001"
    host.fill("code", wrong)
    host.save()
    expect(host.page.locator("#toast")).to_contain_text("Invalid code")
    host.activate('[data-visit="start"]')
    host.fill("code", digits)
    host.save()
    for user in (host, driver):
        user.page.reload()
        expect(user.page.locator("[data-elapsed]")).to_be_visible()
        expect(user.page.locator('[data-visit="start"]')).to_have_count(0)
    market_clock[0] = market_clock[0].replace(hour=11)

    def drop_after_commit(route):
        assert route.fetch().ok
        route.abort()

    host.page.route("**/api/bookings/1/complete", drop_after_commit, times=1)
    host.activate('[data-visit="complete"]')
    host.save()
    driver.page.reload()
    for user in (driver, host):
        user.activate('[data-visit="summary"]')
        summary = user.page.locator("dialog")
        expect(summary).to_contain_text("Original estimate ₹120")
        expect(summary).to_contain_text("Energy not measured")
        expect(summary).to_contain_text("11:00 IST")
        fits(user.page)
    assert driver.page.locator("dialog").inner_text() == summary.inner_text()


@pytest.mark.parametrize("approved", [False, True])
def test_visit_expiry(profile, market_clock, approved):
    market_clock[0] = market_clock[0].replace(hour=14)
    host = User(profile(1440), 1440, "host")
    driver = User(profile(1440), 1440, "driver")
    host.visit("host")
    host.activate("#publish")
    host.fill("title", "Demo Court")
    host.save()
    driver.request()
    host.visit("alerts")
    host.activate('[data-booking="1"]')
    expect(host.page.locator("#booking-1")).to_be_focused()
    host.page.context.set_offline(True)
    expect(host.page.locator("#reconnect")).to_be_visible()
    approve = host.page.locator('[data-action="bookings/1/accept"]')
    expect(approve).to_be_disabled()
    host.page.context.set_offline(False)
    expect(approve).to_be_enabled()
    if approved:
        host.save('[data-action="bookings/1/accept"]')
    market_clock[0] = market_clock[0].replace(day=18, hour=12 if approved else 10)
    for user in (driver, host):
        user.page.reload()
        card = user.page.locator("#booking-1")
        expect(card).to_contain_text("Expired")
        expected = ["Visit history"]
        if user is driver:
            expected.append("Report listing")
        expect(card.locator("button")).to_have_text(expected)


@pytest.mark.parametrize("server", [True], indirect=True)
def test_postgres_unit_editor(profile, trial_repo, server, market_clock):
    if trial_repo is None:
        pytest.skip("Run this journey with the PostGIS service")
    market_clock[0] = market_clock[0].replace(hour=12)
    host = User(profile(1440), 1440, "layout_host")
    driver = User(profile(1440), 1440, "layout_driver")
    host.visit("host")
    host.activate("#publish")
    host.fill("title", "Twin Court")
    host.save()
    host.activate("[data-units]")
    h = host.page
    h.click("[data-add-plug]")
    h.locator(".type").last.select_option("CCS2")
    h.click("[data-add-unit]")
    host.save()
    expect(h.locator("[data-units]")).to_contain_text("2")
    host.activate("[data-entrance]")
    host.select("entrance", 1)
    host.save()
    host.activate("[data-entrance]")
    h.select_option("select[name=entrance]", "")
    expect(h.locator("dialog .primary")).to_have_text("Stop sharing")
    with h.expect_response("**/arrival-details") as removed:
        host.save()
    assert removed.value.ok and removed.value.request.method == "DELETE"
    host.activate("[data-entrance]")
    host.select("entrance", 1)
    host.save()
    driver.visit("explore")
    p = driver.page
    p.get_by_role("searchbox").fill("Twin Court")
    expect(p.locator(".spot")).to_have_count(2)
    p.select_option("#plug", "CCS2")
    p.fill("#date", "2026-12-18")
    p.select_option("#time", "10")
    with p.expect_response("**/api/discovery?*"):
        p.click("#search")
    expect(p.locator("#freshness")).to_contain_text("Checked")
    expect(p.locator(".spot")).to_have_count(1)
    reserved_unit = p.locator(".spot").get_attribute("data-spot")
    assert reserved_unit
    p.click(".spot")
    expect(p.locator("select[name=connector]")).to_contain_text("CCS2")
    driver.save()
    expect(p.locator("article")).to_contain_text("CCS2")
    h.reload()
    # The reload also requests /api/market. Wait for it to render before
    # listening for the refresh triggered by the host's acceptance.
    expect(h.locator("#booking-1")).to_contain_text("Requested")
    host.save('[data-action="bookings/1/accept"]')
    expect(h.locator("#booking-1")).to_contain_text("Confirmed")
    with p.expect_response("**/api/discovery?*") as lookup:
        driver.activate('nav a[href="#explore"]')
    assert lookup.value.ok
    assert reserved_unit not in {row["unit_id"] for row in lookup.value.json()["items"]}
    expect(p.locator(".empty")).to_be_visible()
    p.select_option("#plug", "Type 2")
    expect(p.locator(".spot")).to_have_count(1)
    expect(p.locator(".spot")).not_to_have_attribute("data-spot", reserved_unit)
    market_clock[0] = market_clock[0].replace(day=18, hour=9, minute=45)
    driver.visit("bookings")
    other = p.context.new_page()
    other.goto("/#bookings")
    other.on("dialog", lambda dialog: dialog.accept())
    p.bring_to_front()
    driver.activate('[data-visit="arrival-details"]')
    expect(p.locator("#private-entrance")).to_have_text("Demo gate B")
    with p.expect_response(
        lambda r: r.url.endswith("/api/bookings/1/arrival-details") and r.status == 403,
        timeout=6000,
    ):
        other.click('[data-action="bookings/1/cancel"]', timeout=5000)
    expect(other.locator("#booking-1")).to_contain_text("Cancelled")
    expect(p.locator("#private-entrance")).to_have_count(0)


def test_host_photo(profile):
    from pathlib import Path

    page = profile(390)
    host = User(page, 390, "photohost")
    host.visit("host")
    host.activate("#publish")
    host.fill("title", "Sun Court")
    page.set_input_files("#station-photo", Path("web/images/terrace.jpg"))
    expect(page.locator("#photo-preview")).to_be_visible()
    fits(page)
    host.save()
    thumb = page.locator('article img[src*="/photo?"]')
    expect(thumb).to_be_visible()
    page.wait_for_function(
        """() => document.querySelector('article img[src*="/photo?"]')?.naturalWidth > 0"""
    )
    host.activate("[data-edit]")
    page.click("#remove-photo")
    host.save()
    expect(thumb).to_have_count(0)
