# Testing strategy

Checks for the [requirements](SOFTWARE_REQUIREMENTS.md). [Battery tests](../tests/test_battery.py) cover T01 with the rebuilt model, T02 and the API portion of T03. Saved-artifact parity, browser behavior and T04–T15 remain pending.

## Repeatable fixtures

Use a controlled clock, two drivers and a separate host. Seed one public station, a private unit with two connectors sharing one calendar, a stale listing and an incompatible station. Create an unsupported vehicle and the complete [BYD profile](API_CONTRACTS.md). Reset the isolated test database before each run.

| Test | Covers | Procedure and expected result |
| --- | --- | --- |
| T01 | R02 | Compare a trusted direct pipeline prediction with the API before display rounding. Proposed tolerance is 0.0001 percentage points in a pinned environment. |
| T02 | R02 | Omit resistance, then submit an unknown model. Expect distinct unavailable reasons and no fabricated estimates. |
| T03 | R02 | Submit ratio 35, target column or negative cycles. Expect 422. Disable inference and expect 503 while the profile remains usable. |
| T04 | R01, R03 | Swap user IDs across vehicle and station updates. Verify no private data returned and no changes committed. |
| T05 | R03, R04 | Pause a listing and advance time beyond another listing's expiry. Both disappear from new searches. Existing bookings remain visible to participants. |
| T06 | R04, R05 | Repeat search with shuffled candidate order. Map and list agree. Confirm incompatible stations are absent, ties stable and private coordinates absent from payloads. |
| T07 | R06 | Race two overlapping accepts through different connectors of one unit. Expect one confirmation and one 409. An adjacent slot succeeds. |
| T08 | R06, R09 | Cancel a confirmation, accept its replacement and reject a late start for the cancelled booking. Test a changed price before acceptance. |
| T09 | R07 | Try expired, incorrect and replayed codes. Only the first valid redemption starts a session. Verify attempt limiting and active-session overrun protection. |
| T10 | R07, R08 | Retry completion after a simulated lost response. Verify one receipt, one event, null unmeasured kWh and unchanged cycle count. |
| T11 | R02, R05 | Disable inference and complete the booking walkthrough. Remove all compatible options and verify an honest empty state. |
| T12 | R04, R07 | Walk through at 360 px and 1280 px, keyboard only. Verify focus, labels, local time and no location leaks in logs. |
| T13 | R04, R06 | Measure search latency with 1,000 listings and 10 clients for 60 seconds after warm-up. Record p50, p95, errors and database configuration. |
| T14 | Extension | Replay sandbox provider events out of order. One settlement, no duplicate balance changes, mismatched amounts flagged. |
| T15 | Extension | Submit identical scenario inputs. Expect zero difference, unchanged saved profile and no promised lifespan gain. |

## Execution and release

Use pytest for domain checks, a real disposable PostGIS instance for spatial and transaction tests, and Playwright for browser flows. For T07 use separate database connections synchronized before attempting acceptance. Verify final rows after both transactions finish.

Run unit and contract tests on each change. Run database and browser suites before merging affected features. Attach commit, environment, fixture version, expected result, actual result and evidence. Block a demo release on privacy leaks, duplicate reservations, inconsistent receipts or invented health values.
