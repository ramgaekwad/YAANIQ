# Testing strategy

[Requirements](SOFTWARE_REQUIREMENTS.md) · [Phase exits](DEVELOPMENT_ROADMAP.md) · [Marketplace tests](../tests/test_market.py)

## Run the existing checks

From the repository root after [setup](../README.md#run-phase-1-locally), run `.\.venv\Scripts\python.exe -m pytest tests/test_market.py -q`. The three current test functions use disposable SQLite databases. The battery and benchmark tests require separate dependencies and do not count toward marketplace coverage.

## Phase 1 — Baseline

| ID | Covers | Procedure and expected result | Evidence |
| --- | --- | --- | --- |
| T01 | R01 | Register, sign out, reject an old session, sign back in and see only participant bookings. | Automated account and host tests |
| T02 | R02 | Compare home, public, connector, search and empty results between pins and list. Reject public booking. | Public booking rejection automated. Full UI matrix pending. |
| T03 | R03, R04 | Publish, reject unauthorized changes, approve one of two requests, verify the other is declined, cancel and rebook. Pause and resume. | Automated except resume and full browser flow |
| T04 | R04 | Race two requests for a seeded home. Expect one 201 and one 409. Reject partial overlap, allow an adjacent slot. | Automated concurrent reservation test |

Repeat the [two-account walkthrough](../README.md#try-both-sides-of-a-booking) at 360 px and 1280 px. Use separate browser profiles and a third test account for the competing driver. Record actual outcomes. No real transfer is part of a test.

## Phase 2 — Planned visit tests

| ID | Covers | Expected result |
| --- | --- | --- |
| T05 | R05 | Two hours at ₹60/hour shows ₹120 estimated. Confirm, cancel and complete in separate scenarios without financial data, external calls or payment prompts. Check API bodies, logs and summaries. |
| T06 | R06 | With a controlled IST clock, expire a pending request at start and an unused confirmation at end. Reject late approval and check-in even before scheduled cleanup. |
| T07 | R07 | Reject another host, wrong code, expired code and replay. Two simultaneous starts produce one active visit. |
| T08 | R08 | Retry completion after a lost response. Both accounts see one summary with matching times, original estimate and unknown energy when unmeasured. No invoice or payment claim appears. |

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
