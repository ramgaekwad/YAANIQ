# YAANIQ | EV charging marketplace

YAANIQ helps drivers find a charger and reserve time with a host. The local demo uses eight fictional Pune listings. Explore shows real Pune streets with fictional neighbourhood pins. Drivers can preview routes to the demo areas. The pins do not identify real chargers.

**Payment stays between driver and host.** They arrange it independently, for example through their own UPI apps. YAANIQ displays an estimated price and manages the reservation. It does not initiate, collect, verify or refund money. No money changes hands in the demo.

## Start here

| Goal | Read first | Then use |
| --- | --- | --- |
| Understand the driver and host experience | [Product requirements](docs/PRD.md) | [Acceptance criteria](docs/PRD.md#acceptance-criteria) |
| Decide what to build next | [Phase 3 implementation plan](docs/PHASE_3_IMPLEMENTATION_PLAN.md) | [Team responsibilities](docs/TEAM_RESPONSIBILITIES.md) |
| Change the application | [Architecture](docs/SYSTEM_ARCHITECTURE.md) | [API contracts](docs/API_CONTRACTS.md) and [database design](docs/DATABASE_DESIGN.md) |
| Verify a release | [Test plan](docs/TESTING_STRATEGY.md) | [Risk register](docs/RISK_REGISTER.md) |
| Revisit the separate battery project | [ML audit and setup](ml_project/docs/ML_AUDIT.md) | [Battery API example](ml_project/docs/API_CONTRACTS.md) |

## Upgrading to YAANIQ

Keep your existing `market.sqlite3`. Accounts, listings and bookings stay in place. Sign in again after restarting the server because the session cookie is now `yaaniq_session`.

If you configured environment variables, move their values to the following names before restarting. The previous names are no longer read.

| Variable | Purpose |
| --- | --- |
| `YAANIQ_COOKIE_SECURE` | Set to `true` for HTTPS deployments. Leave unset for local HTTP. |

## Run Phase 1 locally

Use Python 3.13 and PowerShell from the repository root. Skip the first two commands if the marketplace environment is ready.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/market-requirements.txt
node --check web/market.js
node --check web/map.js
node --check web/nearby.js
node --check web/pune.js
node --check web/navigation.js
node --check web/discovery.js
node --check web/inventory.js
node --check web/visits.js
.\.venv\Scripts\python.exe -B -m pytest tests/unit tests/integration tests/test_market.py -q -p no:cacheprovider
.\.venv\Scripts\python.exe -m uvicorn backend.market:app --host 127.0.0.1 --port 8010
```

On macOS or Linux, create the environment with `python3.13 -m venv .venv`, install `backend/market-requirements.txt` (and optionally `backend/dev-requirements.txt` for linting), and use `.venv/bin/python` for subsequent commands:

```bash
python3.13 -m venv .venv
.venv/bin/python -m pip install -r backend/market-requirements.txt
node --check web/market.js
node --check web/map.js
node --check web/nearby.js
node --check web/pune.js
node --check web/navigation.js
node --check web/discovery.js
node --check web/inventory.js
node --check web/visits.js
.venv/bin/python -B -m pytest tests/unit tests/integration tests/test_market.py -q -p no:cacheprovider
.venv/bin/python -m uvicorn backend.market:app --host 127.0.0.1 --port 8010
```

Open [Explore](http://127.0.0.1:8010/) or [API docs](http://127.0.0.1:8010/docs). Use fictional accounts and listings only. Stop the server with Ctrl+C.

## Verify the marketplace

Use Node 24 and Python 3.13. Activate the environment first with `.\.venv\Scripts\Activate.ps1` in PowerShell or `source .venv/bin/activate` in Bash. From the repository root run the following commands on either platform.

```sh
python -m pip install -r backend/market-requirements.txt -r backend/dev-requirements.txt
python -m playwright install --only-shell chromium
ruff check backend/app backend/market.py tests/unit tests/integration tests/browser tests/test_market.py
ruff format --check backend/app backend/market.py tests/unit tests/integration tests/browser tests/test_market.py
node --check web/market.js
node --check web/map.js
node --check web/nearby.js
node --check web/pune.js
node --check web/navigation.js
node --check web/discovery.js
node --check web/inventory.js
node --check web/visits.js
python -B -m pytest tests/unit tests/integration tests/test_market.py tests/browser -q -p no:cacheprovider
```

On a fresh Linux runner use `python -m playwright install --with-deps --only-shell chromium`. To use installed Chrome instead, set `YAANIQ_BROWSER_CHANNEL=chrome`. Each browser test starts a loopback server with temporary SQLite storage. No running demo or existing account is needed. The optional [pre-commit configuration](.pre-commit-config.yaml) runs the same static checks when installed with `pre-commit install` and the environment active.

See the [Phase 1 verification report](docs/PHASE_1_COMPLETION_REPORT.md) for local results and the outstanding release decision. The marketplace test suite runs independently of the [paused ML project](ml_project/README.md).

### Optional Phase 3 database assessment

The default server uses SQLite. The [Phase 3 HTTP and browser checks](docs/TESTING_STRATEGY.md#phase-3-http-and-browser-regression) run FastAPI against a disposable PostgreSQL/PostGIS service with generated accounts and listings. They leave the local demo database untouched.

To try the host editor locally, install the marketplace dependencies and run the following from the project root with Docker running. Use a fresh disposable service. Each launch generates eight fictional stations in a separate schema. Stopping the service removes all trial data.

```sh
python3 -m pip install -r backend/postgres-requirements.txt
(
  set -e
  compose_trial() { docker compose -f tests/postgis/compose.yaml -f tests/postgis/http.yaml "$@"; }
  compose_trial up -d --wait
  trap 'compose_trial down' EXIT
  endpoint=$(compose_trial port db 5432)
  export YAANIQ_TEST_PORT="${endpoint##*:}"
  python3 -m uvicorn backend.app.repo.postgres.demo:create_demo --factory --host 127.0.0.1 --port 8011
)
```

Open [the trial](http://127.0.0.1:8011), register a fictional account, publish a station in **Host space** and select **Units**. Add connectors to share a calendar or add a unit for independent bookings. To test fictional entrances, set `YAANIQ_DEMO_GATES=1` before starting the trial. See the [local verification report](docs/PHASE_3_COMPLETION_REPORT.md) for release limits.

### Location privacy in the trial

Only fictional neighbourhoods appear on charger pins. Use a name such as **Demo Court**. The app checks listing names for common address, coordinate and contact patterns. Screening can miss identifying text or reject a harmless name, so keep all details fictional.

The optional PostgreSQL trial supports three fictional entrances. Sharing is off by default. With the trial enabled, open **Host space → Demo entrance** to set a label. Select **Stop sharing and remove entrance** and save to revoke access. Changing the neighbourhood or archiving the listing also removes the old label.

Only the assigned driver can open **My bookings → Demo entrance**. For a confirmed 10:00–11:00 booking the window runs from 09:45 until just before 11:00 IST. An active visit retains access until it ends. Each view lasts up to ten seconds and closes on a failed access check. The label never serves as a map or route destination.

## Explore Pune demo chargers

Try **Pune Junction** or **North Main Road** in Explore. Pick a suggestion with the mouse or use the arrow keys and Enter. The list and pins show nearby chargers. **Clear place** removes the search centre.

Open a listing and choose **Directions to demo area**. Start from the current search centre, a neighbourhood or another street or landmark. **Preview route** steps through the roads. Driving distance and ETA use nearby road points and estimated speeds without live traffic. A route outline remains available when the street map fails. Do not use these previews for live navigation.

In **Host space**, publish or edit a listing and open **Choose neighbourhood on map**. Search for a public place, click the map or drag the pin. The editor shows a nearby landmark or road and selects the nearest demo neighbourhood within 5 km. Only the selected neighbourhood is saved. Keep private addresses out of the demo.

Place search and driving previews run in the browser using a bundled [OpenStreetMap extract](web/data/README.md) covering part of Pune. No geocoding or routing account is needed. Street names use representative points and address coverage is partial.

Choose **Use my location** for a one-time nearby search on localhost or HTTPS. Allow location access when prompted. YAANIQ shows the nearest matches first within 5 km, or reuses a radius you already selected. Change the radius to 1, 2, 5, 10 or 25 km. A blue dot on the street map shows your approximate position when there are results. If you're outside the demo area or prefer manual search, choose a Pune neighbourhood in **More filters**.

YAANIQ rounds your coordinates to three decimal places and calculates straight-line distances in the browser. The app keeps the reading in memory while you explore. **Clear location**, **Reset**, switching to a manual centre, leaving Explore or signing out discards it. To get a fresh reading, clear the previous one and select **Use my location** again. The browser controls its own location permission. See [browser geolocation requirements](https://developer.mozilla.org/en-US/docs/Web/API/Geolocation/getCurrentPosition).

Select **More filters** to search within a radius of a fictional neighbourhood centre. Distances are approximate. Filter by connector and choose a date, time and duration, then select **Search**. The list and map share the same results. Zoom in and drag the map, or focus it and use the arrow keys. Select a pin to review the matching unit. Select a grouped marker to zoom in, then choose a price to open the same details as the directory card.

The browser loads [MapLibre GL JS](web/vendor/maplibre-gl/LICENSE.txt) locally. [OpenFreeMap](https://openfreemap.org/) supplies the free Positron street map. No account, billing setup, API key or paid fallback is used. A network connection and WebGL are needed for street detail. The provider receives normal browser requests for the viewed area, including the IP address. YAANIQ renders prices and booking information locally.

If the provider fails, Explore switches to a labelled Pune illustration. Select **Retry street map** when service returns. If the illustration also fails, continue from the list or select **Retry map**. If availability is more than a minute old or a refresh fails, close the booking dialog and select **Refresh availability** before booking.

## Try both sides of a booking

1. **Host** — Sign up, open Host space and publish a Type 2 home charger from 07:00 to 22:00 at ₹60/hour. Use a fictional name.
2. **Driver** — Sign out and create a different account, or use a separate browser profile. Find the listing and request tomorrow from 10:00 to 12:00 IST. The estimated price is ₹120.
3. **Host** — Refresh Host space and accept the request. Competing requests for the same time are declined.
4. **Driver** — Refresh My bookings. Confirmed means the slot is reserved. Cancel to release it. No payment action is required.

Seeded homes confirm immediately. Public listings are for discovery only. For host approval, use a home you created with the other account.

## Try a simulated visit

Configure [the local visit key](docs/API_CONTRACTS.md#local-visit-setup) before starting the server. For a disposable database in a macOS or Linux shell, run the following once in the shell that starts Uvicorn.

```sh
export YAANIQ_VISIT_KEYS="$(python3 -c 'import json,secrets; print(json.dumps(dict(local=secrets.token_hex(32))))')"
```

Keep the same key across restarts when reusing a database. Use two signed-in browser profiles and a host-created listing. Seeded homes have no attending host.

1. In **My bookings**, open the confirmed booking near arrival and choose **Get arrival code**. The code appears once and lasts up to five minutes.
2. During the booked interval, refresh **Host space**, choose **Verify arrival**, and enter the six digits. Check the version with the driver first.
3. Choose **Finish visit** from the host account. Both accounts can open **Session summary** and **Visit history** after refreshing.

## Project files

| Path | Responsibility |
| --- | --- |
| [web/](web/) | Browser interface, filters, listing forms and interactive Pune map |
| [backend/market.py](backend/market.py) and [backend/app/](backend/app/) | Account, listing, schedule, notification, and booking routes, services, and SQLite repository |
| [backend/market-requirements.txt](backend/market-requirements.txt) | Marketplace runtime dependencies without ML packages |
| [backend/dev-requirements.txt](backend/dev-requirements.txt) | Pinned Ruff and Playwright dependencies |
| [tests/](tests/) | Unit, integration, and baseline marketplace tests |
| [docs/](docs/) | Delivery plan and technical references |

Local data persists in the ignored file `market.sqlite3`. Keep the demo on loopback. YAANIQ-201/202 add the internal lifecycle and [automatic SQLite upgrade](docs/DATABASE_DESIGN.md#upgrade-and-recovery). Stop old workers before startup. The [visit API](docs/API_CONTRACTS.md#local-visit-setup) is implemented. Check-in requires a configured key. The [Phase 2 report](docs/PHASE_2_COMPLETION_REPORT.md) covers the browser journey and verification limits. Battery research is paused and has no role in booking or pricing.

## License

[MIT](LICENSE)
