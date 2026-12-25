# YAANIQ | EV charging marketplace

YAANIQ helps drivers find EV chargers in Pune, compare estimated prices and reserve a time with a host. Hosts manage listings, schedules and booking requests. The demo starts with **eight fictional listings** on a real street map. Use fictional accounts and locations throughout.

**Phase 5 is in local rehearsal. Real invitations are deferred.** Start with the [implementation plan](docs/PHASE_5_IMPLEMENTATION_PLAN.md), [operating guide](docs/PHASE_5_RUNBOOK.md) and [decision record](docs/PHASE_5_DECISION.md).

Try the [report queue](#try-the-phase-4-report-queue) and [fictional listing review](#try-a-fictional-listing-review). The [Phase 4 report](docs/PHASE_4_COMPLETION_REPORT.md) records the tests and remaining release checks.

[Phase 3 Marketplace CI passed on `75d77c8`](https://github.com/ramgaekwad/YAANIQ/actions/runs/51510129140). The [Phase 3 report](docs/PHASE_3_COMPLETION_REPORT.md) covers database recovery, discovery performance and the reviews still needed before a pilot.

| Choose a mode | What you can try | Data |
| --- | --- | --- |
| [SQLite demo](#run-the-marketplace-locally) · default | Explore, publish a charger, book a slot and simulate a visit | `market.sqlite3` persists across restarts |
| [PostgreSQL/PostGIS trial](#optional-phase-3-database-assessment) · Docker | Add independent charging units, share connectors on a unit and test restricted entrance details | Generated data in a disposable database |
| [Phase 5 rehearsal](#run-the-phase-5-rehearsal) | Rehearse a failed release, restore listing holds and try local HTTPS | Temporary fictional SQLite records only |

The app displays estimates in INR and uses IST for bookings. Drivers and hosts arrange payment independently. YAANIQ does not collect, verify or refund payments. Charging visits are simulated. No money changes hands in the demo.

## Run the marketplace locally

The SQLite demo needs Python and a browser. Use Python 3.13 to match CI or 3.14 as tested locally. Run the commands below from the repository root. If you already have a configured `.venv`, skip the first command.

### macOS or Linux

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r backend/market-requirements.txt
.venv/bin/python -m uvicorn backend.market:app --host 127.0.0.1 --port 8010
```

### Windows PowerShell

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/market-requirements.txt
.\.venv\Scripts\python.exe -m uvicorn backend.market:app --host 127.0.0.1 --port 8010
```

Open [Explore](http://127.0.0.1:8010/) or the [interactive API docs](http://127.0.0.1:8010/docs). Stop the server with Ctrl+C. If you want to check in during a visit, [configure a visit key](#try-a-simulated-visit) before starting the server.

### Upgrading to YAANIQ

Keep your existing `market.sqlite3` and stop older server processes before restarting. The app [upgrades recognized SQLite databases](docs/DATABASE_DESIGN.md#upgrade-and-recovery) at startup. Keep the database and its backups private. Sign in again if you used the previous cookie name. The current session cookie is `yaaniq_session`.

| Setting | When to use it |
| --- | --- |
| `YAANIQ_COOKIE_SECURE` | Set to `true` for HTTPS. Leave unset for local HTTP. |
| `YAANIQ_VISIT_KEYS` | Required for issuing and verifying [arrival codes](docs/API_CONTRACTS.md#local-visit-setup). Keep keys private and stable across restarts. |
| `YAANIQ_DEMO_GATES` | Set to `1` in the PostgreSQL trial to enable fictional entrance labels. Off by default. |
| `YAANIQ_TEST_PORT` | The trial script sets this to the temporary database's loopback port. Leave unset for SQLite tests. |

## Run the Phase 5 rehearsal

After installing the marketplace dependencies, run the following from the repository root.

```sh
.venv/bin/python -B -m backend.app.pilot
```

The drill creates five fictional accounts, exercises an attended booking, rejects a competing request, suspends a listing and restores an isolated backup. Expect a JSON summary with `recovery` set to `passed` and `decision` set to `defer`. It leaves your existing demo untouched.

For the interactive [HTTPS rehearsal](docs/PHASE_5_RUNBOOK.md#try-the-browser-rehearsal), use a local development certificate and select **Test guide** in the header. The rehearsal uses an illustrated map, disables device location and discards its records on normal shutdown. The regular demo keeps the street map and its existing settings.

## Explore Pune demo chargers

### Find a place and preview a route

Try **Pune Junction** or **North Main Road** in Explore. Pick a suggestion with the mouse or use the arrow keys and Enter. The list and pins show nearby chargers. **Clear place** removes the search centre.

Open a listing and choose **Directions to demo area**. Start from the current search centre, a neighbourhood or another street or landmark. **Preview route** steps through the roads. Driving distance and ETA use nearby road points and estimated speeds without live traffic. A route outline remains available when the street map fails. Do not use these previews for live navigation.

In **Host space**, publish or edit a listing and open **Choose neighbourhood on map**. Search for a public place, click the map or drag the pin. The editor shows a nearby landmark or road and selects the nearest demo neighbourhood within 5 km. Only the selected neighbourhood is saved. Keep private addresses out of the demo.

Place search and driving previews run in the browser using a bundled [OpenStreetMap extract](web/data/README.md) covering part of Pune. No geocoding or routing account is needed. Street names use representative points and address coverage is partial.

### Search near your location

Choose **Use my location** for a one-time nearby search on localhost or HTTPS. Allow location access when prompted. YAANIQ shows the nearest matches first within 5 km, or reuses a radius you already selected. Change the radius to 1, 2, 5, 10 or 25 km. A blue dot on the street map shows your approximate position when there are results. If you're outside the demo area or prefer manual search, choose a Pune neighbourhood in **More filters**.

YAANIQ rounds your coordinates to three decimal places and calculates straight-line distances in the browser. The app keeps the reading in memory while you explore. **Clear location**, **Reset**, switching to a manual centre, leaving Explore or signing out discards it. To get a fresh reading, clear the previous one and select **Use my location** again. The browser controls its own location permission. See [browser geolocation requirements](https://developer.mozilla.org/en-US/docs/Web/API/Geolocation/getCurrentPosition).

Select **More filters** to search within a radius of a fictional neighbourhood centre. Distances are approximate. Filter by connector and choose a date, time and duration, then select **Search**. The list and map share the same results. Zoom in and drag the map, or focus it and use the arrow keys. Select a pin to review the matching unit. Select a grouped marker to zoom in, then choose a price to open the same details as the directory card.

### Street map and fallback

The browser loads [MapLibre GL JS](web/vendor/maplibre-gl/LICENSE.txt) locally. [OpenFreeMap](https://openfreemap.org/) supplies the free Positron street map. No account, billing setup, API key or paid fallback is used. A network connection and WebGL are needed for street detail. The provider receives normal browser requests for the viewed area, including the IP address. YAANIQ renders prices and booking information locally.

If the provider fails, Explore switches to a labelled Pune illustration. Select **Retry street map** when service returns. If the illustration also fails, continue from the list or select **Retry map**. If availability is more than a minute old or a refresh fails, close the booking dialog and select **Refresh availability** before booking.

## Try both sides of a booking

1. **Host** — Sign up, open Host space and publish a Type 2 home charger from 07:00 to 22:00 at ₹60/hour. Use a fictional name.
2. **Driver** — Sign out and create a different account, or use a separate browser profile. Find the listing and request tomorrow from 10:00 to 12:00 IST. The estimated price is ₹120.
3. **Host** — Refresh Host space and accept the request. Competing requests for the same time are declined.
4. **Driver** — Refresh My bookings. Confirmed means the slot is reserved. Cancel before the start time to release it. No payment action is required.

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

## Try the Phase 4 report queue

Use the default SQLite demo with four separate browser profiles. Register a fictional host, a driver and two staff accounts named `triage_demo` and `review_demo`. Staff permissions are granted locally. Run these commands from the repository root after registration.

```sh
.venv/bin/python -m backend.app.staff market.sqlite3 grant triage_demo support
.venv/bin/python -m backend.app.staff market.sqlite3 grant review_demo reviewer
```

1. Keep the reviewer account number printed by the second command. Refresh both staff profiles.
2. In **Host space**, publish a fictional Type 2 charger. As the driver, request a future slot at that listing. Leave the request pending so the host can correct the connector during this walkthrough.
3. In **My bookings**, choose **Report listing** → **Wrong connector** → **Send report**.
4. As support, open the account menu and choose **Report queue**. Open the case, enter the reviewer number and choose **Assign reviewer**.
5. As the reviewer, open **Report queue**. Inspect the details, select **Suspend · Wrong connector** and choose **Suspend listing**. Refresh Explore to see the listing disappear. The pending request is declined. Confirmed and active visits remain intact and can prevent equipment edits until resolved.
6. As the host, refresh **Host space**, edit the connector to CCS2 and save. Select **Submit correction** → **Send for review**.
7. As the assigned reviewer, reopen the case, verify the new connector and choose **Lift hold**. The listing returns only if the host has it enabled, it is still unarchived and no other hold remains. Declined requests stay declined.
8. Check **Alerts** as the driver and host. Delivery runs locally in the background. The browser normally refreshes every 20 seconds. To see a dismissal instead, submit a separate report and choose **Dismiss report** during review.

To remove a staff permission, repeat the grant command with `revoke`. A revoked reviewer's cases return to support for reassignment. Existing holds remain effective. A reviewer can also lift an erroneous hold by choosing **Suspended in error**. The [evidence reviewer](#try-a-fictional-listing-review) has a separate permission.

If repeated delivery attempts fail, resolve the database issue first. Run `.venv/bin/python -m backend.app.staff market.sqlite3 retry-alerts` to requeue exhausted deliveries. The worker never sends email, SMS or external messages.

## Try a fictional listing review

The **Demo listing reviewed** label means a reviewer inspected the fictional permission record and connector checklist for this specific revision. It makes no claim about identity, safety or availability. Unreviewed listings can still be booked in the demo.

Use the SQLite server and separate browser profiles for the listing owner, support and an evidence reviewer. Register fictional accounts called `triage_demo` and `evidence_demo` if needed. Keep the reviewer independent of the listing and its bookings. Run from the project root.

```sh
.venv/bin/python -m backend.app.staff market.sqlite3 grant triage_demo support
.venv/bin/python -m backend.app.staff market.sqlite3 grant evidence_demo evidence_reviewer
```

1. As the host, publish a fictional listing. In **Host space**, choose **Listing review**, select the permission record and matching connector checklist, then **Submit for review**. Only preset examples are accepted.
2. As support, refresh and choose **Listing reviews** from the account menu. Assign the reviewer number printed by the second command. Support can assign work without seeing the evidence.
3. As the evidence reviewer, refresh and open **Listing reviews** → **Review evidence**. Choose **Approve this revision** or request a correction. Try the incomplete record to see the changes-requested path. The host can resubmit and support can assign the new request.
4. Refresh Explore after approval to see the label. In **Host space**, open **Listing review** → **Withdraw evidence**, then refresh Explore again. The label disappears. An edit or expiry also invalidates the label. Reviewing a suspended listing never lifts its hold.

The demo keeps selections for up to 24 hours. The restricted view closes after at most 30 seconds. Never upload real documents or collect personal information in this demo. Use the [restore procedure](docs/DATABASE_DESIGN.md#recover-a-demo-snapshot) for backups because an older file may contain withdrawn selections.

## Optional Phase 3 database assessment

The default server uses SQLite. The [Phase 3 HTTP and browser checks](docs/TESTING_STRATEGY.md#phase-3-http-and-browser-regression) run FastAPI against a disposable PostgreSQL/PostGIS service with generated accounts and listings. They leave the local demo database untouched.

After the Python setup above, start Docker Desktop or Docker Engine with Compose. Run this block in Bash or Zsh from the repository root. Each launch creates a separate database with a fresh [PostgreSQL v7 schema](docs/DATABASE_DESIGN.md#phase-4-report-storage). Ctrl+C stops the server and removes the trial service and its data.

```sh
.venv/bin/python -m pip install -r backend/postgres-requirements.txt
(
  set -e
  export COMPOSE_PROJECT_NAME="yaaniq-demo-$$"
  compose_trial() { docker compose -f tests/postgis/compose.yaml -f tests/postgis/http.yaml "$@"; }
  compose_trial up -d --wait
  trap 'compose_trial down' EXIT
  endpoint=$(compose_trial port db 5432)
  export YAANIQ_TEST_PORT="${endpoint##*:}"
  .venv/bin/python -m uvicorn backend.app.repo.postgres.demo:create_demo --factory --host 127.0.0.1 --port 8011
)
```

Open [the trial](http://127.0.0.1:8011), register a fictional account, publish a station in **Host space** and select **Units**. Add connectors to share a calendar or add a unit for independent bookings. To test fictional entrances, run `export YAANIQ_DEMO_GATES=1` before starting the trial. See the [Phase 3 verification report](docs/PHASE_3_COMPLETION_REPORT.md) for release limits.

### Location privacy in the trial

Public pins show a shared neighbourhood point. They do not identify a private entrance. Use a name such as **Demo Court**. The app checks listing names for common address, coordinate and contact patterns. Screening can miss identifying text or reject a harmless name, so keep all details fictional.

The PostgreSQL trial supports three fictional entrance labels. Sharing is off by default. With `YAANIQ_DEMO_GATES=1`, open **Host space → Demo entrance** to set a label. Select **Stop sharing and remove entrance** and save to revoke access. Changing the neighbourhood or archiving the listing also removes the old label.

Only the assigned driver can open **My bookings → Demo entrance**. For a confirmed 10:00–11:00 booking the window runs from 09:45 until just before 11:00 IST. An active visit retains access until it ends. Each view lasts up to ten seconds and closes on a failed access check. The label never serves as a map or route destination.

## Verify the marketplace

Use Node 24 and Python 3.13 to match CI. The HTTPS browser test also needs OpenSSL with support for `req -addext` on your PATH. Activate the environment first with `.\.venv\Scripts\Activate.ps1` in PowerShell or `source .venv/bin/activate` in Bash. From the repository root run the following commands on either platform.

```sh
python -m pip install -r backend/market-requirements.txt -r backend/dev-requirements.txt
python -m playwright install --only-shell chromium
ruff check backend/app backend/market.py tests
ruff format --check backend/app backend/market.py tests
node --check web/market.js
node --check web/map.js
node --check web/nearby.js
node --check web/pune.js
node --check web/navigation.js
node --check web/discovery.js
node --check web/inventory.js
node --check web/visits.js
node --check web/operations.js
node --check web/reviews.js
python -B -m pytest tests/unit tests/integration tests/test_market.py tests/browser -q -p no:cacheprovider
```

On a fresh Linux runner use `python -m playwright install --with-deps --only-shell chromium`. To use installed Chrome instead, set `YAANIQ_BROWSER_CHANNEL=chrome`. Each browser test starts a loopback server with temporary SQLite storage. No running demo or existing account is needed. The optional [pre-commit configuration](.pre-commit-config.yaml) runs a subset of the static checks when installed with `pre-commit install` and the environment active.

For PostgreSQL, follow the [migration, recovery and regression instructions](docs/TESTING_STRATEGY.md#phase-3-http-and-browser-regression). The [optional HTTP load test](docs/TESTING_STRATEGY.md#discovery-load-test) checks availability with 5,000, 10,000 and 50,000 generated stations. See [measured response times](docs/PHASE_3_COMPLETION_REPORT.md#full-discovery-request-timings) for the test conditions and results.

## Documentation

| Goal | Read first | Then use |
| --- | --- | --- |
| Understand the driver and host experience | [Product requirements](docs/PRD.md) | [Acceptance criteria](docs/PRD.md#acceptance-criteria) |
| Review the pilot decision | [Phase 5 readiness](docs/PHASE_5_DECISION.md) | [Team responsibilities](docs/TEAM_RESPONSIBILITIES.md) |
| Review Phase 4 results | [Phase 4 verification](docs/PHASE_4_COMPLETION_REPORT.md) | [Acceptance checks](docs/PHASE_4_IMPLEMENTATION_PLAN.md#t12-acceptance-and-release-checks) |
| Review Phase 3 work | [Phase 3 implementation plan](docs/PHASE_3_IMPLEMENTATION_PLAN.md) | [Remaining release checks](docs/PHASE_3_COMPLETION_REPORT.md#remaining-release-work) |
| Change the application | [Architecture](docs/SYSTEM_ARCHITECTURE.md) | [API contracts](docs/API_CONTRACTS.md) and [database design](docs/DATABASE_DESIGN.md) |
| Verify a release | [Test plan](docs/TESTING_STRATEGY.md) | [Risk register](docs/RISK_REGISTER.md) |
| Revisit the separate battery project | [ML audit and setup](ml_project/docs/ML_AUDIT.md) | [Battery API example](ml_project/docs/API_CONTRACTS.md) |

## Project files

| Path | Responsibility |
| --- | --- |
| [web/](web/) | Browser interface, filters, listing forms and interactive Pune map |
| [backend/market.py](backend/market.py) and [backend/app/](backend/app/) | FastAPI routes, booking rules, SQLite and optional PostgreSQL repositories |
| [backend/market-requirements.txt](backend/market-requirements.txt) | Marketplace runtime dependencies without ML packages |
| [backend/dev-requirements.txt](backend/dev-requirements.txt) | Pinned Ruff and Playwright dependencies |
| [backend/postgres-requirements.txt](backend/postgres-requirements.txt) | Driver for the optional PostgreSQL trial |
| [tests/](tests/) | Unit, integration, browser, migration and concurrency checks |
| [docs/](docs/) | Delivery plan and technical references |
| [tools/build_pune.py](tools/build_pune.py) | Rebuild the bundled road and place index from an OpenStreetMap extract |

The [battery research project](ml_project/README.md) is paused. It runs separately from the marketplace and has no role in bookings or pricing.

## License

YAANIQ code is available under the [MIT license](LICENSE). The [bundled Pune dataset](web/data/README.md) is © OpenStreetMap contributors, licensed under ODbL 1.0. The bundled [MapLibre GL JS library](web/vendor/maplibre-gl/LICENSE.txt) carries its own license.
