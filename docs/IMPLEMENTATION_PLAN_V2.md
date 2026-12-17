# YAANIQ | Implementation plan v2

17 December 2026 · Reviewed local main at `2877605` plus working changes · Two contributors

**Next milestone** — A host publishes a home charger, two drivers request the same slot, one gets confirmed, and all three see the correct result after refresh. The first release gate is a working browser and a reproducible checkout. Phase 2 adds a simulated visit after that gate passes.

This revises the original implementation plan against the current folder. Phase 2 tasks use the YAANIQ prefix and retain their original numbers. Checkboxes describe future work. The findings below describe this snapshot. A owns backend and data, B owns browser and UX. Both sign off integration.

## Stabilization update

The baseline and checkboxes below record the original plan. For current evidence, see the [Phase 1 completion report](PHASE_1_COMPLETION_REPORT.md) and [repeatable verification commands](../README.md#verify-the-marketplace). Hosted CI and joint sign-off remain outstanding.

## 1. Scope and baseline

YAANIQ helps drivers in India find compatible charging points and reserve time at host locations. One account can drive and host. It cannot book its own listing. The prototype uses standalone FastAPI, SQLite and plain JavaScript on port 8010. Use fictional data only. The eight Pune examples comprise five instant-confirmation homes and three view-only public points on an illustrative SVG. User-created homes require approval.

**Payments stay entirely between participants.** Show “Estimated cost ₹120. Arrange payment directly with the host outside YAANIQ.” for two hours at ₹60/hour. Participants may independently choose UPI. Exclude payment initiation, QR codes, handles, links, proofs, receipts, payment state, verification and commissions. The server calculates and freezes the whole-rupee estimate when requested. Visit duration never silently changes it.

Battery prediction on ports 8000/8501 stays separate and paused pending representative field validation. No model dependency, battery score, real charger control, metering or public deployment in the demo.

| Area | Evidence from the folder | Verdict |
|---|---|---|
| P0-1 to P0-3 | [Entry point](../backend/market.py) imports the new backend/app package. That package, CI and two test directories are untracked. Local marketplace tests passed 16/16 with one TestClient deprecation warning. | Local backend works. Fresh checkout unverified. |
| P0-4 to P0-6 | [CI](../.github/workflows/ci.yml) runs Python tests only. `node --check web/market.js` fails at line 10 with unexpected `const`. | Browser walkthrough blocked. No remote CI result claimed. |
| P0-7 | [API contracts](API_CONTRACTS.md) record G1–G7. Clock, config, security, repository and [booking rules](../backend/app/services/booking_rules.py) exist. [Routes](../backend/app/api/routes.py) still contain business SQL. | Keep these changes. Visit transitions remain open. |
| P1-1 to P1-6 | Accounts, station publishing, reservations, host decisions and contention tests exist. | Retest through real browser sessions. |
| P1-7 to P1-10 | Edit, archive, weekly hours, blackouts and buffers exist in the API. Three isolated regression scenarios failed below. | Fix before release. |
| P1-11 to P1-14 | Inbox endpoints exist. Browser edits include refresh, notifications and booking changes in a broken script. | Accessibility, refresh and payment copy unverified. |

## 2. Phase 0 — recover a runnable baseline

Work in parallel on 0A and 0B. Preserve the current changes before resolving overlapping edits.

- [ ] **0A · B · P0-4** Compare [market.js](../web/market.js) with its parseable HEAD version. Preserve both versions locally. Rebuild one paths object, escape helper, API client, render path, refresh function, set of handlers and startup call. The unfinished object at lines 1–9 is only the first failure. Remove interleaved old bodies and duplicate document/window handlers. Reapply the new controls against [index.html](../web/index.html) and [style.css](../web/style.css). Verify one initial market load and one write per click.
- [ ] **0B · A · P0-1–3** Review changes individually. Include the complete imported package, entry point, tests, workflow, web assets and contracts together in the proposed change. Exclude local databases, environments, secrets, caches and generated files. Leave the already tracked research model alone. Test a clean copy of the proposed revision with a fresh database and a separate copy of an old demo database.
- [ ] **0C · A · P0-5–6** Document Windows and POSIX setup in the README. Keep Python 3.13 and the marketplace dependency file. Add pinned development dependencies for Ruff and browser tests, matching local hooks and CI. Run scoped lint/format checks, Python tests, Node syntax check and browser smoke on each PR. Fail on page errors, missing station cards or failed initial market fetch. Track the TestClient warning separately.
- [ ] **0D · Both · P0-7** Keep G1–G7. Use separate real test accounts for user-created homes. Seeded homes have no ordinary operator login. Do not add shared credentials or impersonation. Check upgrades for an existing username matching `demo_host` and prevent ownership transfer to an unrelated account. Keep G7 logout and document exact read-all path `/api/notifications/read-all`.

### Local checks from repository root

In a fresh environment install `backend/market-requirements.txt` first. Run the server in a separate terminal for the walkthrough.

```powershell
node --check web/market.js
.\.venv\Scripts\python.exe -B -m pytest tests/unit tests/integration tests/test_market.py -q -p no:cacheprovider
.\.venv\Scripts\python.exe -m uvicorn backend.market:app --host 127.0.0.1 --port 8010
```

**Gate 0** — Repeat from a clean checkout. Open http://127.0.0.1:8010/ and verify populated discovery, sign-in, publish and request across two profiles. Record revision, runtime versions, test totals, browser and any failure. Python tests alone cannot close this gate.

## 3. Phase 1 — close the booking gaps

### Three confirmed regressions

Reproduced with a temporary SQLite database, distinct accounts and an injected clock at 10:00 IST on 17 December 2026. A writes each failing integration test first. B checks the same outcome in the UI.

| Priority and test | Reproduction and observed result | Required behavior |
|---|---|---|
| P0 · R1 · P1-4/5/10 | On a 00–24 home with 15-minute buffer, confirm 23–24 on Dec 18. Dec 19 at 00–01 returned 201 and acceptance returned 200. | Reject the conflicting request with 409. Recheck at approval. Test reversed order, competing pending requests, zero buffer and 30 minutes. |
| P0 · R2 · P1-7/9 | Change Type 2 to CCS2 or add a blackout on a confirmed date. Both writes returned 200 and the booking stayed Confirmed. | Reject incompatible edits with 409 and an affected count. Preserve the entire previous listing and bookings. Verify a harmless price change still succeeds. |
| P1 · R3 · P1-7/9 | Set Friday to 09–17. PATCH a price while resending unchanged 00–24 defaults. Friday became 00–24. | Preserve overrides and blackouts. Test price alone, repeated defaults, changed defaults, closed days and explicit reset. |

### Implementation order and acceptance

- [ ] **1A · A · R1** Centralize interval calculation and overlap queries in the booking service. Convert IST date plus hour to absolute instants. Hour 24 is next-day midnight. Compare half-open intervals padded once at the end. Include neighboring days in availability, reservation, approval and automatic declines. Acquire `BEGIN IMMEDIATE` before rereading state and time. Commit confirmation, competing declines and inbox entries together. Pending requests can compete. Confirmed and later Active occupancy block conflicts. With a 12:00 finish and 15-minute buffer, the next whole-hour start is 13:00. Defer fractional starts.
- [ ] **1B · A+B · R2/R3** PATCH sends changed fields only. Track inherited versus overridden weekdays. Preserve ambiguous legacy overrides. Use explicit reset to inherit defaults. PUT requires seven unique weekdays (Monday 0 through Sunday 6) and an explicit blackout list. Missing fields return 422. Only an explicit empty list clears blackouts. Validate the resulting schedule, area, plug, power and buffer against Requested, Confirmed and later Active bookings inside the same transaction. Block incompatible changes. Snapshot title, terms and quote on request. Preserve old quotes and mark unavailable historical terms unknown.
- [ ] **1C · A · P1-1/3/5/8** Test case-insensitive unique names, password validation, salted scrypt, hashed 24-hour sessions, expiry and logout. Check owner and participant permissions on every mutation. Pause atomically declines pending requests with notifications and retains confirmations. Resume never revives declined requests. Archive hides a listing and preserves history. Block live bookings. Bring due-booking cleanup from YAANIQ-202 forward before declaring archive complete so stale rows cannot block forever.
- [ ] **1D · B · P1-2/11–14** Feed map and list from one name, area, source and plug filter. Reselect visibly or show an empty state. Provide keyboard operation, focus return, labels and accessible status messages. Poll every 20 seconds when visible with no dialog open. Prevent overlapping requests, discard stale responses after logout and refresh after writes. Preserve form input on failure. Verify unread counts, individual read and read-all across accounts. Show direct-payment wording beside estimates throughout.
- [ ] **1E · Both** Validate server-side hours, plug and area choices, price ₹1–5,000, power above 0 through 350 kW, duration 1–4 whole hours, buffers 0/15/30 minutes and today through day +7 inclusive in IST. Today requires a later hour. Check 401 signed out, 403 forbidden, 404 hidden/missing, 422 malformed/static and 409 stale/time conflicts. Test day +8 and exactly closing time. Do not trust browser prices.

### Gate 1 — evidence required

| Test | Passing result |
|---|---|
| T01 | Register, log in, expire, log out and reject reuse. No cross-account data. |
| T02 | Search, filters, empty state, map/list selection and public view-only behavior agree. |
| T03 | Owner-only controls, self-booking rejection, pause/resume, archive, inbox and R2/R3 pass. |
| T04 | Two simultaneous instant bookings give one 201 and one 409. Two competing approvals give one confirmation and one decline. R1 and adjacency pass. |
| T05 | Two hours at ₹60 stay ₹120 after price change and reload. No payment controls or payment status. Repeat on visit summary in Phase 2. |

Run a browser test at 360 and 1280 px using three isolated profiles. Host publishes a Type 2 home. Two drivers request tomorrow 10–12. Host accepts one. Verify both outcomes, notification privacy, refreshed occupancy, cancellation and reopening. Repeat with keyboard only and a failed refresh. Attach results to the change. Close Gate 1 only when T01–T05, R1–R3 and clean CI pass.

## 4. Phase 2 — simulated visits

The following rules are proposed. Agree on timing and exception handling before implementing the visit UI. Pull only the expiry foundation into Phase 1.

### YAANIQ-201 · Both · one transition contract

| Current | Actor and condition | Result |
|---|---|---|
| New | Driver reserves available home | Requested, or Confirmed for instant homes |
| Requested | Host accepts before start after revalidation | Confirmed, conflicting requests Declined |
| Requested | Host declines or pauses | Declined |
| Requested / Confirmed | Either participant cancels before start | Cancelled |
| Requested | Server time reaches start | Expired, reason unapproved |
| Confirmed | Server time reaches end without activation | Expired, reason unused |
| Confirmed | Host redeems driver's valid code during [start, end) | Active |
| Active | Host completes | Completed |
| Active | Authorized support resolves an abandoned visit with reason | Interrupted |

Extend the existing transition table. Terminal states cannot reopen. Record actor, reason, booking, prior/new state, event ID and server timestamp. Notify the host of requests, affected drivers of decisions and both parties of cancellation, expiry and visit changes. Deduplicate by event and recipient. A missed visit alone never establishes fault. Provide a host-absent report. Overruns continue blocking activation until completion or audited resolution. Notify the next driver and offer cancellation without penalty when blocked, including after scheduled start. Implement the exception explicitly. Before support exists, flag unresolved visits for local operator review.

### Delivery sequence

1. **YAANIQ-202 · A** Add versioned SQLite migrations with backups and restoration checks. Test fresh install, upgrade and rerun. Preserve IDs, hashes and quotes. Update status constraints. Apply G4 hour-column rename with matching queries while preserving API fields. Add booking events, code records and charging sessions. Read the clock after obtaining the write lock. Expire due rows before reads and mutations, including archive. Commit due transitions even if the requested action is rejected. An optional sweep improves timeliness. Test exact boundaries without sleeps.
2. **YAANIQ-203 · B** In parallel after YAANIQ-201, build fixtures for driver bookings, host requests, code display, redemption, active visit and summary. Include loading, empty, offline, expired, locked, conflict and retry views. Reload reconstructs state from the server. Keep sensitive codes out of URLs, persistent browser storage and logs.
3. **YAANIQ-204 · A** Register explicit POST paths under `/api/bookings/{id}/` for `code`, `start` and `complete` before the existing generic POST action route, or replace that route with explicit handlers. Otherwise the generic action validator can reject new actions. Add participant-only GET `summary`. Test routing through FastAPI.
4. **YAANIQ-205 · Both** Run T05–T08 with independent sessions, including two concurrent starts and a dropped completion response. Use a host-created listing because seeded owners cannot sign in normally. Disable visit actions for unattended examples and explain the demo limitation.

**Proposed code policy** — Only the confirmed driver may request a six-digit cryptographically random code from 15 minutes before start until end. Valid for five minutes capped at scheduled end. Explain early expiry before issuance. Allow three issues per booking, 60 seconds between issues and five wrong attempts per issue. Apply aggregate limits per account and booking. Store a keyed HMAC bound to booking and issue version with a separate server secret. Compare in constant time. Invalidate previous, expired or locked codes before replacement. Enforce a unique live code per booking where consumed and invalidated timestamps are both null.

**Atomic redemption** — Lock, reread time and ownership, verify status, interval, code and station occupancy. Persist failed attempts and lockouts before returning errors. On success consume the code, insert a session, transition and write events in one transaction. Enforce one session per booking and one open session per station. Roll back all success writes on failure. Completion returns the first stored end time and summary on retry. Both parties see booking ID, scheduled and actual times, original estimate and unknown measured energy. Never infer delivered kWh from rated power.

**Gate 2** — T06 covers expiry, cancellation cutoffs, late actions and repeated sweeps. T07 covers wrong actor, early, wrong, expired, locked, replaced and replayed codes, simultaneous redemption and rollback. T08 covers reload, interruption, overruns, retry-safe completion and identical summaries. Repeat T05. This is a sensible stopping point for a classroom demo.

## 5. Beyond the demo

| Stage | Work and dependencies | Exit evidence |
|---|---|---|
| 3a · A · data | Migrate with Alembic to PostgreSQL/PostGIS. Split site, independently bookable unit and connector. Convert IST hour 24 to next midnight before UTC storage. Keep weekly hours in local time. Use a GiST exclusion constraint with btree_gist on unit and padded half-open occupancy range for blocking reservations. Also guard open visits per unit. Rehearse import, reconcile counts and frozen quotes, then practice rollback. | T11 races conflict on shared units, independent units overlap, midnight and buffer cases pass. |
| 3b · Both · location | Separate approximate public points from private directions. Restrict exact details to owner and assigned confirmed/active driver in an agreed access window. Recheck every request and revoke on cancellation or end. Exclude details from search payloads, analytics, caches and logs. Review provider licence and costs before replacing the SVG. | T10 unrelated accounts denied, public responses redacted and cancellation revokes access. |
| 3c · B + A · discovery | Optional vehicle profiles, compatible plug filters, explainable ordering by availability, distance and estimate. Provide list fallback if maps, routing or location permission fail. Low-charge search cannot promise reachability or availability. | T09 provider outage and incompatible vehicle tests pass without fabricated distance. |
| 4 · Both · trust and operations | Define driver, host, reviewer and support permissions. Add verification review, reporting, appeals, suspension, completed-visit reviews, incident handling and audit logs. Use an outbox with retries and unique delivery keys for reminders and changes. | T12 unauthorized actions fail, reports are traceable and retries produce one notification. |
| 5 · Both · invitation-only pilot | Restrict hosts and geography. Obtain local safety, privacy and operational review before real visits. Test restore, feature shutdown, incident contact and rollback. Monitor conflicts, failed starts, overdue visits and reports. Pause new bookings on double confirmation, private-location exposure or unresolved critical incidents. Preserve access to ongoing visit support. | T13 restore a snapshot, reconcile records, rehearse rollback and record go/defer with both owners and reviewers. |

**Sensitive evidence proposal** — Evaluate host documents and a live driver dashboard photo only after defining the purpose, alternatives, consent, restricted access, deletion period and appeal route. Use synthetic placeholders in the demo. A photo cannot establish battery safety. Avoid exposing original evidence to other participants.

## 6. First working week and decisions

| Order | A · backend | B · frontend | Joint evidence |
|---|---|---|---|
| Day 1 | Inventory package and tests, reproduce R1–R3 | Recover script and startup | Gate 0 smoke |
| Days 2–3 | Fix interval and edit rules, add expiry foundation | Fix schedule editor, availability and refresh | R1–R3 and archive tests |
| Days 4–5 | Verify migration, accounts, races and CI | Automate three profiles, keyboard and narrow screens | Review Gate 1 and log remaining failures |

These are planning targets. Carry unfinished gates forward. Do not start visit implementation on a failing booking flow.

- **D1** Decide demo versus pilot and deadline. Plan through Gate 2 first.
- **D2–D4** Retain existing seeded ownership, HTTP errors and pause rules. Verify upgrades.
- **D5** Approve arrival window, code limits, cancellation exception and overrun support before visits.
- **D6–D9** Choose pilot city, language, provider, vehicle segment and client platform before Phase 3. Pune is sample data. Continue responsive web for the demo.
- **D10** Approve retention, support access and deletion policy before collecting personal evidence.

For each gate, record revision, environment, test IDs, expected and observed results, owner and remaining blockers. Update [contracts](API_CONTRACTS.md), [database design](DATABASE_DESIGN.md), [testing strategy](TESTING_STRATEGY.md) and [roadmap](DEVELOPMENT_ROADMAP.md) as decisions ship. Keep proposals separate from implemented behavior.
