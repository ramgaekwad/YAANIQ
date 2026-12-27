"""Guest navigation and responsive welcome page."""

from playwright.sync_api import expect


def test_welcome(profile):
    page = profile(1280)
    page.goto("/")
    expect(page.locator("#home-title")).to_be_visible()
    for width in (1280, 768, 390, 320):
        page.set_viewport_size({"width": width, "height": 820})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        expect(page.locator(".home-actions a")).to_have_count(2)
    question = page.locator(".questions summary").first
    question.focus()
    page.keyboard.press("Enter")
    expect(page.locator("details[open]")).to_contain_text("simulated visit")
    page.locator('.home-actions a[href="#explore"]').focus()
    page.keyboard.press("Enter")
    expect(page.locator(".spot")).to_have_count(8)
    expect(page.locator('nav [aria-current="page"]')).to_have_attribute(
        "href", "#explore"
    )
    for width in (320, 390, 768, 1280):
        page.set_viewport_size({"width": width, "height": 820})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert page.locator(".spot").first.evaluate(
            "el => el.scrollWidth <= el.clientWidth + 1"
        )
    expect(page.locator(".spot img").first).to_have_attribute(
        "alt", "Illustrative photo"
    )
    page.get_by_role("searchbox").fill("no such station")
    page.locator(".empty button").click()
    expect(page.get_by_role("searchbox")).to_be_focused()
    expect(page.locator(".spot")).to_have_count(8)
    page.locator(".brand").click()
    page.locator('.home-actions a[href="#host"]').click()
    expect(page.locator("#enter")).to_be_visible()
    page.locator(".skip").focus()
    page.keyboard.press("Enter")
    expect(page.locator("h1")).to_be_focused()
    expect(page.locator("main")).to_have_attribute("data-page", "host")
    page.locator("#enter").click()
    page.keyboard.press("Escape")
    expect(page.locator("#enter")).to_be_focused()
    page.locator("#enter").click()
    page.click("#switch")
    page.fill("[name=name]", "tryhost")
    page.fill("[name=password]", "fictional-only")
    page.click("dialog form .primary")
    expect(page.locator("#publish")).to_be_visible()
    for width in (320, 390, 768, 1280):
        page.set_viewport_size({"width": width, "height": 820})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        expect(page.locator(".blank").first).to_contain_text("No stations")
    page.click('nav a[href="#bookings"]')
    page.locator(".blank a").click()
    expect(page.locator(".spot")).to_have_count(8)
