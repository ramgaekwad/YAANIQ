# YAANIQ

**Find an EV charger in Pune, reserve a time and try the visit from both sides.**

[![Marketplace CI](https://github.com/ramgaekwad/YAANIQ/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/ramgaekwad/YAANIQ/actions/workflows/ci.yml)
[![License](https://img.shields.io/badge/license-MIT-007568)](LICENSE)

[Quick start](#run-the-marketplace-locally) · [Try a booking](#try-a-booking) · [Demo guide](docs/DEMO_GUIDE.md) · [Architecture](docs/SYSTEM_ARCHITECTURE.md) · [Tests](#verify-the-marketplace)

![YAANIQ welcome page with options to find a charger or host one](docs/screenshots/welcome.jpg)

YAANIQ is a browser-based EV charging marketplace prototype. A driver can compare connectors and prices, request a slot and check in with a host. The host controls availability, reviews requests and closes the visit. Both see the same reservation and final summary.

> **Local demo only.** The eight Pune listings are fictional. Visits are simulated. The app does not control charging equipment, measure energy or transfer money. Use fictional accounts and photos without personal details. Real-world deployment and participant invitations remain [deferred](docs/PILOT.md).

## Run the marketplace locally

Use Python 3.13 or 3.14. If you downloaded a ZIP, extract it, open a terminal in the folder containing `README.md` and skip the clone step. The demo uses SQLite and serves the frontend directly. No external database or API key is required.

```sh
git clone https://github.com/ramgaekwad/YAANIQ.git
cd YAANIQ
```

**Windows PowerShell**

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/market-requirements.txt
.\.venv\Scripts\python.exe -m backend
```

**macOS or Linux**

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r backend/market-requirements.txt
.venv/bin/python -m backend
```

Open [YAANIQ](http://127.0.0.1:8010/), [Explore](http://127.0.0.1:8010/#explore) or the [interactive API docs](http://127.0.0.1:8010/docs). If the port is busy, add `--port 8011` to the last command and use that port in your browser.

**The quick demo resets on exit.** Press Ctrl+C to stop it. The launcher generates a temporary arrival key and leaves any existing `market.sqlite3` untouched.

To keep listings between runs, activate the virtual environment and use `python -m uvicorn backend.market:app --host 127.0.0.1 --port 8010` instead. Configure a [stable visit key](docs/API_CONTRACTS.md#local-visit-setup) before starting that server if you need check-in. See [settings and upgrades](docs/DEMO_GUIDE.md#settings-and-upgrades) for existing installations.

## Try a booking

Use two browser profiles, such as a regular window and a private window. Both connect to the same running server.

| Step | What to try | Expected result |
| --- | --- | --- |
| 1 · Host | Create an account. In **Host space**, list a Type 2 charger called Demo Court, open 07:00–22:00 at ₹60/hour. | Your listing appears in Explore. |
| 2 · Driver | Register a different account. Find Demo Court and request tomorrow from 10:00 to 12:00 IST. | My bookings shows **Requested** with a ₹120 estimate. |
| 3 · Host | Accept the request in **Host space**. Refresh both windows. | Both participants see **Confirmed**. Overlapping requests are declined. |
| 4 · Driver | Cancel before the start time, or keep the booking to [try a simulated visit](docs/DEMO_GUIDE.md#try-a-simulated-visit). | Cancellation releases the slot. Check-in requires a host-created listing and the correct time window. |

**Want to see the whole lifecycle immediately?** Run `python -B -m backend.app.pilot` in the activated environment. It uses a separate temporary database and a controlled clock to exercise check-in, completion, a booking conflict, listing suspension and backup recovery. A successful rehearsal reports `"recovery": "passed"` and `"decision": "defer"`.

## What you can explore

| Driver | Host | Reviewer |
| --- | --- | --- |
| Search by area, plug, time or radius up to 50 km. Compare the list and map. | Add a photo, set weekly hours, block dates and choose a turnaround buffer. | Triage fictional reports, assign a reviewer and inspect decision history. |
| See estimates in INR, manage bookings and review simulated sessions. | Approve requests, verify single-use arrival codes and finish visits. | Suspend or restore listings and [review fictional evidence](docs/DEMO_GUIDE.md#try-a-fictional-listing-review). |

[Mobile welcome screen](docs/screenshots/welcome-mobile.jpg) · [Mobile charger search](docs/screenshots/explore-mobile.jpg) · [Staff walkthrough](docs/DEMO_GUIDE.md#try-the-phase-4-report-queue)

The five seeded homes confirm immediately and have no attending host. The three public stations are view-only. Street tiles come from OpenFreeMap. An illustration and the charger list remain available if tiles fail. Route previews use neighbourhood points and partial road data. See [map coverage and privacy](docs/DEMO_GUIDE.md#explore-pune-demo-chargers) before trying location search.

## Project structure

| Path | Contents |
| --- | --- |
| [web/](web/) | Responsive HTML, CSS and JavaScript, MapLibre map and local Pune search |
| [backend/app/](backend/app/) | FastAPI routes, scheduling and visit rules, permissions and database migrations |
| [tests/](tests/) | Unit and integration checks, Playwright journeys and a disposable PostgreSQL/PostGIS trial |
| [docs/](docs/) | [Requirements](docs/PRD.md), [API contracts](docs/API_CONTRACTS.md), [database design](docs/DATABASE_DESIGN.md) and [pilot readiness](docs/PILOT.md) |

## Verify the marketplace

Activate the environment with `.\.venv\Scripts\Activate.ps1` in PowerShell or `source .venv/bin/activate` in Bash. The full browser suite needs OpenSSL on PATH. CI uses Python 3.13 and Node.js 24.

```sh
python -m pip install -r backend/dev-requirements.txt
ruff check backend tests
ruff format --check backend tests
python -B -m pytest tests/unit tests/integration tests/test_market.py -q
python -m playwright install --only-shell chromium
python -B -m pytest tests/browser -q
```

On a fresh Linux runner, use `python -m playwright install --with-deps --only-shell chromium`. Browser tests start their own servers. The multi-unit editor test requires the [PostGIS trial](docs/TESTING_STRATEGY.md#phase-3-http-and-browser-regression). The [CI workflow](.github/workflows/ci.yml) also checks browser JavaScript syntax.

For changes, include a reproducible test or a short walkthrough. Keep databases, secrets, personal data and real charging locations out of contributions.

## License and credits

YAANIQ code is available under the [MIT license](LICENSE). The [bundled Pune dataset](web/data/README.md) is © OpenStreetMap contributors and licensed under ODbL 1.0. [MapLibre GL JS](web/vendor/maplibre-gl/LICENSE.txt) carries its own license. Demo photography includes AI-generated illustrations.
