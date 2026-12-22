# YAANIQ Phase 2 implementation plan — simulated charging visits

Planning draft against `96e475f` · 18 December 2026 · Fictional Pune demo

**Outcome:** On a host-created Home, the confirmed driver shows a short-lived code. The assigned host starts and ends one simulated visit. Both accounts recover the same record after reload, retry or restart.

## Phase 2 status

YAANIQ-204 local update, 22 December 2026. The branch adds migration 0004, participant visit data, arrival verification, completion, summaries, history and reports. See [local key setup](API_CONTRACTS.md#local-visit-setup) and [HTTP regression tests](../tests/integration/test_visits.py). The limits below are the implemented demo defaults pending joint review. Frontend integration and hosted CI remain open.

Earlier planning snapshot at `73abd0b`, 20 December 2026.

The CI workflow fix is merged into this snapshot. Local verification passed 57 marketplace unit and integration tests and the JavaScript syntax check. Hosted CI and joint review still need recorded evidence. The baseline below describes the earlier revision.

| Ticket | Evidence and next step |
| --- | --- |
| 201 · Both | Use the [visit contract](API_CONTRACTS.md#phase-2-visit-contract) and [JSON examples](visit_examples.json). Confirm the [open decisions](#open-decisions-for-yaaniq-201) together before setting limits or enabling operator intervention. |
| 202 · Backend | Migrations 0002/0003, expiry, occupancy, events, retry protection for existing actions and internal session transitions are implemented. Keep the [regression tests](../tests/integration/test_phase2_lifecycle.py). Verify blocked-driver and overdue behavior through the API for T06. |
| 203 · Frontend | Replace hard-coded booking buttons in [market.js](../web/market.js) with server-provided actions. Build both roles and all eight states with fixtures, including disabled demo visits, reload and error recovery. |
| 204 · Backend | First add participant-specific visit data to the market response. Then add code storage, issuance and redemption, completion, summary, history and reports. Extend receipts beyond result status. Persist failed attempts across rejected requests and test replay, permissions, expiry and concurrent requests. Keep interruption restricted to an approved operator. |
| 205 · Both | Connect two real accounts on a fictional host-created listing. Verify T05 through T08, including a lost completion response, reload and one matching summary. Run browser tests and record the hosted run and both reviews. |

## Baseline and entry gate

The [completion report](PHASE_1_COMPLETION_REPORT.md) records local stabilization (42 marketplace tests included in 67 total). It leaves hosted Ubuntu CI and both contributors' Gate 1 review unverified. Record the passing revision and both reviews before implementation. These counts are historical evidence only.

| Existing implementation | Proposed change |
|---|---|
| [Factory](../backend/app/factory.py) injects a clock and SQLite path, initializes on lifespan and serves the static UI | Keep one FastAPI app and file. Run versioned upgrades before serving requests. |
| [Rules](../backend/app/services/booking_rules.py) handle quotes, IST windows, neighboring dates, buffers and four manual transitions | Extend the table and share guards with action projection. Completed is already a terminal constant but has no producing action. |
| [Repository](../backend/app/repo/market_repo.py) locks before sampling time, expires requests at start and confirmations at end, preserves expiry across HTTP rejection | Keep this behavior. Add events, code cleanup, occupancy checks and durable failed-attempt accounting. Login sessions stay separate. |
| [Routes](../backend/app/api/routes.py) support instant and approval bookings, snapshots, pause, archive and in-app alerts. Edit and archive checks already mention Active. Busy and conflict queries only count Confirmed. | Cover Active throughout availability, add visit endpoints and tighten late cancellation. |
| [Browser](../web/market.js) has Explore, My bookings, Host space, Alerts, dialogs and 20-second polling | Extend cards and dialogs with server-authorized actions, recovery and history. |

Use the status table above to distinguish implemented work from planned behavior. Follow [R05–R08](SOFTWARE_REQUIREMENTS.md), [G1–G6](API_CONTRACTS.md) and the [earlier plan](IMPLEMENTATION_PLAN_V2.md) subject to the decisions below. No hardware, telemetry, power-based energy calculation, payments, invoices, settlement or battery prediction. Keep the research app, dataset, model, benchmark and dependencies isolated. The estimate always comes from bookings.amount in whole INR.

## Booking contract and permissions

Let S and E be scheduled instants from slot_instants(day, start, end) in IST, including hour 24 as next midnight. Let t be the injected server time after the write lock. Keep the existing 1–4 hour, today through day +7, opening, blackout and 0/15/30 minute buffer rules. Creation by an authenticated non-owner at an available Home produces Requested or, for instant booking, Confirmed. No other initial state is legal.

Each row partitions all eight destinations. **Every same-state write is forbidden.** A replay or informational event leaves state untouched. An allowed edge without its guard is also forbidden.

| From | Allowed destinations | Forbidden destinations |
|---|---|---|
| Requested | Confirmed, Declined, Cancelled, Expired | Requested, Active, Completed, Interrupted |
| Confirmed | Cancelled, Expired, Active | Requested, Confirmed, Declined, Completed, Interrupted |
| Declined | None | All eight |
| Cancelled | None | All eight |
| Expired | None | All eight |
| Active | Completed, Interrupted | Requested, Confirmed, Declined, Cancelled, Expired, Active |
| Completed | None | All eight |
| Interrupted | None | All eight |

| Event | Authority and guard | Effect |
|---|---|---|
| requested / instant_confirmed | Driver creates as above | Freeze snapshots and quote. Recheck occupancy even for instant creation. |
| accepted | Station owner, Requested, t < S, listing and schedule still valid, no buffered conflict | Confirm and decline overlapping requests across adjacent days atomically. Apply the same competing-request rule on instant confirmation. |
| declined / paused / displaced | Owner declines or pauses before S, or system resolves competition | Decline affected requests. Resume never restores them. Existing confirmations survive pause and remain usable. |
| cancelled | Driver or owner before S in Requested or Confirmed | Release reservation and revoke code. |
| blocked_cancelled | Confirmed driver during [S,E) while a previous visit or its turnaround still blocks the station | Allow late cancellation without penalty. No general late cancellation. |
| unapproved / unused | System at t ≥ S for Requested or t ≥ E for Confirmed | Expire once, invalidate codes. An unused slot does not assign fault. |
| started | Assigned host during [S,E), Confirmed, valid code and station free | Consume and open one Active session. |
| completed | Assigned host while Active, including after E | End once as Completed. |
| interrupted | Audited local operator resolution of Active with reason, later authorized support | Close once as Interrupted with distinct outcome. |

Driver means bookings.driver, host means stations.owner. Resolve both from the database on every call. Only participants see their booking, visit history and summary. Only the driver issues or replaces a code and reports host absence during [S,E) on Confirmed. Only the host submits it and completes. Either participant may flag an Active interruption. Reports are structured, once per actor and kind per booking, and never change status. Unrelated accounts have no visit rights. Disable visits for missing or system owners, including demo_host. Preserve browsing and existing demo reservations with an unattended-example explanation.

Phase 2 has no support login or public interrupt endpoint. Proposed offline maintenance command requires restricted machine access, operator identity, case reference, booking ID and reason (abandoned, participant_report or simulation_fault). Reuse the locked transition service, record the operator and notify both parties. Repeating the same case returns its result. Future support requires an explicit scoped role, assigned case and audited reads and writes. Permit minimal timeline inspection and interruption only. Deny code access, impersonation, approval, start, completion, quote changes, deletion and reopening.

## Session, occupancy and recovery rules

- Before successful redemption there is no charging session. Start records server time. Active has no end. Completion or interruption records server time once and releases the open-session lock. Reject clock regression before start time and flag for review. No pause, resume or second session. A new visit needs a new booking.
- Keep scheduled Confirmed and Active intervals in busy slots, reservation and approval checks, schedule edits and archive guards. Preserve the original interval and buffer for an early finish in availability checks. For late finishes propose turnaround through actual end plus buffer. Compare against the later of scheduled and actual end, including across midnight. Never expose participant data in public busy rows.
- At E an Active visit becomes overdue without changing state. On first observation alert participants and flag local review. Block new reservations and approvals on that station while overdue. For each subsequent confirmation in its arrival interval blocked by occupancy or remaining turnaround, notify its driver once, expose blocked cancellation, and retry availability after refresh. Never spend a valid code on a blocked start. Do not extend the next deadline. Preserve existing bookings until cancellation or normal expiry.
- Early arrivals wait for S. Late arrivals can start until E exclusive. If the host is unavailable before S, either side can cancel. After S record host_absent and notify the host, allow recovery until E, then expire unused. A disconnected browser, expired login or process restart never ends an Active visit. On startup and relevant reads and writes reconcile due rows, open visits and alerts from SQLite. Without traffic, alerts may be delayed until the next sweep. No client timer authorizes a transition.

## Arrival verification

Adopt the [earlier code proposal](IMPLEMENTATION_PLAN_V2.md) with these explicit defaults. For general token safeguards see [OWASP guidance](https://cheatsheetseries.owasp.org/cheatsheets/Forgot_Password_Cheat_Sheet.html).

1. Issue only during [S − 15 minutes,E). Show a warning if expiry precedes or equals S. Generate six ASCII digits with a cryptographic random generator, preserving leading zeros. Expire at min(t + 5 minutes,E). Enforce three issues per booking and at least 60 seconds between issues. A replacement atomically revokes the prior issue. Reject repeated numeric values against earlier versions using their original bindings.
2. Store only HMAC-SHA256 over an unambiguous encoding of purpose, booking ID, issue version and digits. Use a dedicated random secret outside SQLite and source control, stable across restarts. Store key ID and retain verification keys through outstanding lifetimes. Fail closed on missing keys. Compare in constant time. Require the displayed issue version alongside the digits so stale submissions cannot penalize a replacement.
3. At five wrong guesses invalidate that issue. Cap total wrong guesses at 15 per booking. Propose rolling account limits of 10 issues per driver and 20 failed submissions per host per 15 minutes across bookings. Count stale submissions toward account throttling only. Persist counters across restarts. Check authorization, timing and occupancy first. At exhaustion show the next permitted action or wait for expiry. No bypass.
4. Return plaintext only in the initial issue response. Use HTTPS outside loopback, same-origin JSON, reject foreign origins on mutations, and set Cache-Control no-store on private responses. Redact request bodies, validation echoes, logs, traces and test artifacts. Keep secrets out of URLs, events, notifications, persistent browser storage and analytics. Clear on dismissal, expiry, logout or account change.

## SQLite design and migration

Extend [the existing schema](DATABASE_DESIGN.md). New IDs are integer primary keys, references are foreign keys with restricted deletion unless noted, times are UTC integer microseconds rendered as RFC 3339 UTC in new APIs. Required unless marked ?. Keep legacy timestamp formats readable.

| Relation | Fields and enforcement |
|---|---|
| bookings | Preserve ID, driver, station, day, amount and all snap_* columns. Rename start/end to start_hour/end_hour per G4. Require one of eight statuses. Keep one_request uniqueness including Active and index station/status/day. Add UNIQUE(id,station) for composite references. |
| charging_sessions | id, booking_id UNIQUE, station_id, started_at, ended_at?, outcome?, reason?. Composite FK to bookings(id,station). Require either open with null end/outcome or ended_at ≥ started_at with Completed or Interrupted. Require interruption reason. Unique station_id where ended_at IS NULL. No energy column needed. |
| arrival_codes | id, booking_id, version, digest, key_id, issued_at, expires_at, failed_count (0–5), consumed_at?, invalidated_at?, invalidation_reason?. Unique booking/version and unique booking where both closing times are null. Closing causes mutually exclusive. Index expiry. Mark stale rows invalid before inserting. |
| booking_events | id, booking_id, kind, from_status?, to_status?, actor_type, user_id?, operator_ref?, reason?, case_ref?, occurred_at, dedupe_key UNIQUE. Append only, ordered by booking_id/id. Creation has no prior status. Informational events omit both statuses. Record each transition, code lifecycle, report and block without secrets. |
| notifications | Extend existing id, user_id, booking_id, message, created_at, read_at with nullable event_id FK for legacy compatibility. Unique(event_id,user_id) for new deliveries. Preserve inbox ordering, read-one and read-all. |
| session_history | Append-only id, session_id, event_id UNIQUE, kind, occurred_at. Index session_id/id. Link start, overdue, reports and closure to same-booking events. Derive participant timeline from safe event fields. No duplicate summary storage. |
| operation_receipts | user_id, operation, request_key composite primary key, booking_id, safe request fingerprint, result reference, HTTP status, error_code?, created_at. Bind sensitive input with a separate keyed digest. Never cache plaintext. Retain through demo lifetime. |
| attempt_log | id, user_id, booking_id, kind, occurred_at. Index user_id/kind/time. Prune outside rolling window. Booking totals come from code rows. |

Notify the owner on request, driver on decision, both on cancellation, expiry, reports and session changes. Skip absent recipients. Use stable dedupe keys per logical occurrence, including issue version or blocked booking as appropriate. Record event and inbox rows in the same commit. Keep failed guesses out of participant history.

### Upgrade and restore runbook for YAANIQ-202

1. Stop writers and old workers. Inspect user_version, schema, index definitions and integrity. Reject unknown layouts or newer versions. For an existing file take a restricted, timestamped [SQLite backup](https://sqlite.org/backup.html), checksum it, restore to a temporary path, run integrity_check and foreign_key_check and compare per-table counts and critical values before migration.
2. For empty or recognized unversioned databases apply 0001_baseline using the existing additive column repairs and safe seed logic. Preserve legacy demo_host collision behavior. Verify expected columns before marking version 1. Never reseed over user data. Skip completed versions.
3. Apply 0002_visits.sql under exclusive maintenance with one explicit transaction per version. Recheck version after locking. Execute individual statements without implicit executescript commits. For parent rebuilds disable foreign keys only on the maintenance connection before BEGIN, copy by explicit column mapping into a constrained replacement, drop old and rename replacement, rebuild indexes and restore child references. Check foreign keys before commit and re-enable enforcement in finally outside the transaction.
4. Backfill a baseline event per legacy booking with observed state and migration time only. Never fabricate earlier actors, sessions or alerts. Halt on invalid rows or Active/ended visits lacking evidence. Compare IDs, credentials, login tokens and expiries, ownership, schedules, blackouts, snapshots, amounts, statuses and notification read flags. Require integrity_check = ok, empty foreign_key_check and matching mapped records before setting user_version in the same commit. Update all SQL and fixtures together, alias hours back to start/end on the wire.
5. On failure roll back, keep service closed and inspect version. On crash reopen and resume only verified versions. If restoration is required preserve the failed file and sidecars, restore the verified backup into a clean path with matching application and keys, rerun checks and smoke tests before switching. After new writes, reconcile newer records before rollback or forward-fix. Never silently discard visits. Test upgrade twice and restore on disposable copies.

## HTTP contract

Keep the [Phase 1 contracts](API_CONTRACTS.md) and HttpOnly SameSite=Strict yaaniq_session cookie with absolute 24-hour expiry, Secure over HTTPS. No battery token. Resolve user and role before exposing booking details. Register literal action routes before the generic POST matcher in routes.py or replace it with explicit routes. All paths below use /api/bookings/{id} with positive integer ID unless absolute. New POSTs require Idempotency-Key (UUID), application/json and strict objects with no extra fields. No client-supplied actor, status, price or timestamp.

| Method and suffix | Caller and request | Success JSON shape |
|---|---|---|
| POST /api/bookings | Signed-in driver, existing {station:int,day:YYYY-MM-DD,start:int,hours:int} | 201 {id:int,status:Requested or Confirmed} |
| POST /accept, /decline, /cancel | Existing bodyless actions per guards | 200 {status:booking status} |
| GET /api/market | Public, no body. Existing anonymous behavior | 200 existing envelope, add VisitView to each private booking as visit and station-level unavailable flag for overdue occupancy |
| POST /code | Driver, {} | 201 {version:int,code:string,expires_at:time,remaining_issues:int} |
| POST /start | Host, {version:positive int,code:string matching ^[0-9]{6}$} | 201 {session_id:int,booking_id:int,status:Active,started_at:time} |
| POST /complete | Host, {} | 200 Summary |
| POST /report | Driver on Confirmed or participant on Active, {kind:host_absent or interruption} | 200 {event_id:int,kind:string,recorded_at:time} |
| GET /summary | Participant, no body, Completed or Interrupted only | 200 Summary |
| GET /history | Participant, no body | 200 {booking_id:int,items:[{event_id:int,kind:string,occurred_at:time}]} in event order, empty before start |

**VisitView** contains allowed_actions (array drawn from accept, decline, cancel, code, start, complete, report, summary, history), eligible (boolean for attended listing), blocked and overdue (booleans), session_id and started_at (nullable), code_version, code_expires_at and next_issue_at (nullable), remaining_issues (integer) and code_state (none, live, expired, locked, consumed or revoked). Restrict issuance metadata to driver except version and live status needed by host. Never expose another booking's identity. Derive actions using the same guards as writes, including throttle and deadline checks.

**Summary** contains booking_id and session_id (integers), status (Completed or Interrupted), scheduled_start, scheduled_end, started_at and ended_at (times), estimated_inr (frozen integer), measured_kwh (always null), simulated (true) and reason (nullable participant-safe category). Both participants receive identical values, even after edits. Exclude internal operator references.

New errors use a string detail compatible with the current UI and a stable machine code, for example `{"detail":"Refresh this booking.","code":"state_changed"}`. Preserve current Phase 1 error shapes. Sanitize FastAPI validation failures on secret-bearing routes.

| HTTP | Codes and recovery |
|---|---|
| 401 / 403 / 404 | sign_in_required, forbidden, booking_missing respectively. Clear private UI on auth loss. Deny unrelated callers before state checks. |
| 409 | state_changed, too_early, window_closed, station_blocked, visit_unavailable, summary_pending, key_reused or code_already_issued. Refresh before a new intent. |
| 410 | code_expired while booking remains eligible. Request replacement if permitted. |
| 422 | invalid_request including malformed key or code format, or invalid_code for a failed verification. Never echo input. |
| 429 | cooldown, code_locked or limit_reached. Include Retry-After in seconds for temporary limits. Show exhaustion when no retry remains. |
| 503 / 500 | temporarily_unavailable for lock timeout or missing key, internal_error for unexpected failure. No database detail. Reconcile and retry with the same key. |

## Transaction and retry protocol

1. Reuse MarketRepo.connect_with_expiry and its 10-second SQLite timeout. BEGIN IMMEDIATE → sample clock once → reconcile due bookings, codes and occupancy → operation savepoint. Use the same snapshot for visit reads. Keep all network and UI work outside the lock.
2. Authenticate and authorize, then check receipt before transition guards. For Phase 1 booking POSTs accept an optional key for compatibility and have the updated browser supply it. Scope by user and operation, fingerprint path including booking and normalized body. Same key and different input returns 409. Exact replay returns original safe result or recorded rejection without another attempt. A repeated successful issue returns code_already_issued with no secret and no new issue. If the response was lost, refresh metadata and explicitly replace after cooldown.
3. Recheck state, deadlines, occupancy and limits under lock. **Important implementation change:** raising HTTPException inside today's savepoint discards failed guesses. For counted failures write only counters, invalidation, audit and rejection receipt, exit normally to commit, then emit the error. Ordinary rejected operations roll back to the savepoint and commit reconciliation. Unexpected exceptions roll back the entire transaction.
4. For start conditionally consume the live unexpired version, insert session, update booking WHERE status='Confirmed', append event, history, notifications and receipt. Require one affected row per guarded write. For closure update only an open session and Active booking together. Commit before responding. Translate recognized uniqueness races to 409 after rollback. Never publish partial effects.
5. Distinct start keys racing yield one creation and one conflict. Completion on an already Completed booking by its host returns the original summary even with a new key. Completion against Interrupted conflicts. Concurrent operator closure and completion have one winner. Reports return the original event on duplicate. After timeout use bounded backoff with jitter and the same key, then refresh. After reload read state first. Never automatically reissue codes or resubmit guesses.

## Browser journeys

- **Explore and booking dialog** retain filters, pins, frozen estimate and direct-arrangement notice. Explain unattended examples before booking. Reflect occupancy and buffers. Keep server checks authoritative even when the tab is stale.
- **My bookings** shows Requested with cancel, Confirmed with IST window and check-in availability, then a deliberate reveal dialog with version, six digits, expiry, remaining issues and replacement warning. Explain early expiry before issuance. Offer host-absent reporting or blocked cancellation when eligible. Show distinct decline, cancellation and neutral expiry explanations.
- **Host space** keeps accept and decline. On confirmed cards show a labelled numeric-text input retaining leading zeros, issue version and Start simulated visit. Disable duplicate submissions, clear digits after submission and explain expired, locked or blocked states. Active cards offer Finish with confirmation and report interruption.
- **Both accounts** show server start, elapsed time, overdue warning and a pending-review notice for flags. Completed shows “Visit completed. This summary records your charging session only.” Interrupted shows its own outcome. Show scheduled and actual IST times, original estimate, “Energy not measured” and ordered history. Alerts link back to the authorized card.
- Preserve polling pauses during dialogs and writes. Refresh on close, reconnect, visibility return and mutations. Use server now for countdowns and hide expired digits even in an open dialog. Handle empty, loading, offline, retry and stale states. Disable writes while uncertain. Restore focus, support keyboard and live announcements, and clear private dialogs on logout or anonymous refresh.

## Verification and delivery

Extend [the test strategy](TESTING_STRATEGY.md) and existing CI. Use separate temporary SQLite files, injected clocks and real independent connections. Never sleep to cross deadlines.

| Layer | Required evidence |
|---|---|
| Unit | Enumerate all 64 state pairs and every action/actor guard. Test immediately before, at and after S−15m, S, E, code expiry, cooldown and login expiry. Cover midnight, buffers, leading zeros, binding, rotation, issue and guess limits. |
| API and repository | Exercise actual FastAPI dispatch, unrelated users, revoked cookies, origin rejection, seeded listings, paused confirmations, archive, report privacy and redaction including 422. T05 keeps ₹120 after rate edit. T06 proves expiry survives rejected actions. Check no energy calculation or financial fields. |
| Migration and faults | Fresh, legacy collision, populated upgrade, repeat, unsupported version, corrupt input, forced failure mid-copy, restart and backup restore. Inject faults after consume, session insert, booking update and alert insert. Compare all tables before retry. Restart with live code, locked code, overdue session and persisted receipts. |
| Concurrency | Barrier-synchronize independent clients for issue/replace, fifth guess versus redemption, start/start (T07), blocked cancel/start, approval versus expiry, complete/interrupt, double completion and sweep races. Assert legal serialized results, exact row counts and one alert per event/recipient. Hold writer across deadline to verify post-lock time. Test busy timeout and recovery. |
| Browser | Extend Playwright host and two-driver contexts at 360, 390, 768, 1280 and 1440 px. Repeat Phase 1 journey and T05–T08. Test early and late arrival, absent host, no-show, blocked next driver, code loss, wrong host, logout, offline and reload. Drop completion response after commit (T08), compare both summaries and single history. Check keyboard focus, overflow and no secrets in storage or captured logs. |

| Ticket | Owner and dependencies | Responsibility and acceptance |
|---|---|---|
| YAANIQ-201 | Both after Gate 1 | A reviews state, data and error contracts. B reviews copy and action fixtures. Approve decisions below, reconcile requirements/API/database docs and agree on examples for every role and terminal state. |
| YAANIQ-202 | A after 201 | Deliver migration runner, restore drill, events, receipts, notification uniqueness, shared transitions, expiry and availability changes. Fresh/upgrade/rerun and rollback evidence passes, T06 and Phase 1 regressions green. |
| YAANIQ-203 | B after 201, parallel with 202 | Build fixture-driven cards, dialogs, timeline, errors and recovery. Demonstrate all eight states and both roles at existing widths, including disabled unattended visits and secret clearing. |
| YAANIQ-204 | A after 202 | Implement code controls, endpoints, action projection, occupancy, reports and approved operator path. Prove atomicity, restart recovery, T07 and T08 including contention and redaction. Supply response fixtures to B. |
| YAANIQ-205 | Both after 203 and 204 | B connects real endpoints and runs browser journeys. A verifies database invariants, restore and CI. Both record revision, test counts, limitations and go/defer decision. Require T05–T08, Phase 1 regressions, Ruff lint/format, JS syntax and hosted marketplace CI to pass. |

### Open decisions for YAANIQ-201

These defaults are proposals pending joint sign-off, particularly D5 in the [implementation plan](IMPLEMENTATION_PLAN_V2.md).

- Confirm the 15-minute issuance lead, five-minute lifetime, three issues, cooldown, attempt thresholds and handling of early codes that expire before arrival.
- Confirm the tighter cancellation cutoff and driver-only blocked exception, including turnaround after an overrun. Decide whether to reserve unused time after early completion as proposed.
- Name the local operator and approve offline access, reason categories and review timing before enabling interruption. Until approved, keep flagged sessions open and blocking. No automatic forced completion.
- Decide whether request-driven reconciliation meets alert timing needs or to schedule a periodic sweep using the same transaction. Approve secret provisioning, rotation, backup access and retention for receipts and events before use beyond disposable fixtures. Collect no personal evidence in this phase.
