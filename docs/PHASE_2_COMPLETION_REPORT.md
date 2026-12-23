# Phase 2 completion report — Simulated charging visits

23 December 2026 · Local Pune demo · Base revision `4e02ec4` plus the working-tree changes accompanying this report

## Decision

The local marketplace meets the [Phase 2 exit criteria](PRD.md#6-phase-2-visit-implementation). Proceed to Phase 3 planning. This decision covers fictional listings and simulated visits only. Hosted CI and contributor review remain unverified.

## Acceptance evidence

| Check | Observed result |
| --- | --- |
| T05 · Original estimate | The driver booked two hours at ₹60 per hour. The host changed the rate to ₹85 after approval. Both summaries retained ₹120 and showed “Energy not measured”. |
| T06 · Expiry | With a controlled IST clock, both profiles showed Expired at 10:00 for a pending request and 12:00 for an unused confirmation. Only history remained available. |
| T07 · Arrival | Chrome rejected an incorrect code, accepted the correct one and restored Active after both profiles reloaded. API tests rejected other accounts, expired codes and a fresh attempt using consumed digits. Concurrent starts yielded one success and one conflict. |
| T08 · Completion | The browser test dropped the response after the server committed completion. The retry recovered matching host and driver summaries ending at 11:00 IST. API tests denied an unrelated account access to the summary and history. |

The [browser journeys](../tests/browser/test_marketplace.py) also check alert navigation and offline recovery. The [visit API tests](../tests/integration/test_visits.py) cover reports, replacement, limits and restart. The [lifecycle tests](../tests/integration/test_phase2_lifecycle.py) cover migrations, contention and rollback.

## Local verification

**76 tests passed.** The backend suite passed 65 tests and Chrome passed 11 browser cases with no skips. Ruff lint and formatting passed for 25 files. Node syntax checks passed for both browser scripts. The backend run emitted one Starlette compatibility warning about a deprecated AnyIO alias.

The run used macOS, Python 3.14.7, Node 26.8.1, Ruff 0.11.10 and Playwright 1.66.1 with installed Chrome. Tests used temporary SQLite databases and independent browser contexts. The visit walkthrough used 1440 px for the host and 1280 px for the driver. The existing reservation journey also ran at 360, 390 and 768 px.

Follow the [marketplace verification commands](../README.md#verify-the-marketplace) and [visit setup](API_CONTRACTS.md#local-visit-setup). No real accounts, hardware or payments are needed.

## Release limits

The GitHub Actions lookup for the base revision returned HTTP 404. The local run used different Python, Node and Playwright versions from [CI](../.github/workflows/ci.yml). Verify the final revision in hosted CI and record both contributors’ review before a shared release. No deployment or pilot approval is implied.
