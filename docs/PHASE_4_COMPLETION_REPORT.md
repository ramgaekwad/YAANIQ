# Phase 4 verification · 25 December 2026

**Local implementation complete. Hosted verification and both contributor reviews are pending.** This record covers the working tree based on `75d77c8` and [YAANIQ-401 through YAANIQ-408](PHASE_4_IMPLEMENTATION_PLAN.md#implementation-status). It demonstrates [R11](PRD.md#acceptance-criteria) with fictional accounts and listings. SQLite is still the default.

## What changed

- The [report queue](../README.md#try-the-phase-4-report-queue) links driver and visit reports to cases. Support assigns work. Reviewers can dismiss, suspend and restore. A hold removes the listing from discovery, blocks new bookings and declines pending requests. Existing confirmed and active visits continue under the demo policy. The host submits corrections against the hold. The proposed separate **Awaiting host** report state was not implemented.
- The [listing review](../README.md#try-a-fictional-listing-review) accepts only predefined fictional selections. Support assigns a separate evidence reviewer. An assigned reviewer inspects the selections and can request changes or approve a matching revision. The host gets the decision in Alerts.
- **Demo listing reviewed** applies to one revision. Withdrawal, a revision change, archive or expiry removes the label. Approval leaves moderation holds and owner pauses in place. The label makes no claim about identity, safety or availability.
- The demo defaults to a 24-hour lifetime from submission. Private views close after at most 30 seconds. The server checks access on each request and records inspections. Public responses expose only the review flag. No real uploads, paid services or external notifications were added.

## Acceptance evidence

| [T12 check](PHASE_4_IMPLEMENTATION_PLAN.md#t12-acceptance-and-release-checks) | Local evidence |
| --- | --- |
| T12.1 Access | [Case permissions](../tests/integration/test_moderation.py) and [review permissions](../tests/integration/test_reviews.py) exercise unauthorized, revoked, unassigned and conflicted access. Support cannot read the selections. Revocation returns outstanding assignments to the queue. |
| T12.2 Report lifecycle | [Contract fixtures](../tests/unit/test_phase4_contract.py), [visit reports](../tests/integration/test_visits.py) and [browser journeys](../tests/browser/test_reports.py) cover receipts, retries, linked cases, participant alerts and resolution. |
| T12.3 Moderation | [Hold tests](../tests/integration/test_moderation.py) exercise simultaneous suspension, reservation and acceptance, stale revisions, multiple holds, archive and owner pause. Browser checks follow the listing through disappearance and restoration on cards and pins. |
| T12.4 Audit and delivery | [Failure injection](../tests/integration/test_moderation.py) checks protected history, transaction rollback and failure after inbox insertion before commit. Requeue and competing workers deliver one outcome. The test simulates a failure with an exception. |
| T12.5 Evidence | [Four-profile browser test](../tests/browser/test_listing_review.py) covers changes requested, resubmission, approval and withdrawal. [API tests](../tests/integration/test_reviews.py) cover concurrent decisions, connector changes, expiry, holds and recovery. |
| T12.6 Regression | Local suites and timings below. The current working tree has no hosted result. |

## Local regression

The [test instructions](TESTING_STRATEGY.md) and [workflow](../.github/workflows/ci.yml) list the suites. Local runs used Python 3.14, Playwright with Chrome, disposable SQLite databases and a separate Docker PostGIS trial. The suites overlap. The demonstration database was left untouched.

| Check | Result |
| --- | --- |
| SQLite unit, integration and browser suite | 141 passed. The PostgreSQL-only unit editor was skipped. |
| SQLite booking journeys after the schedule test change | 5 passed, covering widths of 360, 390, 768, 1280 and 1440 pixels. |
| PostgreSQL/PostGIS migration, HTTP, moderation, review and browser suite | 88 passed in the final run, including the unit editor and all five booking widths. |
| Discovery benchmark | All 3 sizes passed. The results for every timed request matched the expected station IDs and start times. |
| CLI smoke test | Evidence reviewer grant and revocation, manual alert requeue and v7 restore to a new file passed. The restored copy passed SQLite integrity and foreign key checks. |
| Static checks | Ruff lint and format checks, JavaScript syntax, local documentation links and whitespace passed. |

Earlier PostGIS runs timed out during page navigation, arrival-code display and schedule saving. The browser tests now wait for the relevant API responses, bring the active participant's tab forward and allow extra time for navigation and the write followed by the marketplace refresh. The test client emitted a Starlette deprecation warning about its HTTPX dependency.

## Discovery measurements

The [benchmark](../tests/browser/benchmark_discovery.py) uses PostgreSQL 17 with PostGIS. Each run adds synthetic stations to eight seed listings. Four clients make 20 loopback HTTP requests after one warm-up. Each reads the entire discovery response for a 500 m Type 2 search from 10 to 11 am with one in ten matching synthetic stations occupied. Timings exclude browser rendering.

| Added stations | Matches | [Phase 3 median / p95](PHASE_3_COMPLETION_REPORT.md#full-discovery-request-timings) | Phase 4 median / p95 | Phase 4 max | Requests/s |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 5,000 | 564 | 303 / 335 ms | 232.6 / 249.4 ms | 262.2 ms | 16.68 |
| 10,000 | 1,126 | 382 / 459 ms | 276.9 / 301.5 ms | 301.7 ms | 14.11 |
| 50,000 | 5,626 | 925 / 1,110 ms | 540.6 / 731.5 ms | 759.1 ms | 6.47 |

The initial Phase 4 run at 50,000 stations measured 1,109 ms median and 1,259.1 ms p95. The repeat run above used FastAPI's typed response serialization and restricted PostgreSQL review lookups to candidate stations. Match counts stayed the same. The synthetic stations have no reviews. These small local samples cannot isolate the effect of each change or predict performance with a populated review queue.

## Recovery and rollback

The [SQLite recovery tool](DATABASE_DESIGN.md#recover-a-demo-snapshot) creates a new v7 copy. It discards temporary evidence, invalidates live reviews including approvals and records the cleanup. Hosts must resubmit. A raw snapshot can still contain withdrawn evidence. Keep it private and offline.

The [PostGIS rehearsal](../tests/postgis/rehearse.py) checks failed-import rollback, an active moderation hold and two queued deliveries. A separate import checks that prior evidence cannot return. The trial uses a disposable schema. No live migration took place.

Before rollback, stop writes and preserve the current database. Reconcile staff grants, sessions, holds, booking changes, decisions, withdrawals and undelivered alerts against the recovered copy. Keep held listings inaccessible until reconciliation is complete.

## Release decisions

| Decision | Status |
| --- | --- |
| Contributor A, backend and data | Pending review of permissions, concurrency, retention and recovery. |
| Contributor B, interface and browser | Pending review of role-specific screens, keyboard use, private views and outcome wording. |
| Hosted CI | The [Phase 3 record](PHASE_3_COMPLETION_REPORT.md#workflow-status) lists [run 51510129140](https://github.com/ramgaekwad/YAANIQ/actions/runs/51510129140) as passing for `75d77c8`. GitHub returned HTTP 404 when rechecked. The local Phase 4 changes have stayed unpublished. |
| Phase 5 pilot | Deferred. Resolve [K09](RISK_REGISTER.md), agree on escalation for urgent reports, evidence and backup retention, deployment and rollback responsibilities, and complete the [outstanding Phase 3 reviews](PHASE_3_COMPLETION_REPORT.md#remaining-release-work). |
