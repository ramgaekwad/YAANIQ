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

The explicit rehearsal command is separate from standard pytest discovery. It generates a v4 SQLite database and backup under pytest's temporary directory. It imports each into an independent schema after checking that a failed transaction leaves no partial schema. It checks table counts, the completed visit, the original quote, next-day midnight and missing public coordinates. A second test races two connectors on A and an independent unit B. The database checks only cover the assessment schema. The separate HTTP suite uses the application repository and a loopback-only database port.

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
  python3 -B -m pytest tests/postgis/http_lifecycle.py tests/browser -q -p no:cacheprovider
)
```

The [HTTP suite](../tests/postgis/http_lifecycle.py) seeds the second unit directly, then uses the application routes for requests, competing approvals, visit starts, retries, blocked cancellation and expiry. The browser suite exercises the single-connector interface against PostgreSQL. The default run without `YAANIQ_TEST_PORT` still uses SQLite.

## Phases 3–5 — Planned release checks

| ID | Phase | Covers | Expected result |
| --- | --- | --- | --- |
| T09 | 3 | R09 | Compare compatible map and list results. Simulate provider failure. Preserve the list and avoid invented distance or availability. |
| T10 | 3 | R09 | Inspect public results and logs for precise home locations. Unrelated users cannot retrieve directions. Revoke access after cancellation. |
| T11 | 3 | R10 | Replay T04 on PostgreSQL using separate connections and connectors sharing a unit. Independent units can overlap. Check midnight conversion and quote preservation. |
| T12 | 4 | R11 | Verify role restrictions and audit history. Suspend a reported listing and deduplicate notification retries. |
| T13 | 5 | R12 | Restore a snapshot, compare records, exercise rollback and record the decision with both reviewers. |

## Release evidence

Record commit, environment, fixtures, steps, expected outcome, observed outcome and reviewer. Treat unauthorized disclosure, double confirmation, duplicate visits and misleading payment claims as release blockers. A passing API test cannot substitute for a browser walkthrough.
