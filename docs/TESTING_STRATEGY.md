# Testing strategy

[Requirements](PRD.md#acceptance-criteria) · [Phase exits](PRD.md#7-roadmap-and-release-acceptance) · [Marketplace tests](../tests/test_market.py)

[PostGIS regression](#phase-3-http-and-browser-regression) · [Load test](#discovery-load-test) · [Moderation](#moderation-and-review-checks) · [Pilot checks](#t13-acceptance-checks) · [Results](#verification-history)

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

The browser fixture starts a real Uvicorn server on a temporary loopback port, with a separate SQLite database per test and a fixed Thursday in IST. Host and two drivers use independent contexts at each of 360, 390, 768, 1280 and 1440 px. At 360 and 1280 px forms and navigation use the keyboard. Dedicated tests simulate failed fetches, check form recovery, and verify that logout clears account data even when the next refresh fails.

## Phase 2 — Visit acceptance checks

[Lifecycle tests](../tests/integration/test_phase2_lifecycle.py) and [visit API tests](../tests/integration/test_visits.py) cover backend behavior. The [browser suite](../tests/browser/test_marketplace.py) verifies both expiry boundaries in separate host and driver profiles. The desktop visit test changes the listing price after approval, rejects an incorrect code, reloads both profiles during an active session, drops the first completion response after commit and compares both summaries.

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

The [PostGIS rehearsal](../tests/postgis/rehearse.py) is separate from normal pytest discovery. It checks rollback after an injected import failure, compares a populated v7 SQLite source and backup, and verifies the original quote, midnight boundary, visit history, active hold and queued alerts. A second case races connectors on shared and independent units. A third ensures old evidence cannot return through import. The HTTP suite below uses a loopback-only database port.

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

Run [SQLite API cases](../tests/integration/test_discovery_api.py) with the standard integration suite. Both browser configurations check a radius search, a failed request and recovery. The PostgreSQL command above also covers ownership, reservation conflicts, visibility boundaries, no-store headers and revocation. Add `-s` to see the spatial query plan type, timing and row count for the generated sample.

## Phase 4 report checks

Run the [contract](../tests/unit/test_phase4_contract.py), [API and database checks](../tests/integration/test_moderation.py), [visit reports](../tests/integration/test_visits.py) and [report and correction walkthroughs](../tests/browser/test_reports.py) with the standard test dependencies.

```sh
python3 -B -m pytest tests/unit/test_phase4_contract.py tests/integration/test_moderation.py tests/integration/test_visits.py tests/integration/test_reviews.py tests/browser/test_reports.py tests/browser/test_listing_review.py -q -p no:cacheprovider
```

Repeat these checks in the [PostGIS regression](#phase-3-http-and-browser-regression). Review the [staff permissions](API_CONTRACTS.md#people-and-permissions) and [hold rules](API_CONTRACTS.md#holds-and-corrections--yaaniq-405-and-yaaniq-406) before changing either workflow.

### Moderation and review checks

| T12 check | Local evidence |
| --- | --- |
| T12.1 Access | [Case permissions](../tests/integration/test_moderation.py) and [review permissions](../tests/integration/test_reviews.py) exercise unauthorized, revoked, unassigned and conflicted access. Support cannot read the selections. Revocation returns outstanding assignments to the queue. |
| T12.2 Report lifecycle | [Contract fixtures](../tests/unit/test_phase4_contract.py), [visit reports](../tests/integration/test_visits.py) and [browser journeys](../tests/browser/test_reports.py) cover receipts, retries, linked cases, participant alerts and resolution. |
| T12.3 Moderation | [Hold tests](../tests/integration/test_moderation.py) exercise simultaneous suspension, reservation and acceptance, stale revisions, multiple holds, archive and owner pause. Browser checks follow the listing through disappearance and restoration on cards and pins. |
| T12.4 Audit and delivery | [Failure injection](../tests/integration/test_moderation.py) checks protected history, transaction rollback and failure after inbox insertion before commit. Requeue and competing workers deliver one outcome. The test simulates a failure with an exception. |
| T12.5 Evidence | [Four-profile browser test](../tests/browser/test_listing_review.py) covers changes requested, resubmission, approval and withdrawal. [API tests](../tests/integration/test_reviews.py) cover concurrent decisions, connector changes, expiry, holds and recovery. |
| T12.6 Regression | Compare the [discovery timings](#discovery-measurements) and [regression results](#verification-history). Verify hosted CI for the candidate. |

## Phase 5 rehearsal

Run the [recovery and monitoring checks](../tests/integration/test_pilot.py) and [HTTPS walkthrough](../tests/browser/test_staging.py) using the [marketplace test dependencies](../README.md#verify-the-marketplace). The TLS fixture requires an OpenSSL executable supporting `req -addext`. It starts its own SQLite staging server even when the rest of the suite exercises PostGIS.

```sh
.venv/bin/python -B -m pytest tests/integration/test_pilot.py tests/browser/test_staging.py -q -p no:cacheprovider
.venv/bin/python -B -m backend.app.pilot
```

The normal workflow discovers these tests. Use the [pilot guide](PILOT.md) to interpret the results.

### T13 acceptance checks

- **Isolation** — Generate disposable data independently of the working demo. Exercise HTTPS, separate sessions, cross-origin denial, a failing readiness probe and aggregate errors. No deployment credentials belong in the repository.
- **Participant journey** — Use separate host, driver and staff sessions. Confirm the intended owner can respond to the report and that a hold blocks new bookings. Capture structured feedback during a walkthrough without personal details.
- **Recovery** — Quiesce writers, validate a backup, introduce a controlled divergence, restore to a new path and reopen with the marketplace. Compare booking snapshots, history, inbox, pending deliveries and holds. Require new sessions, grants and evidence after recovery. Keep the source intact. Stop if any unexpected difference remains.
- **Decision** — Compare the evidence with the [pilot checklist](PILOT.md#evidence-and-owners). Record baseline figures separately from pilot targets. Document missing evidence, named owners and review decisions. Confirm hosted CI for the candidate before any shared release.

## Phases 3–5 — Release checks

| ID | Phase | Covers | Expected result |
| --- | --- | --- | --- |
| T09 | 3 | R09 | Compare compatible map and list results. Simulate provider failure. Preserve the list and avoid invented distance or availability. |
| T10 | 3 | R09 | Inspect public results and logs for precise home locations. Unrelated users cannot retrieve private entrance details. Revoke access after cancellation. |
| T11 | 3 | R10 | Replay T04 on PostgreSQL using separate connections and connectors sharing a unit. Independent units can overlap. Check midnight conversion and quote preservation. |
| T12 | 4 | R11 | [Phase 4 acceptance checks](#moderation-and-review-checks) cover access, report resolution, suspension, audit history, alert retries and evidence deletion. |
| T13 | 5 | R12 | Restore a snapshot, compare records, exercise rollback and record the decision with both reviewers. |

## Release evidence

Record commit, environment, fixtures, steps, expected outcome, observed outcome and reviewer. Treat unauthorized disclosure, double confirmation, duplicate visits and misleading payment claims as release blockers. A passing API test cannot substitute for a browser walkthrough.

## Verification history

These are historical results for fictional data. Suites overlap and their scope changed between phases. Use the [current commands](#reproduce-the-checks) to verify a new revision. Earlier plans and full reports remain in Git history at `1c8041b`.

| Phase | Local result | What the checks established |
| --- | --- | --- |
| 1 · 17 Dec 2026 | 42 marketplace tests passed on a clean Windows setup. | Session expiry, simultaneous approvals, quote protection, logout after failed refresh and database preservation. |
| 2 · 23 Dec 2026 | 65 backend and 11 Chrome tests passed. | One concurrent start succeeded. After a lost completion response both participants saw the original ₹120 estimate despite a later price change. |
| 3 · 24 Dec 2026 | 119 SQLite and browser passes with one skip. The full PostGIS run passed 66 checks. A remaining journey passed three isolated reruns after a test fix. | Matching cards and pins, tile and extract outages, all 56 ordered demo area routes, entrance expiry and cross-tab revocation. Two attempts for one instant slot returned one 201 and one 409. |
| 4 · 25 Dec 2026 | 141 default passes with one PostgreSQL-only skip and 88 passes in the PostGIS run. | Report and evidence permissions, listing holds, alert retries and recovery. Host corrections attach to the hold. The proposed separate **Awaiting host** report state was never added. |

### Phase 5 results

25 December 2026 · Local working tree based on `3a9666f`. See the [fictional metrics](PILOT.md#fictional-baseline) for the outcome definitions.

The [drill](PILOT.md#run-the-recovery-drill) compared the original backup, rejected the candidate missing its hold, reopened a sanitized copy and delivered two pending alerts once. The staging command served a verified local HTTPS connection, omitted request paths and the test query from its captured output, and removed its temporary directory on normal shutdown.

Local verification used Python 3.14, Chrome, SQLite and the disposable PostGIS service. These runs overlap.

| Check | Observed result |
| --- | --- |
| Full default suite | 146 passed. The PostgreSQL-only unit editor was skipped. |
| Latest unit and integration rerun | 95 passed, including an additional [five-account staging exercise](../tests/integration/test_pilot.py) and a check for exhausted alert delivery. |
| PostGIS migration, API, moderation, review and browser run | 89 passed. The unit editor ran here. The dedicated HTTPS test uses its own disposable SQLite server in both browser configurations. |
| [HTTPS browser test](../tests/browser/test_staging.py) | Passed at 360 and 1280 pixels after adding explicit feedback labels. Checked keyboard use, focus return, registration, cookie attributes and local-only requests. |
| Static checks | Ruff lint and formatting, browser JavaScript syntax, documentation links and whitespace passed. |

The test client emitted a Starlette warning about its HTTPX dependency. The readiness failure and recovery checks use injected faults. No external alert provider, live traffic switch, remote backup or hosted deployment was exercised.

### Discovery measurements

The [load test](#discovery-load-test) ran against PostgreSQL 17 and PostGIS 3.5. These figures measure complete loopback responses. The earlier 66.8 ms measurement at 5,000 stations covered only the spatial candidate query.

| Added stations | Matches | Phase 3 median / p95 | Phase 4 median / p95 | Phase 4 max | Requests/s |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 5,000 | 564 | 303 / 335 ms | 232.6 / 249.4 ms | 262.2 ms | 16.68 |
| 10,000 | 1,126 | 382 / 459 ms | 276.9 / 301.5 ms | 301.7 ms | 14.11 |
| 50,000 | 5,626 | 925 / 1,110 ms | 540.6 / 731.5 ms | 759.1 ms | 6.47 |

The initial Phase 4 run at 50,000 stations measured 1,109 ms median and 1,259.1 ms p95. The repeat run above used FastAPI's typed response serialization and restricted PostgreSQL review lookups to candidate stations. Match counts stayed the same. The synthetic stations have no reviews. These small local samples cannot isolate the effect of each change or predict performance with a populated review queue.

### Hosted workflow

The Phase 3 record lists [Marketplace CI run 51510129140](https://github.com/ramgaekwad/YAANIQ/actions/runs/51510129140) as passing for `75d77c8` after the [entrance timer test](../tests/browser/test_location_privacy.py) was changed to use a controlled clock. The earlier [run 51507689271](https://github.com/ramgaekwad/YAANIQ/actions/runs/51507689271) timed out on that test. The Phase 4 recheck returned HTTP 404. Hosted verification for the Phase 5 candidate and both contributor reviews remain unconfirmed. See the [release checklist](PILOT.md#remaining-release-checks).
