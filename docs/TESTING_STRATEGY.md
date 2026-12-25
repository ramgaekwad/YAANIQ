# Testing strategy

[Requirements](PRD.md#acceptance-criteria) · [Phase exits](PRD.md#7-roadmap-and-release-acceptance) · [Marketplace tests](../tests/test_market.py)

## Reproduce the checks

Follow [Verify the marketplace](../README.md#verify-the-marketplace) for dependency installation, browser setup and commands. The [CI workflow](../.github/workflows/ci.yml) runs scoped Ruff lint and formatting, Node syntax, Python tests and real Playwright journeys. Battery and benchmark tests require separate dependencies and count only toward the full repository total.

## Phase 1 — Automated coverage

| ID | Requirement | Evidence |
| --- | --- | --- |
| T01 | R01 | Registration, login, account isolation, just before and exactly at 24 hours, replay, logout and unauthorized actions in [integration tests](../tests/integration/test_phase1_marketplace.py). |
| T02 | R02 | Search, source and connector filters, matching list and pin IDs, empty results, public view-only dialogs and Escape focus return in [browser tests](../tests/browser/test_marketplace.py). |
| T03 | R03, R04 | Host controls, conflicting drivers, alerts, cancellation, pause/resume, weekly hours, archive and listing regressions R2/R3 across API and browser tests. |
| T04 | R04 | [Concurrent reservations and approvals](../tests/test_market.py), partial overlap, exact adjacency, midnight buffers R1 and [time boundaries](../tests/unit/test_booking_rules.py). |
| T05 | R05 | Both drivers retain ₹120 for two hours after a change from ₹60 to ₹85 per hour and reload. Booking dialog explains direct payment outside YAANIQ. |

The browser fixture starts a real Uvicorn server on a temporary loopback port, with a separate SQLite database per test and a fixed Thursday in IST. Host and two drivers use independent contexts at each of 360, 390, 768, 1280 and 1440 px. At 360 and 1280 px forms and navigation use the keyboard. Dedicated tests simulate failed fetches, check form recovery, and verify that logout clears account data even when the next refresh fails. See the [historical Phase 1 report](PHASE_1_COMPLETION_REPORT.md) for the original results and limits.

## Phase 2 — Visit acceptance checks

[Lifecycle tests](../tests/integration/test_phase2_lifecycle.py) and [visit API tests](../tests/integration/test_visits.py) cover backend behavior. The [browser suite](../tests/browser/test_marketplace.py) verifies both expiry boundaries in separate host and driver profiles. The desktop visit test changes the listing price after approval, rejects an incorrect code, reloads both profiles during an active session, drops the first completion response after commit and compares both summaries. The [Phase 2 report](PHASE_2_COMPLETION_REPORT.md) separates browser observations from API checks.

| ID | Covers | Expected result |
| --- | --- | --- |
| T05 | R05 | Two hours at ₹60/hour shows ₹120 estimated. Confirm, cancel and complete in separate scenarios without financial data, external calls or payment prompts. Check API bodies, logs and summaries. |
| T06 | R06 | With a controlled IST clock, expire a pending request at start and an unused confirmation at end. Reject late approval and check-in even before scheduled cleanup. |
| T07 | R07 | Reject another host, wrong code, expired code and replay. Two simultaneous starts produce one active visit. |
| T08 | R08 | Retry completion after a lost response. Both accounts see one summary with matching times, original estimate and unknown energy when unmeasured. No invoice or payment claim appears. |

## Phase 3 local assessment

From the repository root, run the contract tests with the existing backend dependencies. The database rehearsal additionally requires Docker Compose and the ability to run the pinned architecture in [compose.yaml](../tests/postgis/compose.yaml). The test database uses temporary storage, has no published ports and contains only generated records. Stopping it discards those records.

```sh
python3 -B -m pytest -q tests/unit/test_phase3_units.py
docker compose -f tests/postgis/compose.yaml up -d --wait
python3 -B -m pytest -q tests/postgis/rehearse.py
docker compose -f tests/postgis/compose.yaml down
```

The explicit rehearsal command is separate from standard pytest discovery. It generates a v4 SQLite database and backup under pytest's temporary directory. It imports each into an independent schema after checking that a failed transaction leaves no partial schema. It compares each imported source field, checks the completed visit, original quote and next-day midnight, and verifies that the v4 runtime populated the public points. A second test races two connectors on A and an independent unit B. Both tests install the runtime migrations. The separate HTTP suite uses the application repository and a loopback-only database port.

### Phase 3 HTTP and browser regression

Use a fresh test service and the existing browser dependencies. The override exposes a randomly assigned port on 127.0.0.1. Run these commands in a subshell so the test port does not change later SQLite runs.

```sh
python3 -m pip install -r backend/postgres-requirements.txt
(
  set -e
  compose_trial() { docker compose -f tests/postgis/compose.yaml -f tests/postgis/http.yaml "$@"; }
  compose_trial up -d --wait
  trap 'compose_trial down' EXIT
  endpoint=$(compose_trial port db 5432)
  export YAANIQ_TEST_PORT="${endpoint##*:}"
  python3 -B -m pytest tests/postgis/rehearse.py tests/postgis/http_lifecycle.py tests/integration/test_moderation.py tests/integration/test_reviews.py tests/browser -q -p no:cacheprovider
)
```

The [HTTP suite](../tests/postgis/http_lifecycle.py) seeds the second unit directly, then uses the application routes for requests, competing approvals, visit starts, retries, blocked cancellation and expiry. The browser suite also publishes a second unit through Host space, books CCS2, verifies independent Type 2 availability and cancels from a second tab while a fictional entrance is visible. The default run without `YAANIQ_TEST_PORT` still uses SQLite.

### Discovery load test

The [opt-in benchmark](../tests/browser/benchmark_discovery.py) uses the same temporary server as the browser journeys. Run this command inside the PostgreSQL subshell above, after exporting `YAANIQ_TEST_PORT` and before leaving the subshell.

```sh
python3 -B -m pytest tests/browser/benchmark_discovery.py -q -s -p no:cacheprovider
```

Each case starts with the eight demo listings and adds 5,000, 10,000 or 50,000 generated stations. A 500 m query selects one of eight neighbourhoods, Type 2 and one hour starting at 10:00 IST the next day. Approximately one in ten matching generated stations has a conflict. After one warm-up request, four clients make 20 requests in total. Each must return HTTP 200, exactly the available station IDs and only the requested start. Timing includes a new loopback connection, application and database work, serialization and reading the final byte. It excludes client-side JSON validation and map rendering. Report the median, nearest-rank p95 and throughput. The benchmark is excluded from normal pytest discovery to keep CI independent of machine speed.

### YAANIQ-304 · Offline discovery checks

Run `python3 -B -m pytest tests/browser/test_discovery.py -q` with the same browser setup as the marketplace suite. The [discovery tests](../tests/browser/test_discovery.py) load the [two-unit fixture](phase3_examples.json) in the market response format. At 11:00 IST only unit B should match Type 2. CCS2 should return an empty list and no pins. The test checks identical IDs, focus recovery, keyboard zoom and pan controls, and layout widths from 360 to 1440 px.

Additional cases cover blackout dates, paused inventory, buffers, overdue occupancy, a late response and a stale booking dialog. A blocked request for the bundled illustration exercises independent map recovery. One journey uses the real local booking API while the map is blocked. Street map tests use the vendored MapLibre renderer and intercept OpenFreeMap requests in Chrome. A small offline style exercises projection, clustering, selection and zoom. Separate checks fail the style and raster tiles, then verify the illustration fallback, retry or directory access.

For a live smoke test, open Explore on a WebGL browser and inspect Network. Verify that map resources outside the app use only `tiles.openfreemap.org`, credits are visible, and prices remain selectable. Block that domain and reload, then unblock it and choose **Retry street map**. The account and booking endpoints must stay on the app origin.

### Nearby search

Run `python3 -B -m pytest tests/browser/test_discovery.py -k nearby -q` with the browser dependencies installed. Tests use simulated coordinates or error callbacks, with external map traffic blocked. They cover radius changes, nearest-first ordering, combined plug and time filters, map and list agreement, an out-of-area reading, manual fallback, reset and late permission responses. They check that the simulated coordinates stay out of request URLs, bodies and browser storage.

### Pune place lookup and route previews

Run `python3 -B -m pytest tests/browser/test_discovery.py -k 'pune or host_pin' -q`. The tests exercise keyboard suggestions, starting point changes, street and fallback rendering, a missing data file, and host publishing and editing. A small road network checks one-way travel, a banned turn, estimated time and reverse lookup. The bundled network must connect each demo neighbourhood to every other neighbourhood in both directions.

For a live check, select **Pune Junction** in Explore and open **Directions to demo area** on the first listing. Verify both route markers and the distance and ETA. Step through the preview and return to the full route. In the host editor, move a pin and confirm that the station request includes only the area index for location.

### YAANIQ-307 · Location privacy

Run `python3 -B -m pytest tests/browser/test_location_privacy.py tests/integration/test_phase1_marketplace.py -q` for time limits, discarded late responses, offline and page navigation behaviour, title validation and legacy names. Run the PostgreSQL suite above for authorization, expiry, host removal, cross-tab cancellation and cleanup on relocation or archival. If using a custom Compose project, export the same `COMPOSE_PROJECT_NAME` for both Docker Compose and pytest so the migration subprocess uses the intended database.

Check the test client's HTTP logs, browser storage and request URLs for a fictional label. Inspect public market, discovery and notification JSON. Ordinary OpenFreeMap tile requests may reveal the region in view. Review deployment access logs and proxy settings separately before using any private addresses.

### YAANIQ-305–309 · Live checks

Run [SQLite API cases](../tests/integration/test_discovery_api.py) with the standard integration suite. Both browser configurations check a radius search, a failed request and recovery. The PostgreSQL command above also covers ownership, reservation conflicts, visibility boundaries, no-store headers and revocation. Add `-s` to see the spatial query plan type, timing and row count for the generated sample. See the [Phase 3 evidence and limits](PHASE_3_COMPLETION_REPORT.md).

## Phase 4 report checks

Run the [contract](../tests/unit/test_phase4_contract.py), [API and database checks](../tests/integration/test_moderation.py), [visit reports](../tests/integration/test_visits.py) and [report and correction walkthroughs](../tests/browser/test_reports.py) with the standard test dependencies.

```sh
python3 -B -m pytest tests/unit/test_phase4_contract.py tests/integration/test_moderation.py tests/integration/test_visits.py tests/integration/test_reviews.py tests/browser/test_reports.py tests/browser/test_listing_review.py -q -p no:cacheprovider
```

Use the [PostGIS instructions](#phase-3-http-and-browser-regression) to repeat report handling in the trial. The Phase 4 suite covers dismissal, suspension, correction, restoration, revocation and delivery retries. The recovery rehearsal suspends a listing during an active visit, completes the visit and verifies the hold and pending deliveries after import. The browser walkthrough checks cards, pins, host corrections and inbox polling. The [review API tests](../tests/integration/test_reviews.py) cover conflicts, concurrent decisions, expiry, withdrawal and restoration. The [browser test](../tests/browser/test_listing_review.py) uses separate host, support, reviewer and public profiles. See the [Phase 4 verification record](PHASE_4_COMPLETION_REPORT.md).

## Phase 5 rehearsal

Run the [recovery and monitoring checks](../tests/integration/test_pilot.py) and [HTTPS walkthrough](../tests/browser/test_staging.py) using the [marketplace test dependencies](../README.md#verify-the-marketplace). The TLS fixture requires an OpenSSL executable supporting `req -addext`. It starts its own SQLite staging server even when the rest of the suite exercises PostGIS.

```sh
.venv/bin/python -B -m pytest tests/integration/test_pilot.py tests/browser/test_staging.py -q -p no:cacheprovider
.venv/bin/python -B -m backend.app.pilot
```

The normal workflow discovers these tests. Check the [T13 scope](PHASE_5_IMPLEMENTATION_PLAN.md#t13-acceptance-checks) and [decision](PHASE_5_DECISION.md) before a release.

## Phases 3–5 — Planned release checks

| ID | Phase | Covers | Expected result |
| --- | --- | --- | --- |
| T09 | 3 | R09 | Compare compatible map and list results. Simulate provider failure. Preserve the list and avoid invented distance or availability. |
| T10 | 3 | R09 | Inspect public results and logs for precise home locations. Unrelated users cannot retrieve private entrance details. Revoke access after cancellation. |
| T11 | 3 | R10 | Replay T04 on PostgreSQL using separate connections and connectors sharing a unit. Independent units can overlap. Check midnight conversion and quote preservation. |
| T12 | 4 | R11 | [Phase 4 acceptance checks](PHASE_4_IMPLEMENTATION_PLAN.md#t12-acceptance-and-release-checks) cover access, report resolution, suspension, audit history, alert retries and evidence deletion. |
| T13 | 5 | R12 | Restore a snapshot, compare records, exercise rollback and record the decision with both reviewers. |

## Release evidence

Record commit, environment, fixtures, steps, expected outcome, observed outcome and reviewer. Treat unauthorized disclosure, double confirmation, duplicate visits and misleading payment claims as release blockers. A passing API test cannot substitute for a browser walkthrough.
