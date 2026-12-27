"""T09 fixture-based discovery and independent map / availability failures."""

import json
from pathlib import Path

from playwright.sync_api import expect
import pytest

EXAMPLE = json.loads(
    (Path(__file__).parents[2] / "docs/phase3_examples.json").read_text()
)


def market_fixture(route):
    site = EXAMPLE["site"]
    booking = EXAMPLE["booking"]
    route.fulfill(
        json={
            "user": "driver",
            "areas": ["Koregaon Park"],
            "now": EXAMPLE["response"]["checked_at"],
            "stations": [
                dict(
                    site,
                    id=site["station"],
                    enabled=1,
                    kind="Home",
                    price=EXAMPLE["new_price"],
                )
            ],
            "bookings": [],
            "busy": [dict(booking, end=booking["start"] + booking["hours"])],
            "notifications": [],
        }
    )


def keys(page, selector):
    return page.locator(selector).evaluate_all("els => els.map(el => el.dataset.spot)")


@pytest.mark.parametrize("width", [360, 390, 768, 1280, 1440])
def test_unit_map_and_list(profile, width):
    page = profile(width)
    page.route("**/api/market", market_fixture)
    page.goto("/#explore")
    expect(page.locator("#map")).to_have_attribute("data-state", "ready")
    a, b = [u["unit_id"] for u in EXAMPLE["site"]["units"]]
    assert keys(page, ".spot") == keys(page, ".pin") == [a, b]
    assert page.locator(".pin-group").count() == 1
    page.get_by_role("button", name="Zoom in").click()
    canvas = page.locator("#canvas")
    before = canvas.get_attribute("style")
    canvas.press("ArrowRight")
    assert canvas.get_attribute("style") != before
    page.get_by_role("button", name="Reset map").click()
    page.locator(".pin").last.press("Enter")
    expect(page.locator("#dialog-title")).to_contain_text("Unit 2")
    page.keyboard.press("Escape")
    expect(page.locator(".pin").last).to_be_focused()
    expect(page.locator(".spot.chosen")).to_have_attribute("data-spot", b)
    expect(page.locator(".preview")).to_have_attribute("data-spot", b)
    page.fill("#date", EXAMPLE["query"]["day"])
    page.select_option("#time", "11")
    page.select_option("#plug", "Type 2")
    page.click("#search")
    assert keys(page, ".spot") == keys(page, ".pin") == [b]
    page.select_option("#plug", "CCS2")
    expect(page.locator(".empty")).to_be_visible()
    expect(page.locator(".pin")).to_have_count(0)
    expect(page.locator(".preview")).to_have_count(0)
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_map_failure_and_retry(profile):
    page = profile(1280)
    page.route("**/api/market", market_fixture)
    page.route("**/pune.svg", lambda r: r.abort(), times=1)
    page.goto("/#explore")
    expect(page.locator("#map-fallback")).to_be_visible()
    page.select_option("#plug", "CCS2")
    page.locator(".spot").click()
    expect(page.locator("dialog .primary")).to_be_enabled()
    expect(page.locator("[name=connector]")).to_have_value(
        EXAMPLE["site"]["units"][0]["connectors"][1]["connector_id"]
    )
    page.keyboard.press("Escape")
    page.click("#retry-map")
    expect(page.locator("#map")).to_have_attribute("data-state", "ready")
    expect(page.locator("#plug")).to_have_value("CCS2")
    assert keys(page, ".spot") == keys(page, ".pin") == [EXAMPLE["booking"]["unit_id"]]


def test_stale_booking_dialog(profile):
    page = profile(1280)
    page.clock.install()
    page.route("**/api/market", market_fixture)
    page.goto("/#explore")
    page.locator(".spot").last.click()
    expect(page.locator("dialog .primary")).to_be_enabled()
    page.clock.fast_forward(61000)
    expect(page.locator("dialog .primary")).to_be_disabled()
    expect(page.locator("dialog .error")).to_contain_text("refresh")
    page.keyboard.press("Escape")
    expect(page.locator("#freshness")).to_contain_text("Checked")
    page.locator(".spot").last.click()
    expect(page.locator("dialog .primary")).to_be_enabled()


def test_book_from_list_with_map_offline(profile):
    page = profile(1280)
    page.goto("/#explore")
    response = page.request.post(
        "/api/account/register", data={"name": "mapdriver", "password": "fictional"}
    )
    assert response.ok
    page.route("**/pune.svg", lambda route: route.abort())
    page.reload()
    expect(page.locator("#map-fallback")).to_be_visible()
    page.get_by_role("searchbox").fill("Gulmohar")
    page.locator(".spot").click()
    page.locator("dialog form .primary").click()
    expect(page.locator("#booking-1")).to_contain_text("Confirmed")


def test_late_refresh_cannot_replace_new_data(profile):
    page = profile(1280)
    page.route("**/api/market", market_fixture)
    page.goto("/#explore")
    expect(page.locator(".spot")).to_have_count(2)
    held = []
    page.route("**/api/market", lambda route: held.append(route), times=1)
    with page.expect_request("**/api/market"):
        page.click("#refresh-availability")
    with page.expect_response("**/api/market"):
        page.click("#refresh-availability")
    expect(page.locator("#main")).to_have_attribute("aria-busy", "false")
    held[0].fulfill(
        json={"stations": [], "areas": [], "now": EXAMPLE["response"]["checked_at"]}
    )
    expect(page.locator(".spot")).to_have_count(2)
    expect(page.locator("#reconnect")).to_be_hidden()


@pytest.mark.parametrize("case", ["blackout", "paused", "buffer", "overdue"])
def test_schedule_filters_share_one_result_set(profile, case):
    page = profile(1280)
    site = EXAMPLE["site"]
    first, second = site["units"]
    day = EXAMPLE["query"]["day"]

    def snapshot(route):
        station = dict(site, id=site["station"], enabled=1, kind="Home")
        if case == "blackout":
            station["blackouts"] = [day]
        elif case == "paused":
            station["enabled"] = 0
        elif case == "buffer":
            station["units"] = [dict(first, buffer_minutes=15), second]
        else:
            station["units"] = [dict(first, unavailable=True), second]
        route.fulfill(
            json={
                "user": None,
                "areas": ["Koregaon Park"],
                "now": EXAMPLE["response"]["checked_at"],
                "stations": [station],
                "busy": [dict(EXAMPLE["booking"], end=12)],
                "bookings": [],
                "notifications": [],
            }
        )

    page.route("**/api/market", snapshot)
    page.goto("/#explore")
    page.fill("#date", day)
    page.select_option("#time", "12")
    page.click("#search")
    expected = [] if case in ("blackout", "paused") else [second["unit_id"]]
    assert keys(page, ".spot") == keys(page, ".pin") == expected


def test_live_radius_and_failure(profile):
    page = profile(1280)
    page.goto("/#explore")
    page.click("#advanced")
    page.select_option("dialog [name=area]", "0")
    page.select_option("dialog [name=radius]", "2")
    with page.expect_response("**/api/discovery?*"):
        page.click("dialog .primary")
    expect(page.locator("#search-state")).to_contain_text("Koregaon Park")
    expect(page.locator(".spot").first).to_contain_text("~0 km")
    assert keys(page, ".spot") == keys(page, ".pin")
    page.route("**/api/discovery**", lambda r: r.abort())
    page.click("#search")
    expect(page.locator("#search-state")).to_contain_text("Search unavailable")
    expect(page.locator("#freshness")).to_contain_text("out of date")
    page.unroute("**/api/discovery**")
    page.click("#refresh-availability")
    expect(page.locator("#search-state")).to_contain_text("Koregaon Park")
    expect(page.locator("#freshness")).to_contain_text("Checked")


STYLE = "https://tiles.openfreemap.org/styles/positron"


def background_style(route):
    # Exercise the actual vendored renderer with a deterministic, offline style.
    route.fulfill(
        json={
            "version": 8,
            "sources": {},
            "layers": [
                {
                    "id": "background",
                    "type": "background",
                    "paint": {"background-color": "#edf2f0"},
                }
            ],
        }
    )


@pytest.mark.parametrize("width", [390, 1440])
def test_street_map(profile, width):
    page = profile(width, street=True)
    page.route(STYLE, background_style)
    page.goto("/#explore")
    panel = page.locator("#map")
    expect(panel).to_have_attribute("data-state", "ready", timeout=12000)
    expect(panel).to_have_attribute("data-mode", "street")
    expect(page.locator(".map-credit")).to_be_visible()
    assert keys(page, ".pin") == keys(page, ".spot")
    assert page.evaluate("streetMap.getBounds().contains([73.89, 18.54])")
    page.click('[data-zoom="-1"]')
    page.wait_for_function("!streetMap.isMoving()")
    before = page.evaluate("streetMap.getZoom()")
    page.locator(".cluster").first.click()
    page.wait_for_function(
        "z => !streetMap.isMoving() && streetMap.getZoom() > z", arg=before
    )
    page.click("#fit-map")
    page.get_by_role("searchbox").fill("Riverside")
    expect(page.locator(".pin")).to_have_count(1)
    assert keys(page, ".pin") == keys(page, ".spot")
    assert page.evaluate("streetMap.getBounds().contains([73.90,18.55])")
    page.click(".pin")
    expect(page.locator("#dialog-title")).to_contain_text("Riverside Plaza")
    page.keyboard.press("Escape")
    expect(page.locator(".pin")).to_be_focused()
    page.evaluate("window.initialMap = streetMap")
    page.click("#refresh-availability")
    expect(page.locator("#main")).to_have_attribute("aria-busy", "false")
    assert page.evaluate("initialMap === streetMap")
    page.click('nav a[href="#host"]')
    expect(panel).to_have_count(0)
    assert page.evaluate("streetMap === null")


def test_street_map_outage_and_retry(profile):
    page = profile(1280, street=True)
    page.route(STYLE, background_style)
    page.route(STYLE, lambda route: route.abort(), times=1)
    page.goto("/#explore")
    panel = page.locator("#map")
    expect(panel).to_have_attribute("data-mode", "illustration")
    page.get_by_role("searchbox").fill("Palm Court")
    expect(page.locator(".pin")).to_be_visible()
    page.click("#retry-tiles")
    expect(panel).to_have_attribute("data-mode", "street")
    expect(panel).to_have_attribute("data-state", "ready", timeout=12000)
    expect(page.locator(".spot")).to_have_count(1)
    expect(page.locator(".pin")).to_be_visible()
    assert keys(page, ".spot") == keys(page, ".pin")


def test_street_shared_units(profile):
    page = profile(1280, street=True)
    page.route("**/api/market", market_fixture)
    page.route(STYLE, background_style)
    page.goto("/#explore")
    expect(page.locator("#map")).to_have_attribute("data-state", "ready", timeout=12000)
    expect(page.locator("#map")).to_have_attribute("data-mode", "street")
    expect(page.locator(".pin-group")).to_have_count(1)
    expect(page.locator(".pin")).to_have_count(2)
    page.locator(".pin").last.click()
    expect(page.locator("#dialog-title")).to_contain_text("Unit 2")
    expect(page.locator(".spot.chosen")).to_have_attribute(
        "data-spot", EXAMPLE["site"]["units"][1]["unit_id"]
    )


def test_street_tile_failure_preserves_search(profile):
    page = profile(1280, street=True)
    page.route(
        STYLE,
        lambda route: route.fulfill(
            json={
                "version": 8,
                "sources": {
                    "base": {
                        "type": "raster",
                        "tiles": ["https://tiles.openfreemap.org/test/{z}/{x}/{y}.png"],
                    }
                },
                "layers": [{"id": "streets", "type": "raster", "source": "base"}],
            }
        ),
    )
    with page.expect_request("https://tiles.openfreemap.org/test/**"):
        page.goto("/#explore")
    expect(page.locator("#map")).to_have_attribute("data-mode", "illustration")
    page.get_by_role("searchbox").fill("Riverside")
    page.click(".spot")
    expect(page.locator("#dialog-title")).to_contain_text("Riverside Plaza")


@pytest.mark.parametrize("width,street", [(390, False), (1440, True)])
def test_nearby_private_search(profile, width, street):
    page = profile(width, street=street)
    if street:
        page.route(STYLE, background_style)
    # Simulated device location, offset from all public points.
    page.context.set_geolocation(
        {"latitude": 18.551234, "longitude": 73.903456, "accuracy": 80}
    )
    page.context.grant_permissions(["geolocation"])
    requests = []
    page.on("request", lambda r: requests.append((r.url, r.post_data)))
    page.goto("/#explore")
    expect(page.locator("#map")).to_have_attribute("data-state", "ready", timeout=12000)
    expect(page.locator("#near-radius")).to_be_hidden()
    expect(page.locator(".spot")).to_have_count(8)
    page.click("#locate")
    expect(page.locator("#near-radius")).to_have_value("10")
    page.select_option("#near-radius", "50")
    expect(page.locator(".spot")).to_have_count(8)
    expect(page.locator(".spot").first).to_contain_text("Riverside Plaza")
    expect(page.locator(".spot").first).to_contain_text("~0.3 km")
    expect(page.locator("#sort option").first).to_have_text("Nearest first")
    assert keys(page, ".pin") == keys(page, ".spot")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    if street:
        expect(page.locator("#my-position")).to_be_in_viewport()
    else:
        expect(page.locator("#my-position")).to_have_count(0)
    page.select_option("#near-radius", "1")
    expect(page.locator(".spot")).to_have_count(1)
    page.select_option("#plug", "Type 2")
    expect(page.locator(".empty")).to_contain_text("within 1 km")
    page.select_option("#near-radius", "2")
    page.fill("#date", "2026-12-18")
    page.select_option("#time", "10")
    with page.expect_response("**/api/discovery?*") as response:
        page.click("#search")
    assert "radius_km" not in response.value.url
    expect(page.locator(".spot").first).to_contain_text("Gulmohar")
    assert keys(page, ".spot") == keys(page, ".pin")
    page.click("#refresh-availability")
    expect(page.locator("#near-radius")).to_have_value("2")
    expect(page.locator(".spot").first).to_contain_text("~1.8 km")
    page.click("#locate")
    expect(page.locator("#near-radius")).to_be_hidden()
    expect(page.locator("#my-position")).to_have_count(0)
    expect(page.locator(".spot").first).not_to_contain_text(" km")
    assert page.evaluate("nearby === null")
    stored = page.evaluate("JSON.stringify([localStorage, sessionStorage])")
    for token in ("18.551", "73.903", "lat=", "lon="):
        assert token not in str(requests) and token not in stored


@pytest.mark.parametrize(
    "code,message", [(1, "denied"), (2, "unavailable"), (3, "timed out")]
)
def test_nearby_error_keeps_manual_search(profile, code, message):
    page = profile(1280)
    page.add_init_script(f"""navigator.geolocation.getCurrentPosition = (ok, fail) => {{
      window.called = true
      fail({{code:{code}}})
    }}""")
    page.goto("/#explore")
    expect(page.locator("#locate")).to_be_visible()
    assert not page.evaluate("window.called")
    page.click("#locate")
    expect(page.locator("#location-state")).to_contain_text(message)
    expect(page.locator(".spot")).to_have_count(8)
    page.click("#advanced")
    page.select_option("dialog [name=area]", "0")
    page.click("dialog .primary")
    expect(page.locator(".spot")).to_have_count(1)
    expect(page.locator("#location-state")).to_be_empty()


@pytest.mark.parametrize("cancel", ["#reset", "#locate", 'nav a[href="#host"]'])
def test_nearby_late_response(profile, cancel):
    page = profile(1280)
    page.add_init_script(
        "navigator.geolocation.getCurrentPosition = ok => { window.completeFix = ok }"
    )
    page.goto("/#explore")
    page.click("#locate")
    expect(page.locator("#locate")).to_contain_text("Cancel")
    page.click(cancel)
    if cancel.startswith("nav"):
        expect(page.locator("#map")).to_have_count(0)
    page.evaluate("completeFix({coords:{latitude:1,longitude:1,accuracy:1}})")
    if cancel.startswith("nav"):
        page.click('nav a[href="#explore"]')
    expect(page.locator(".spot")).to_have_count(8)
    expect(page.locator("#near-radius")).to_be_hidden()
    assert page.evaluate("nearby === null")


def test_nearby_outside_pune_and_manual_centre(profile):
    page = profile(390)
    page.context.grant_permissions(["geolocation"])
    page.context.set_geolocation({"latitude": 0, "longitude": 0, "accuracy": 2500})
    page.goto("/#explore")
    page.click("#locate")
    expect(page.locator(".empty")).to_contain_text("within 10 km")
    expect(page.locator("#location-state")).to_contain_text("accuracy is low")
    expect(page.locator(".pin")).to_have_count(0)
    page.click("#advanced")
    page.select_option("dialog [name=area]", "0")
    page.select_option("dialog [name=radius]", "2")
    page.click("dialog .primary")
    expect(page.locator("#near-radius")).to_be_hidden()
    expect(page.locator("#search-state")).to_contain_text("Koregaon Park")
    expect(page.locator(".spot").first).to_contain_text("~0 km")
    assert page.evaluate("nearby === null")
    page.click("#locate")
    expect(page.locator(".empty")).to_contain_text("within 2 km")
    page.click("#reset")
    expect(page.locator(".spot")).to_have_count(8)
    expect(page.locator("#location-state")).to_be_empty()
    assert page.evaluate("nearby === null")


@pytest.mark.parametrize("width,street", [(390, False), (1280, True)])
def test_pune_places_and_route(profile, width, street):
    page = profile(width, street=street)
    if street:
        page.route(STYLE, background_style)
    seen = []
    page.on("request", lambda req: seen.append(req.url))
    page.goto("/#explore")
    search = page.get_by_role("searchbox")
    search.fill("Pune Junct")
    expect(page.locator(".suggestions [role=option]").first).to_contain_text(
        "Pune Junction"
    )
    search.press("ArrowDown")
    search.press("Enter")
    expect(page.locator("#location-state")).to_contain_text("Near Pune Junction")
    expect(page.locator(".spot").first).to_be_visible()
    assert keys(page, ".pin") == keys(page, ".spot")
    page.locator(".spot").first.click()
    page.click("#directions summary")
    expect(page.locator(".trip-stats")).to_contain_text("min by car")
    if street:
        page.wait_for_function("detailMap?.getLayer('route') != null")
    else:
        expect(page.locator(".route-result svg")).to_be_visible()
    page.click(".next-leg")
    expect(page.locator(".leg-info")).to_contain_text("1 of")
    page.click(".previous-leg")
    expect(page.locator(".leg-info")).to_be_empty()
    page.fill('[aria-label="Search route start"]', "North Main Road")
    page.locator("dialog [role=option]").first.click()
    expect(page.locator("dialog .trip-stats")).to_be_visible()
    page.select_option('[aria-label="Route start"]', "3")
    expect(page.locator("dialog .trip-stats")).to_be_visible()
    assert page.evaluate(
        "document.querySelector('dialog').scrollWidth <= document.querySelector('dialog').clientWidth + 1"
    )
    page.keyboard.press("Escape")
    assert page.evaluate("detailMap === null")
    assert sum(url.endswith("/data/pune.json.gz") for url in seen) == 1
    assert not any(
        "junct" in url.lower() or "north%20main" in url.lower() for url in seen
    )
    page.click("#locate")
    expect(page.locator(".spot")).to_have_count(8)


def test_host_pin_saves_only_area(profile):
    page = profile(1280, street=True)
    page.route(STYLE, background_style)
    assert page.request.post(
        "/api/account/register", data={"name": "map_host", "password": "fictional"}
    ).ok
    page.goto("/#host")
    page.click("#publish")
    page.fill("[name=title]", "Map Court")
    page.click("#host-pin summary")
    box = page.locator(".detail-map")
    page.wait_for_function("detailMap?.loaded()")
    expect(page.locator("#host-pin [role=status]")).to_contain_text("North Main Road")
    point = page.evaluate(
        "() => {const {x,y} = detailMap.project([73.9,18.55]);return {x,y}}"
    )
    box.click(position=point)
    expect(page.locator("dialog [name=area]")).to_have_value("1")
    status = page.locator("#host-pin [role=status]")
    expect(status).to_contain_text("Kalyani Nagar")
    assert status.inner_text().startswith("Near ")
    with page.expect_request("**/api/stations") as request:
        page.click("dialog .primary")
    body = request.value.post_data_json
    assert body["area"] == 1
    assert not {"lat", "lon", "address", "point", "public_point"} & body.keys()
    page.click("[data-edit]")
    expect(page.locator("dialog [name=area]")).to_have_value("1")
    page.click("#host-pin summary")
    page.fill("#host-pin input", "Pune Junc")
    page.locator("dialog [role=option]").first.click()
    expect(page.locator("dialog [name=area]")).not_to_have_value("1")
    page.click("dialog .primary")
    expect(page.locator("dialog")).not_to_be_visible()


def test_pune_extract_missing_preserves_directory(profile):
    page = profile(390)
    page.route("**/data/pune.json.gz", lambda r: r.abort())
    page.goto("/#explore")
    page.get_by_role("searchbox").fill("Riverside")
    expect(page.locator(".suggestions")).to_contain_text("unavailable")
    page.keyboard.press("Escape")
    page.click(".spot")
    page.click("#directions summary")
    page.select_option('[aria-label="Route start"]', "0")
    expect(page.locator(".route-result")).to_contain_text("unavailable")
    expect(page.locator("dialog")).to_contain_text("Public demo station")


def test_pune_route_rules_and_geocoding(profile):
    page = profile(1280)
    page.goto("/#explore")
    result = page.evaluate(
        """() => {
          const a = [73.88,18.54], b = [73.89,18.54], c = [73.90,18.54], d = [73.89,18.55]
          const network = {
            bounds:[73.81,18.475,73.97,18.605], coords:[a,b,c,d], isolated:[],
            names:['','First Road','Direct','Detour'],
            roads:[[1,-36,0,1],[2,36,1,2],[3,36,1,3,2]],
            places:[['Station','First Road',...a]], rules:[[1,0,1,false]]
          }
          const index = createPuneIndex(network)
          const trip = index.route(a,c)
          return {
            roads:trip.legs.map(l => l.name), metres:trip.metres, seconds:trip.seconds,
            oneWay:index.route(b,a), outside:index.route([72,18],a),
            tooFar:index.route([73.95,18.59],a), same:index.route(a,a).metres,
            street:index.reverse([73.885,18.54]), landmark:index.reverse(a),
            place:index.suggest('First Rd, Pune')[0].name
          }
        }"""
    )
    assert result["roads"] == ["First Road", "Detour"]
    assert result["seconds"] == pytest.approx(result["metres"] / 10)
    assert result["oneWay"] is result["outside"] is result["tooFar"] is None
    assert result["same"] == 0
    assert result["street"] == result["place"] == "First Road"
    assert result["landmark"] == "Station, First Road"


def test_pune_routes_connect_all_demo_areas(profile):
    page = profile(1280)
    page.goto("/#explore")
    page.wait_for_selector(".spot")
    missing = page.evaluate(
        """async () => {
          const index = await loadPune()
          const points = data.area_points.map(toXY)
          const missing = []
          for (const a of points) {
            for (const b of points) {
              if (a === b) continue
              const trip = index.route(a,b)
              if (!(trip?.metres > 0 && trip.seconds > 0)) missing.push([a,b])
            }
          }
          return missing
        }"""
    )
    assert missing == []
