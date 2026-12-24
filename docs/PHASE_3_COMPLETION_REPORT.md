# Phase 3 local verification · 23 December 2026

**Continue local trials and defer release.** SQLite remains the default. The [optional PostgreSQL demo](../README.md#optional-phase-3-database-assessment) starts with generated listings and a new schema. Use fictional accounts and locations only.

## Scope and evidence

The assessment covers base revision `2d94d43` plus the local changes for YAANIQ-304 through 309. The environment used Python 3.14, Chrome through Playwright, PostgreSQL 17 and PostGIS 3.5 in a disposable Compose service. See [test commands](TESTING_STRATEGY.md#phase-3-http-and-browser-regression) and the [implementation plan](PHASE_3_IMPLEMENTATION_PLAN.md).

| Check | Observed behaviour |
| --- | --- |
| T09 · Discovery | Cards and pins used the same unit IDs across the fixture widths. Blocking the bundled map left list booking usable. A failed radius request showed stale availability and recovered on retry. |
| T10 · Fictional entrances | A disabled feature, unrelated driver, owner reading the driver route and signed-out request all denied access. The assigned driver saw the gate at 09:45 for a 10:00 booking. The server denied access at the scheduled end unless the visit was Active. Completion revoked access. A second tab cancelled and the first tab removed the gate after a denied read. |
| T11 · Unit calendars | After a 10:00–12:00 reservation, only B offered Type 2 at 11:00. Neither connector on A was available until noon. Concurrent attempts produced one confirmation on A, and B could run independently. The original ₹120 estimate survived a rate change. |
| Migration | The rehearsal exercised fresh and populated imports, an injected failure and import from backup. The runtime tests created fresh v3 schemas. No existing demo database was migrated. |

### Location privacy · 24 December 2026

The [fictional entrance trial](../README.md#location-privacy-in-the-trial) remains off by default. Owner revocation, changing the listing neighbourhood and archiving the listing remove the saved gate. Driver views use the server's remaining display time. A confirmed reservation with 500 ms remaining returned a 500 ms limit. A late response after dismissal did not reopen the dialog. The browser checks also covered going offline, leaving the page, local storage, session storage, history state and outgoing requests.

The [title checks](../backend/app/services/location_privacy.py) screen common address and contact patterns and mask detected names in existing listings, booking views and linked alerts. Screening is incomplete by design. It does not erase historical database values or review backups. Test traffic uses fictional labels. Real address disclosure still requires review of the policy, deployment logs, storage and provider traffic.

The SQLite and Chrome run passed 119 checks with one PostgreSQL-only skip. The combined PostgreSQL run passed 62 checks, including both migration checks and all browser journeys. One HTTP log assertion targeted the wrong test-client logger. After correcting capture, all 12 HTTP checks passed on rerun, including verification that the request path appeared without the gate value or submitted coordinate. That covers all 63 PostgreSQL checks across runs. The existing Starlette deprecation warning remains. Hosted CI and independent review remain open.

### Location and navigation · 24 December 2026

[Explore and the host editor](../README.md#explore-pune-demo-chargers) share a [local street and place index](../web/data/README.md). The host editor sends only the neighbourhood index for location. Driving previews use synthetic public destinations and static speed estimates. Coverage is limited to part of Pune. Real entrances, traffic and live navigation remain outside this demo.

The [browser checks](TESTING_STRATEGY.md#pune-place-lookup-and-route-previews) found routes for all 56 ordered pairs of distinct demo areas. They also exercised a prohibited turn, one-way travel, keyboard search, reverse lookup, a missing extract, a street map outage and host edits. Live Chrome displayed a route from Pune Junction to the Boat Club Road demo point. The only external host observed was `tiles.openfreemap.org`. The map style still logged numeric-value warnings.

The SQLite and Chrome suite passed 115 tests with one PostgreSQL-only skip. All 46 focused PostGIS checks passed across discovery, host unit editing and HTTP behaviour. Both runs reported the existing Starlette TestClient deprecation warning. The temporary PostGIS service was removed. Hosted CI remains unverified.

### Nearby search follow-up

[Nearby search](../web/nearby.js) uses a one-time browser reading after permission. It ranks fictional neighbourhoods by approximate straight-line distance. Chrome checks used simulated positions at 390 and 1440 px. The only external host observed on the live map was `tiles.openfreemap.org`. Tests checked for coordinate leakage in requests and storage, location errors, cancellation, manual search and combined filters.

The full SQLite and Chrome run passed 108 tests with one PostgreSQL-only skip. The focused PostGIS run passed 40 tests across discovery, host unit editing and the HTTP suite. Both runs emitted the existing Starlette TestClient deprecation warning. The live map still emitted numeric-value warnings. No physical device GPS or driving routes were tested.

### Street map follow-up

The local demo now uses [MapLibre GL JS](../web/map.js) with the free [OpenFreeMap](https://openfreemap.org/) Positron style, visible attribution and no API key. Live Chrome checks at 1440 and 390 px showed real Pune streets, clustered price markers and fictional charging locations. The only external host observed was `tiles.openfreemap.org`. Blocking the provider triggered the local illustration. After restoring access, retry preserved the Riverside search and the marker opened the correct details. The live style emitted numeric-value warnings in Chrome during rendering.

- The full SQLite and Chrome suite passed 99 tests with one PostgreSQL-only skip.
- A focused PostGIS run passed 31 tests covering discovery, the host unit journey and the HTTP suite. The temporary database was removed.
- Both runs reported the Starlette TestClient deprecation warning. Ruff, JavaScript syntax checks for all five application scripts and the Git whitespace check passed.

### Earlier regression results before the street map

- SQLite and Chrome passed 94 tests in 57.52 seconds. The PostgreSQL-only browser journey was skipped.
- PostgreSQL and Chrome passed all 39 tests in 157.75 seconds, including 26 browser journeys, two migration and calendar checks, and 11 HTTP and database cases.
- Both runs emitted one Starlette TestClient dependency deprecation warning. Ruff lint and formatting, syntax checks for all four browser scripts and the Git whitespace check passed. The CI workflow now includes the disposable PostGIS service.

### Spatial query sample

The [benchmark](../tests/postgis/http_lifecycle.py) added 5,000 synthetic stations to eight seed listings. A 500 m query at a fictional centre with an hourly price ceiling of ₹100 returned 626 candidates via a bitmap heap scan. The final run took 66.797 ms. This measures the candidate query alone. It excludes availability reconciliation, schedule and connector reads, HTTP and rendering. Discovery still locks all trial units during reconciliation. Measure full latency and lock contention with concurrent traffic before scaling.

## Remaining release work

- Review the selected free service for pilot traffic, licensing and privacy. OpenFreeMap has no uptime guarantee. Continue using synthetic neighbourhood points. Keep directions to real addresses disabled until review.
- Complete the location policy review and inspect logs, caches and outbound traffic before any precise-location work. The gate trial is off by default, accepts only three labels and rechecks access every two seconds while open. The display clears after ten seconds at most under normal foreground operation.
- Review database integrity coverage and rehearse the final cutover with the agreed rollback procedure. The trial lacks some SQLite audit and immutability triggers.
- Record the integrated revision, hosted CI and both reviewers' decisions. None is confirmed by this local run.
