"""Staff and owner controls, label visibility and revocation with real sessions."""

from playwright.sync_api import expect
from backend.app.repo.market_repo import MarketRepo
from backend.app.repo.moderation import provision


def test_listing_review(profile, trial_repo, tmp_path, market_clock):
    host, support, staff, guest = (
        profile(390),
        profile(1280),
        profile(1280),
        profile(390),
    )
    for page, name in ((host, "host"), (support, "support"), (staff, "evidence")):
        assert page.request.post(
            "/api/account/register", data=dict(name=name, password="fictional")
        ).ok
    repo = trial_repo or MarketRepo(tmp_path / "browser.db")
    with repo.connect(write=True) as db:
        provision(db, market_clock[0], "support", "support", True)
        reviewer = provision(db, market_clock[0], "evidence", "evidence_reviewer", True)
    assert host.request.post(
        "/api/stations",
        data=dict(
            title="Demo Grove",
            area=0,
            plug="Type 2",
            kw=7.4,
            price=60,
            opens=7,
            closes=22,
        ),
    ).ok
    host.goto("/#host")
    support.goto("/#reviews")
    staff.goto("/#bookings")
    staff.locator("#account").click()
    expect(staff.locator("#open-operations")).to_have_count(0)
    staff.get_by_role("button", name="Listing reviews").click()
    expect(staff.locator("#review-queue")).to_contain_text("No listing reviews")
    guest.goto("/#reviews")
    expect(guest.locator("#review-queue")).to_contain_text("Sign in")
    for incomplete in (True, False):
        host.get_by_role("button", name="Listing review").click()
        if incomplete:
            host.get_by_label("Permission record").select_option("demo_incomplete")
        else:
            expect(host.locator("#review-view")).to_contain_text(
                "Check the permission record"
            )
        host.get_by_role("button", name="Submit for review").click()
        expect(host.locator("dialog")).not_to_be_visible()
        support.reload()
        support.get_by_role("button", name="Assign evidence reviewer").click()
        support.get_by_label("Evidence reviewer account ID").fill(str(reviewer))
        support.get_by_role("button", name="Assign review").click()
        expect(support.locator("#review-queue")).to_contain_text("No listing reviews")
        staff.reload()
        staff.get_by_role("button", name="Review evidence").click()
        if incomplete:
            expect(staff.locator('#review-view option[value="approve"]')).to_have_count(
                0
            )
        else:
            expect(staff.locator("#review-view")).to_contain_text(
                "Demo permission granted"
            )
        staff.get_by_label("Review decision").select_option(
            "check_permission" if incomplete else "approve"
        )
        staff.get_by_role("button", name="Save decision").click()
        expect(staff.locator("#review-queue")).to_contain_text("No listing reviews")
        host.reload()
    guest.goto("/#explore")
    guest.reload()
    expect(guest.locator(".spot .review-badge")).to_have_text("Demo listing reviewed")
    assert guest.evaluate("document.documentElement.scrollWidth <= innerWidth")
    host.get_by_role("button", name="Listing review").click()
    host.get_by_role("button", name="Withdraw evidence").click()
    expect(host.locator("dialog")).not_to_be_visible()
    expect(host.locator(".review-badge")).to_have_count(0)
    guest.reload()
    expect(guest.locator(".spot")).to_have_count(9)
    expect(guest.locator(".review-badge")).to_have_count(0)
