# YAANIQ Phase 0 and Phase 1 completion report

17 December 2026 · Local verification on Windows · Working tree based on `7195dc0`

## Decision

**Local stabilization passed. Hold Phase 2 until the hosted marketplace workflow passes on the proposed revision and both contributors review Gate 1.** No hosted run or joint sign-off is claimed. The changes remain uncommitted. This report covers the fictional Pune demo only.

## Issues discovered and resolved

| Finding | Change | Verification |
| --- | --- | --- |
| Session creation used the injected clock while validation used wall time. | Pass the server time into the session lookup. Require `expires > now` and reuse the transaction timestamp where available. | Registration and login tested one microsecond before, exactly at and one second after 24 hours. Expired tokens remain invalid after renewed login. |
| The archive test kept using sessions issued 26 hours earlier. | Sign both participants back in before checking overdue reservations. | A remaining request blocks archive, then expiry releases the listing. |
| Session invalidation and concurrent decisions lacked sufficient regression coverage. | Exercise revoked, missing and invalid cookies, independent sessions, username collisions, password length, salts, owner checks, quote tampering and simultaneous approvals. | Unauthorized requests return 401. A competing approval yields one 200 and one 409, with separate participant notifications. |
| The smoke check only fetched files and JSON. CI omitted the formatter and browser execution. | Added [Playwright fixtures](../tests/browser/conftest.py), [journeys](../tests/browser/test_marketplace.py), pinned-browser setup and both Ruff checks in [CI](../.github/workflows/ci.yml). Added optional local static hooks. | The clean run used a fresh virtual environment with only marketplace and development requirements. YAML parsed locally and static commands matched the hook configuration. |
| Explore skipped refreshes and selecting a station detached the focus target. | Poll visible pages every 20 seconds, skip open dialogs and work in progress, preserve focus and avoid replacing unchanged results. Keep the selected station button mounted. | Failed polling retained search text and focus. Polling paused during a dialog and resumed afterward. Escape returned focus to both list and pin triggers. |
| Initial failure left little recovery guidance. A failed refresh following logout could leave private content visible. | Added loading feedback, retry, stale-data feedback and immediate clearing after logout. Named dialogs, labelled weekday checkboxes and adjusted narrow layouts. | Forced initial failure, invalid listing hours and a failed refresh after logout. Retry recovered, form input survived rejection and private articles disappeared. |

## Executed checks

Python 3.13.15, Node 20.20.2, Ruff 0.11.10, Playwright 1.52.0, Chromium headless shell 136.0.7103.25 and installed Chrome 159.0.8154.107. See [reproduction instructions](../README.md#verify-the-marketplace).

| Check | Observed result |
| --- | --- |
| Clean source copy with newly installed dependencies and pinned Chromium | **42 passed** in 124.37 s, one warning |
| Full repository suite with pinned Chromium in the project environment | **67 passed** in 148.17 s, one warning |
| Additional Chrome runs | Five journey cases and three targeted browser cases passed |
| Ruff lint and format | Passed on 18 scoped files after formatting |
| JavaScript syntax | `node --check web/market.js` passed |
| Database preservation | Two schema initializations on a disposable SQLite backup preserved checked user, listing, booking, session and notification records. Integrity and foreign-key checks passed. The original database SHA-256 was unchanged. The synthetic legacy username collision test also passed. |

The 42 marketplace tests comprise 34 Python unit and API cases plus eight browser cases. They are included in the 67 total. The other 25 are existing research and benchmark tests, independent of marketplace behavior. R1 cross-midnight conflicts, R2 incompatible edits and R3 weekday overrides passed.

## Browser evidence

Each parameterized run used a separate SQLite file and loopback server. Three independent contexts represented a host and two drivers. The server clock was fixed at 09:00 IST on Thursday 17 December 2026. Each context loaded eight initial cards with one successful initial market response. Uncaught page errors fail the fixture.

| Viewport | Input used for journey | Result |
| --- | --- | --- |
| 360 × 800 | Keyboard | Passed |
| 390 × 800 | Pointer and form controls | Passed |
| 768 × 800 | Pointer and form controls | Passed |
| 1280 × 800 | Keyboard | Passed |
| 1440 × 800 | Pointer and form controls | Passed |

At every width the host published a Type 2 home at ₹60/hour. Both drivers found it and requested Friday 10:00–12:00 IST. The host read the alerts individually and in bulk, accepted one request and saw one confirmation and one decline. Each driver saw only the corresponding notification and booking. Both quotes stayed ₹120 after the host changed the rate to ₹85/hour and the drivers reloaded.

The confirmed slot disappeared from availability. Cancellation reopened it and notified the host. Pause hid the listing, resume restored it, and a Friday opening change to 11:00 removed the 10:00 choice. Cancelled history persisted after logout and login. Additional cases compared public pins with filtered cards, exercised empty results and checked dialog focus and recovery.

## Remaining limitations

- The CI definition was checked locally. GitHub-hosted Ubuntu execution remains unverified. Local hooks were configured in the repository without installing them into Git.
- Starlette emitted one TestClient deprecation warning about `httpx` in each Python suite. The current dependency pins were retained.
- Browser checks covered Chromium-based desktop browsers with resized viewports, keyboard input and horizontal overflow assertions. Physical devices, other engines, screen readers, contrast and a full accessibility audit remain outside this evidence.
- The sandbox initially blocked network and browser cache access. Approved local execution resolved both. Fresh temporary pytest paths and disabled cache writes avoided Windows cache permissions.
- The existing demo database was checked through a copy. No live migration or schema change was made. Payment handling remains external. No simulated visits or battery integration were added.
