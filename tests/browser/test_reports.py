"""T12 report journey with separate driver, support and reviewer profiles."""

from playwright.sync_api import expect

from backend.app.repo.market_repo import MarketRepo
from backend.app.repo.moderation import provision


def test_report_queue(profile, trial_repo, tmp_path, market_clock):
    driver, support, reviewer = profile(390), profile(1280), profile(1280)
    for name, page in (
        ("driver", driver),
        ("support", support),
        ("reviewer", reviewer),
    ):
        assert page.request.post(
            "/api/account/register", data=dict(name=name, password="fictional")
        ).ok
    repo = trial_repo or MarketRepo(tmp_path / "browser.db")
    with repo.connect(write=True) as db:
        provision(db, market_clock[0], "support", "support", True)
        reviewer_id = provision(db, market_clock[0], "reviewer", "reviewer", True)

    site = next(
        s for s in driver.request.get("/api/market").json()["stations"] if s["instant"]
    )
    response = driver.request.post(
        "/api/bookings",
        data=dict(station=site["id"], day="2026-12-18", start=site["opens"], hours=1),
    )
    assert response.ok, response.text()
    driver.goto("/#bookings")
    driver.get_by_role("button", name="Report listing").click()
    driver.get_by_role("button", name="Send report").click()
    expect(driver.locator(".report-status")).to_contain_text("Wrong connector · Open")
    assert driver.evaluate("document.documentElement.scrollWidth <= innerWidth")
    support.goto("/#bookings")
    support.locator("#account").click()
    support.locator("#open-operations").click()
    support.get_by_role("button", name="View case").click()
    support.get_by_label("Reviewer account ID").fill(str(reviewer_id))
    support.get_by_role("button", name="Assign reviewer").click()
    expect(support.locator("#cases")).to_contain_text("In review")

    reviewer.goto("/#operations")
    reviewer.get_by_role("button", name="View case").click()
    reviewer.get_by_role("button", name="Dismiss report").click()
    expect(reviewer.locator("#cases")).to_contain_text("No reports")
    driver.reload()
    expect(driver.locator(".report-status")).to_contain_text("Insufficient information")
    expect(driver.locator("article .tag")).to_have_text("Confirmed")
    driver.goto("/#operations")
    expect(driver.locator("#cases")).to_contain_text("staff access")


def test_hold_correction_and_alerts(profile, trial_repo, tmp_path, market_clock):
    driver, host, support, reviewer = (
        profile(1280),
        profile(390),
        profile(1280),
        profile(1280),
    )
    for name, page in (
        ("driver", driver),
        ("host", host),
        ("support", support),
        ("reviewer", reviewer),
    ):
        assert page.request.post(
            "/api/account/register", data=dict(name=name, password="fictional")
        ).ok
    repo = trial_repo or MarketRepo(tmp_path / "browser.db")
    with repo.connect(write=True) as db:
        provision(db, market_clock[0], "support", "support", True)
        reviewer_id = provision(db, market_clock[0], "reviewer", "reviewer", True)
    station = host.request.post(
        "/api/stations",
        data=dict(
            title="Test Courtyard",
            area=0,
            plug="Type 2",
            kw=7.4,
            price=60,
            opens=7,
            closes=22,
        ),
    ).json()["id"]
    assert driver.request.post(
        "/api/bookings", data=dict(station=station, day="2026-12-18", start=10, hours=1)
    ).ok
    driver.goto("/#bookings")
    driver.get_by_role("button", name="Report listing").click()
    driver.get_by_role("button", name="Send report").click()
    expect(driver.locator(".report-status")).to_contain_text("Open")
    driver.goto("/#explore")
    expect(driver.locator(".spot")).to_have_count(9)
    support.goto("/#operations")
    support.locator("[data-case]").click()
    support.get_by_label("Reviewer account ID").fill(str(reviewer_id))
    support.get_by_role("button", name="Assign reviewer").click()
    expect(support.locator("#cases")).to_contain_text("In review")
    reviewer.goto("/#operations")
    reviewer.locator("[data-case]").click()
    reviewer.get_by_label("Decision").select_option("suspend")
    expect(reviewer.locator("#impact")).to_be_visible()
    reviewer.get_by_role("button", name="Suspend listing").click()
    expect(reviewer.locator("#cases")).to_contain_text("Suspended")
    driver.reload()
    expect(driver.locator(".spot")).to_have_count(8)
    expect(driver.locator(".pin")).to_have_count(8)
    host.goto("/#host")
    expect(host.locator(".hold")).to_contain_text("Check connector type")
    expect(host.locator("#booking-1")).to_contain_text("Declined")
    host.locator("[data-edit]").click()
    host.locator('dialog select[name="plug"]').select_option("CCS2")
    host.get_by_role("button", name="Save changes").click()
    host.get_by_role("button", name="Submit correction").click()
    host.get_by_role("button", name="Send for review").click()
    expect(host.locator(".hold")).to_contain_text("Correction sent")
    reviewer.locator("[data-case]").click()
    expect(reviewer.locator("#case-detail")).to_contain_text("CCS2")
    reviewer.get_by_role("button", name="Lift hold").click()
    expect(reviewer.locator("#cases")).to_contain_text("No reports")
    driver.reload()
    expect(driver.locator(".spot")).to_have_count(9)
    expect(driver.locator(".pin")).to_have_count(9)
    driver.locator("#nav-alerts").click()
    expect(driver.locator("h1")).to_have_text("Alerts")
    # Wait for actual delivery and the normal 20-second marketplace refresh.
    expect(driver.locator("article").filter(has_text="was lifted")).to_have_count(
        1, timeout=30000
    )
    expect(driver.locator("article").filter(has_text="Your report")).to_have_count(1)
    host.reload()
    expect(host.locator(".hold")).to_have_count(0)
    expect(host.locator("#booking-1")).to_contain_text("Declined")
