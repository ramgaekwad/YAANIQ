# Phase 3 implementation plan — Real maps and charging units

**Local assessment · 24 December 2026**
[Requirements R09–R10](PRD.md#acceptance-criteria) · [Tests T09–T11](TESTING_STRATEGY.md#phases-35--planned-release-checks) · [Risks K06–K07](RISK_REGISTER.md) · [Team roles](TEAM_RESPONSIBILITIES.md)

## Database readiness and verification · 24 December 2026

YAANIQ-302, 303 and 305 now include the [PostgreSQL v4 integrity checks](DATABASE_DESIGN.md#trial-schema-v4--booking-and-history-integrity), runtime recovery rehearsal, simultaneous reservation tests and [HTTP load test](TESTING_STRATEGY.md#discovery-load-test). SQLite remains the default. See the [current verification report](PHASE_3_COMPLETION_REPORT.md) for the YAANIQ-309 decision, hosted workflow status and remaining reviews. The 23 December table below records the earlier assessment.

## Location and navigation follow-up · 24 December 2026

YAANIQ-304 through 306 now support local Pune place suggestions, neighbourhood selection by pin, nearby road and landmark lookup, and driving previews with distance and estimated arrival time. See [demo instructions](../README.md#explore-pune-demo-chargers) and [coverage limits](../web/data/README.md). These previews use fictional public destinations. External routing and disclosure of real home locations remain disabled pending review under YAANIQ-307.

## Location privacy follow-up · 24 December 2026

YAANIQ-307 now includes owner revocation, automatic removal on a move or archive, short server-limited views and cancellation of late responses. The [T10 checks](TESTING_STRATEGY.md#yaaniq-307--location-privacy) cover the fictional trial. [Listing name screening](../backend/app/services/location_privacy.py) reduces accidental disclosure. Joint policy review and any use of real addresses remain outstanding.

## Progress on 23 December 2026

| Step | Local evidence | Still open |
| --- | --- | --- |
| YAANIQ-301 | [Fixture](phase3_examples.json), [API proposal](API_CONTRACTS.md#phase-3-discovery-contract--yaaniq-301), [unit rules](../backend/app/services/units.py) and three contract tests. Baseline T01–T08 passed locally. | Joint contract review, integrated revision and hosted CI. SQLite retains station-only bookings. |
| YAANIQ-302 | [Assessment schema](../backend/app/repo/postgres/0001_units.sql) and [v4 importer](../backend/app/repo/postgres/import_v4.py) tested in isolated PostGIS. Fresh schema, populated import, forced rollback and import from SQLite backup passed. | Review before any switch. The assessment schema does not implement all SQLite lifecycle triggers or application writes. |
| YAANIQ-303 | [PostgreSQL repository](../backend/app/repo/postgres/runtime.py) integrated with FastAPI. [HTTP tests](../tests/postgis/http_lifecycle.py) cover unit selection, concurrent approvals and starts, late cancellation, midnight buffers, expiry after locking, code revocation and completion replay. | Keep SQLite as default pending review. See 306 and 308 for browser coverage. |
| YAANIQ-304 | [Explore](../web/discovery.js) uses a shared filtered collection for list cards and grouped pins. The [T09 tests](../tests/browser/test_discovery.py) use the two-unit fixture and a local map outage. | [MapLibre and OpenFreeMap](../web/map.js) are integrated for the demo. Retain the local illustration during outages. |
| YAANIQ-305 | [Discovery API](../backend/app/api/discovery.py) supports neighbourhoods, distance, connector and slot filters. | Measure full request latency under load. |
| YAANIQ-306 | [Host editor](../web/inventory.js) manages units and connectors in the PostgreSQL trial. The station area controls its public point. | SQLite retains one implicit unit. |
| YAANIQ-307 | The [fictional entrance trial](../backend/app/api/inventory.py) checks identity, server time and booking state. | Disclosure policy and T10 review pending. Disabled by default. |
| YAANIQ-308 | [Chrome journeys](../tests/browser/test_marketplace.py) exercise the host editor, driver selection and independent availability. | Repeat with approved geography and suppliers. |
| YAANIQ-309 | [Verification report](PHASE_3_COMPLETION_REPORT.md) records the local decision. | Hosted CI and both reviews pending. |

**YAANIQ-303 verification.** The backend suite passed 68 tests. Both SQLite and PostgreSQL passed the same 11 Chrome journeys. Two migration and database tests plus five PostgreSQL HTTP tests passed separately. The multi-unit cases use FastAPI requests. The 303 browser checks exercised the single-connector interface. Hosted CI remains unverified.

The [migration rehearsal](TESTING_STRATEGY.md#phase-3-local-assessment) and [HTTP and browser tests](TESTING_STRATEGY.md#phase-3-http-and-browser-regression) reproduce this milestone. The demo now loads free Positron tiles from OpenFreeMap. Precise-location disclosure remains disabled.

## What a driver and host should be able to do

A driver selects a Pune neighbourhood, connector and time window. The list and map show the same compatible charging units, the age of the availability check and an estimated price. A map outage leaves the list and booking flow usable. A host can publish two units at one site and identify which plugs share a unit. A reservation on one unit leaves the other available.

Use real base geography with clearly labelled fictional inventory. Keep the current desktop interface, FastAPI application, IST scheduling and simulated visit flow. Defer live inventory feeds, vehicle profiles, a framework rewrite, hardware, payment collection, moderation and pilot recruitment. No real household addresses are needed for development.

## Starting point and first pull request

The [Phase 2 report](PHASE_2_COMPLETION_REPORT.md) records 65 backend and 11 browser tests locally on `4e02ec4` plus working-tree changes. Record the integrated revision, rerun T01–T08 and attach hosted CI and review status. Keep the SQLite demo runnable throughout the assessment.

**YAANIQ-301 starts with one fixture and a contract review.** Create a fictional host site with unit A offering Type 2 and CCS2 on a shared calendar and unit B offering Type 2 independently. Book A from 10:00 to 12:00 IST at ₹60/hour. Searching for Type 2 at 11:00 should return only B as available. Searching for CCS2 at 11:00 should find no available unit. Both participants must retain the ₹120 estimate after a price edit. Repeat with the map unavailable.

Agree on these decisions before merging the affected work. The defaults below are proposals.

| Decision | Proposed starting point | Evidence and owner |
| --- | --- | --- |
| Database | Evaluate PostgreSQL with PostGIS against a disposable SQLite v4 copy | A demonstrates migration, rollback and independent connection tests before switching the default |
| Map and data suppliers | Use MapLibre GL JS with OpenFreeMap and the local neighbourhood index for the demo. | B compares Pune coverage, attribution, licensing, quotas, cost, outage behaviour and data sent to each supplier |
| Location disclosure | Keep precise access disabled until the team approves a visibility window. Test the proposed policy below with fictional locations. | Both review public and participant payloads, logs and revocation |
| Freshness | Mark an availability snapshot stale after 60 seconds or immediately after refresh failure | B tests the threshold with a controlled clock. A measures request volume and query time before tuning |

## Delivery sequence

A owns backend and data. B owns browser flows. Each reviews the other's work. Ticket numbers are proposed. Work can proceed in parallel where dependencies permit.

| Ticket | Owner | Depends on | Deliverable and completion check |
| --- | --- | --- | --- |
| YAANIQ-301 | Both | Phase 2 baseline | Record decisions, fixture IDs, sample payloads and expected T09–T11 results. Update [API contracts](API_CONTRACTS.md) and [database design](DATABASE_DESIGN.md) before implementation. |
| YAANIQ-302 | A | 301 | Add an isolated PostgreSQL/PostGIS test service, versioned schema and repeatable importer. Rehearse fresh install, populated import, failed import and restore. |
| YAANIQ-303 | A | 302 | Move reservation and visit conflicts to units. Pass T11 on independent database connections and rerun T04–T08. |
| YAANIQ-304 | B | 301 | Build Explore map and list against shared fixtures. Implement selection, keyboard access, stale and empty states, provider failure and retry. Demonstrate T09 without external network access. |
| YAANIQ-305 | A | 303 | Add connector, neighbourhood, radius and time-window search. Compare API results with the fixture and booking guards. Record query plans and timings on a larger synthetic dataset. |
| YAANIQ-306 | Both | 303, 304 | Extend Host space to edit units, plugs and approximate location. Validate ownership, coordinate bounds, schedule exceptions and conflicting edits. Preserve existing single-unit forms. |
| YAANIQ-307 | Both | 305, 306 | Implement restricted arrival details behind the approved policy. Test access from owner, driver, stranger and signed-out profiles. Pass T10 before enabling disclosure. |
| YAANIQ-308 | B | 304, 305, 306 | Connect discovery to live API results and carry the selected unit and connector through booking, check-in and history. Handle stale selections and conflicts without silently switching units. |
| YAANIQ-309 | Both | 307, 308 | Run the complete regression suite, migration rehearsal and outage walkthrough. Record revision, evidence, unresolved risks and the Phase 3 go or defer decision. |

## Data and booking design

- A **station** owns the host relationship, neighbourhood, shared opening schedule and listing status. A **unit** represents one independently reservable charger with its own occupancy and turnaround buffer. A **connector** identifies a plug type and rated power on one unit. Keep existing station pricing for this phase.
- Import each existing station as one unit with one connector. Preserve public station and booking IDs. Keep a deterministic mapping for new IDs. Preserve booking snapshots, users, schedules, blackouts, visits, events, notifications, code state and retry receipts. Avoid exposing secrets in migration reports.
- Convert IST slots to timezone-aware instants including end hour 24 on the following day. Use half-open intervals. Keep existing lifecycle and amount semantics, including cross-midnight buffers, overdue visits and actual release times.
- Audit the station-based [occupancy logic](../backend/app/repo/lifecycle.py), [SQLite indexes and triggers](../backend/app/repo/0002_visits.sql), [integrity checks](../backend/app/repo/0003_integrity.sql) and [visit guards](../backend/app/api/visits.py). Apply the proposed PostgreSQL exclusion constraint and one-open-session rule per unit. Retain service checks for buffers and overruns.
- Lock the selected unit before sampling server time and reconciling expiry. Recheck the connector, schedule and occupancy under that lock for creation, approval and start. Displace competing requests only on the same unit. Preserve atomic event, alert and receipt writes. Return HTTP 409 on conflicts. Lock multiple units in stable ID order for station-wide edits.

## Proposed API and browser behaviour

| Surface | Contract to agree in 301 |
| --- | --- |
| `GET /api/market` | Preserve account, alerts and private booking data. Include unit and connector IDs. Keep exact home locations out of this response for every role. |
| `GET /api/discovery` | Accept area or public map centre and bounded radius, connector, date, start, hours and existing price and power filters. Return one result per unit with compatible connectors, public point, location precision, estimated INR, availability, checked time and server time. |
| `POST /api/bookings` | Accept station, unit and connector IDs with the existing slot. Resolve legacy station-only requests only when unambiguous. Reject mismatched IDs. Recompute the quote and availability on the server. |
| Host station editor | Extend create and edit payloads with units and connectors. Restrict edits to the owner and prevent removal or reassignment that would invalidate pending or active bookings. |
| `GET /api/bookings/{id}/arrival-details` | Check authentication, participant identity, booking state and server time on every read. Return only approved fictional arrival details with caching disabled. |

Use one filtered result collection for pins and cards in [Explore](../web/market.js). Group coincident pins and let users choose a unit. Show approximate distance only when the public location supports it. Keep public examples view-only. An empty result, a failed search and unavailable tiles need distinct messages.

If tiles fail, retain filters, list selection and working reservation actions. If availability fails, mark previous results stale, offer retry and block booking until refreshed. Ignore out-of-order responses. On a booking conflict, retain the requested filters and ask the driver to select a new slot.

## Home location privacy

Use a public neighbourhood centre for home search, sorting, distances and pins. Keep exact coordinates in a separate restricted record. Never infer a precise location from the existing illustration. Review titles, alerts, logs, analytics, browser storage and third-party requests for accidental disclosure.

Proposed driver rule for testing only — permit the assigned driver during a Confirmed booking from 15 minutes before the scheduled start until its end, or during an Active visit. Deny all other drivers. The owner manages location through the private editor. Recheck access on refresh and clear displayed details on cancellation, expiry, completion, interruption, logout or loss of authorization. Keep external routing disabled pending supplier and privacy review.

## Release checks and rollback

| Check | Evidence required |
| --- | --- |
| T09 · Discovery | Compare unit IDs on map and list with mixed connectors, blackout dates, buffers, paused homes and occupied units. Simulate tile failure, stale availability, recovery and a late search response. Repeat keyboard and overflow checks at existing browser widths. |
| T10 · Privacy | Inspect public JSON, rendered content, logs and outbound requests. Test immediately before, at and after the visibility boundaries. Cancel while a second tab displays details and verify revocation on the next read. Check that unrelated accounts cannot retrieve them by ID. |
| T11 · Concurrency | Race two connectors on A using independent PostgreSQL connections. Require one overlapping confirmation and one active visit at most. Prove A and B can both run. Repeat adjacency, midnight, turnaround, overdue, expiry and retry tests. |
| Regression | Run T01–T08, Ruff, both JavaScript syntax checks and hosted browser CI. Compare counts, relationships, booking statuses, frozen estimates and visit history before and after import. |

**Cutover rehearsal.** Stop writers, take a verified SQLite backup, import into an empty target and compare the results. Rehearse failure halfway through import. Keep the source untouched and switch back to the verified source if checks fail before target writes begin. After target writes begin, freeze both stores and reconcile new records before any rollback. Do not overwrite either store.

**Exit decision.** Defer release for any location leak, double booking, lost history, incorrect estimate, failed restore or unusable list during a map outage. Record the chosen provider, migration decision, test output, limitations and both reviews in a Phase 3 completion report. Keep the local demo available if the migration assessment fails.
