# API contracts

[Architecture](SYSTEM_ARCHITECTURE.md) · [Booking rules](PRD.md#acceptance-criteria) · [Database](DATABASE_DESIGN.md)

[Bookings](#booking-lifecycle) · [Visits](#phase-2-visit-contract) · [Discovery](#phase-3-discovery-contract--yaaniq-301) · [Reports](#phase-4-report-contract--yaaniq-401) · [Staff access](#people-and-permissions) · [Staging](#phase-5-local-https)

## Phase 1 — Marketplace on port 8010

[Live schema when running](http://127.0.0.1:8010/docs) · [Source](../backend/market.py)

Use JSON and the same browser session. Registration and login set the HttpOnly `yaaniq_session` cookie for 24 hours. The server checks the same injected clock at issuance and validation. Expiry is absolute. At exactly 24 hours the token no longer grants access, even if a client resends it. Logout revokes only the presented session. Browsing is public. An expired or missing cookie yields an anonymous market with empty bookings and notifications. Protected endpoints return 401 for otherwise valid requests. Listing changes and reservations require the cookie. The battery API token has no role here.

| Method and path | Input | Success |
| --- | --- | --- |
| POST /api/account/register | name, password | 200 with user id and session cookie |
| POST /api/account/login | name, password | 200 with user id and session cookie |
| POST /api/logout | No body required | 200 and session revoked |
| GET /api/market | No parameters | 200 with user, areas, area_points, now, stations (with schedule, blackouts, buffer_minutes), bookings, busy slots, notifications |
| GET /api/stations/{key}/photo | Same visibility as the listing, including owner access while paused | 200 JPEG or 404 |
| POST /api/stations | title, area, plug, kw, price, opens, closes, optional buffer_minutes and photo | 201 with listing id |
| PATCH /api/stations/{id} | Owner only; optional title, area, plug, kw, price, opens, closes, buffer_minutes, reset_schedule, photo | 200 (existing quotes stay frozen; 409 if live bookings incompatible) |
| PUT /api/stations/{id}/schedule | Owner only; 7 unique weekdays (0–6) and explicit blackouts list | 200 (422 if incomplete; 409 if live bookings fall outside) |
| DELETE /api/stations/{id} | Owner only; soft-delete when no live Requested/Confirmed/Active bookings | 200 (or 409 if live bookings exist) |
| POST /api/stations/{id}/pause or /resume | Owner only; pause auto-declines pending Requested bookings | 200 |
| POST /api/bookings | station, day, start, hours | 201 with id and Requested or Confirmed status |
| POST /api/bookings/{id}/accept or /decline | Host only | 200 with new status |
| POST /api/bookings/{id}/cancel | Driver or host | 200 with Cancelled status |
| GET /api/notifications | Authenticated user | 200 with recent in-app notifications |
| POST /api/notifications/{id}/read | Authenticated user | 200 |
| POST /api/notifications/read-all | Authenticated user | 200 |

### Request sequence

1. Register the host. Use a 3–24 character username with letters, digits, underscore or hyphen and an 8–128 character test password.
2. Read `GET /api/market`. The station's area is a zero-based index into `areas`. Publish with `{"title":"Demo Court","area":0,"plug":"Type 2","kw":7.4,"price":60,"opens":7,"closes":22}`. Connector choices are Type 2 and CCS2.
3. In the driver's separate session, use the returned station ID and a valid future IST date. Example body shape for a booking is `{"station":9,"day":"YYYY-MM-DD","start":10,"hours":2}`. Replace both example values. Never submit a price with the request.
4. The host accepts using the **booking** ID. Refresh the market for each participant. The example amount is 120 whole rupees. The driver sees the reservation under My bookings.

Public station rows cannot be booked even if their owner is null. The client filters station data locally. The public busy list contains confirmed station intervals without driver details. The browser refreshes after writes and polls every 20 seconds while visible, including on Explore. A dialog or pending request defers background polling.

### Failure handling

| HTTP | Meaning | Client action |
| --- | --- | --- |
| 401 | Invalid credentials or missing session | Ask the user to sign in |
| 403 | Forbidden booking or access | Do not retry as another participant |
| 404 | Unknown booking or inaccessible listing | Refresh the list |
| 409 | Conflict, invalid time, duplicate or stale state | Reload availability before choosing a new action |
| 422 | Invalid fields or opening hours | Correct the request |

Marketplace errors use FastAPI's `detail` field. Successful bookings never depend on an external payment response. There are no payment endpoints or financial status fields. The value of `amount` is a quote only.

### Contract decisions (Phase 0 / YAANIQ-201)

| ID | Decision |
| --- | --- |
| G1 | A system account `demo_host` (`is_system=1`, login disabled, username reserved) owns the 5 seeded home chargers while keeping instant confirmation (`instant=1`). Upgrades do not transfer ownership to any pre-existing non-system `demo_host` user. Public stations have `owner=NULL` and remain view-only. |
| G2 | `422` is returned for malformed or static validation failures (`closes <= opens`, invalid ISO dates, invalid `hours` or `buffer_minutes`, incomplete 7-day schedules). `409` is returned for time/state conflicts (outside opening/weekday hours, blackout day, slot already taken including cross-midnight buffers, start hour already passed, stale status, incompatible station/schedule edits with live bookings, or archiving with live bookings). |
| G3 | Pausing a listing keeps `Confirmed` bookings intact and auto-declines pending `Requested` bookings in the same transaction, notifying affected drivers. |
| G4 | Migration 0002 uses `start_hour` and `end_hour`. HTTP representations retain `start` and `end`. |
| G5 | Session tokens are stored hashed (SHA-256) in `sessions.token`; cookies use `HttpOnly`, `SameSite=Strict`, and `Secure` when `YAANIQ_COOKIE_SECURE=true`. |
| G6 | Either participant may cancel Requested or Confirmed before start. During the confirmed interval only the blocked driver may cancel. Active and terminal bookings reject cancellation. |
| G7 | `POST /api/logout` remains at `/api/logout` for compatibility. `POST /api/notifications/read-all` marks all unread notifications for the signed-in user as read. |

## YAANIQ-201 and YAANIQ-202 — implemented booking contract

Keep the existing request and response bodies. Booking creation and accept, decline and cancel accept an optional `Idempotency-Key` UUID. A successful command records its result atomically, scoped to the authenticated account and action. Repeating the same key and validated payload or target returns the original status code and body. Read the market for current state. Reusing the key with a different target or payload returns 409. Invalid keys return 422. Rejected commands do not reserve a key. Without a key the existing state and uniqueness checks apply.

Booking times use IST and canonical YYYY-MM-DD dates. At the exact start a pending request expires. At the exact end an unused confirmation expires. Startup and routes entering a marketplace transaction reconcile due rows, including account writes and inbox read acknowledgements. Each transaction samples the injected server clock once after acquiring the write lock and converts the instant to IST. Requests rejected before entering the transaction do not run a sweep. Expiry events and alerts survive a subsequently rejected HTTP action. No background timer runs. After sign-in, stale or illegal actions return 409, unrelated users receive 403 and missing bookings return 404. Existing errors retain their detail field.

Market busy slots include active and reserved post-visit intervals. Stations gain a boolean `unavailable` for an overdue open session. The server enforces turnaround through the later of actual and scheduled end, blocks new confirmations while overdue and alerts affected participants once. A blocked confirmed driver can use the existing cancel path until the obstruction clears or the window ends. Cancellations notify both participants.

See the [state matrix](#booking-lifecycle). The visit API now calls the verified start and host completion transitions. Operator interruption remains internal. No HTTP caller can supply verification, override state or read audit tables. Staff use the existing session with a separate, locally provisioned grant.

### Booking lifecycle

| Current state | Allowed changes |
| --- | --- |
| Requested | Before start the host can accept or decline and either participant can cancel. Pause or displacement declines the request. At start the system expires it. |
| Confirmed | Either participant can cancel before start. During the slot only a blocked driver can cancel. A verified host start enters Active. At the exclusive end an unused booking expires. |
| Active | Host completion enters Completed. An audited operator interruption enters Interrupted. Passing the scheduled end keeps the visit active and blocks another start. |
| Declined, Cancelled, Expired, Completed, Interrupted | No outgoing changes. A successful retry can replay the recorded result without another transition. |

The generic action route accepts only accept, decline and cancel. Dedicated routes handle visit operations. An HTTP rejection after reconciliation discards command writes while preserving due transitions and alerts. An unexpected database failure rolls back the entire transaction. Refresh the market after a conflict to obtain current state.

### Local visit setup

Migration 0004 runs at the next server startup. Stop old writers first. Keep the generated backup private. The server needs a dedicated secret for code operations. For a disposable local run with a fresh database, create a process-only key in PowerShell before launching Uvicorn from that shell.

```powershell
$env:YAANIQ_VISIT_KEYS = python -c "import json,secrets; print(json.dumps(dict(local=secrets.token_hex(32))))"
```

For persistent use, provision this JSON object from a private secret store. Map key IDs to at least 32 random bytes in hexadecimal. The first key signs new issues and verification receipts. Keep the same configuration across restarts. When rotating, retain earlier keys for verification and receipt retries. Never commit keys. Absent or invalid configuration disables issuance and redemption with HTTP 503. Use only fictional listings and loopback HTTP for the demo.

Each new POST requires JSON and an Idempotency-Key UUID. Use one fresh UUID per intent and repeat that UUID only for an identical retry. Only the first successful issuance returns digits. Failed verification retries replay their original error. Secret-bearing validation errors omit input. Host and driver reports are deduplicated per booking, actor and kind. There is no public interruption endpoint.

## Phase 2 visit contract

YAANIQ-204 adds the six routes below and the private booking field `visit`. Use the [JSON fixtures](visit_examples.json) for frontend development. The [HTTP contract](#visit-fields-and-errors) defines field types, permissions and errors. Keep the existing reservation endpoints unchanged.

Use `/api/bookings/{key}` as the prefix. Each new POST requires a JSON object and a UUID `Idempotency-Key`. Reuse that key for retries of the same action. Use the existing session cookie. Times in new responses are UTC RFC 3339 strings. Display them in IST.

| Method and suffix | Actor and JSON body | Success and fixture key |
| --- | --- | --- |
| POST /code | Confirmed driver, `{}` | 201 `code` |
| POST /start | Assigned host, `{"version":1,"code":"012345"}` | 201 `start` |
| POST /complete | Assigned host on Active, `{}` | 200 `summary` |
| POST /report | Driver on Confirmed, `{"kind":"host_absent"}`, or either participant on Active, `{"kind":"interruption"}` | 200 `report`. Reporting leaves status unchanged. |
| GET /summary | Participant on Completed or Interrupted | 200 `summary` |
| GET /history | Participant, any status | 200 `history` for this booking only. Empty items before start. |

In `GET /api/market`, read `booking.visit.allowed_actions` for each private booking. The fixtures show the driver and host at the same instant after issuance. Omit driver-only issuance details for hosts. A host needs the current live version to submit a code. Never put the code itself in market data, logs, browser storage or retry receipts. A successful issuance replay returns 409 `code_already_issued`. Refresh and explicitly replace a lost code when allowed.

Register literal POST routes before the existing generic action matcher. Derive the actor from the session, enforce all guards on writes and return the same summary on completion retry. Keep measured energy null and preserve the original estimate. The sample report illustrates an alternative path, independent of the successful visit.

### Visit fields and errors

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

## Phase 3 discovery contract — YAANIQ-301

Original fixture for [R09 and R10](PRD.md#acceptance-criteria). See the implementation notes below for runtime differences. Use [the fictional fixture](phase3_examples.json) for contract tests. Its public point represents a fictional neighbourhood. It can be used for a demo route preview only.

- `GET /api/discovery?area=0&plug=Type%202&day=2026-12-24&start=11&hours=1` returns the fixture's `response` at the supplied test clock. Times are IST, the area is the existing zero-based index and amounts are whole INR. The initial slice covers neighbourhood and connector filtering for a scheduled slot.
- Return one item per available unit with only its matching connectors. A unit with two compatible plugs still gets one card. Use `unit_id` for selection and the same results for map and list. A valid empty search returns 200 with an empty array. A failed search must not be represented as zero results. Public fixtures remain view-only.
- Treat results as stale at 60 seconds or on a failed refresh. Map failure alone leaves discovery usable. Public responses exclude private geography, booking IDs, occupancy details and driver identity. The disabled arrival-details feature stays closed pending disclosure review.
- `POST /api/bookings` adds paired UUID fields `unit_id` and `connector_id` to the existing body. Omit both only for one unit with one connector. A partial or mismatched selection returns 422. A stale slot returns 409. Check ownership, current rate and availability again in the write transaction. Existing bookings and visit summaries keep their original amount.

The fixture reserves A at ₹60/hour before changing the rate to ₹85. At 11:00, B costs ₹85 for one hour. Neither connector on A is available until 12:00. Both booking participants still see ₹120.

### YAANIQ-303 · Implemented in the PostgreSQL assessment

The optional repository supports the booking request above. On `GET /api/market`, stations include `units[]` with `unit_id`, `buffer_minutes`, `unavailable` and `connectors[]`. Each connector has `connector_id`, `plug` and `kw`. A unit's unavailable flag indicates an overdue visit. A station is unavailable for this reason only if all units are overdue. Check the selected interval separately. Busy rows and participant bookings include the unit and connector identifiers. Approval, cancellation, visit and summary routes retain their booking ID paths.

SQLite keeps its existing implicit single unit and rejects explicit unit selections.

### YAANIQ-305–308 · Local discovery and inventory

- `GET /api/discovery` accepts optional `area` (0–7), `radius_km` (positive, up to 50), `plug`, `min_kw`, `max_price` (hourly INR), `day`, `start` and `hours` (1–4). Use a neighbourhood or a pair of public `lat` and `lon` values with radius. Never supply a home location. Start requires a date. An omitted start searches all eligible hours on the date.
- `GET /api/market` returns `area_points` in the same order as `areas`. Each item has numeric `lat` and `lon` for the public demo centre, including areas with no listings. The host editor submits only the `area` index for location. Search text, dropped pins and route origins stay in the browser.
- Each station on `GET /api/market` includes the same `public_point` object with numeric `lat` and `lon` as discovery. These are synthetic points shared by an entire neighbourhood.
- The envelope contains `items`, `checked_at`, `now` and `fictional`. An undated search returns null for `starts` and `available`. A dated search returns available units with matching start hours. Check `bookable` separately for public examples. SQLite IDs for implicit units and connectors are null. Distance is null without a radius.
- PostgreSQL owners use `PUT /api/stations/{id}/units` with a complete `units` array (1–16 entries). Each contains `buffer_minutes` (0, 15 or 30) and 1–8 `connectors` with `plug` and `kw`. Preserve existing UUIDs and omit IDs for additions. Live bookings restrict changes and historical references prevent deletion. Station creation also accepts this optional array alongside the original fields.
- The optional demo accepts only `{"entrance":"Demo gate A"}` or the B or C variants on owner `PUT /api/stations/{id}/arrival-details`. Only the assigned driver may read `GET /api/bookings/{id}/arrival-details` during an Active visit or a Confirmed reservation from 15 minutes before start until the exclusive end. Responses disable caching. The response contains `entrance`, `fictional: true` and `display_ms`, capped at 10,000 ms and shortened when the confirmed window is about to end. The client counts network time against that limit.
- Owner `DELETE /api/stations/{id}/arrival-details` takes no body and returns an empty object. Repeated removal succeeds. A move to another neighbourhood or archival removes the record in the same transaction. The three entrance routes default to disabled. The next driver read after revocation returns 403. Market responses supply only the action when eligible.
- Station creation and edits reject common address and contact patterns in public titles with 422. Unexpected location fields receive a generic validation response. Recognized unsafe titles in older listings and booking snapshots display as `Demo charger`. Linked alerts also mask matching booking titles. These checks cannot detect every identifying string.

## Phase 4 report contract — YAANIQ-401

Use the [fictional walkthrough](phase4_examples.json) and the [permissions matrix](#people-and-permissions). All operations require an active session. Private responses use no-store. Use the same UUID Idempotency-Key for an identical POST retry. A reused key with different input returns 409. Recheck access before replay.

| Route | Input and scope | Response |
| --- | --- | --- |
| POST /api/bookings/{key}/listing-reports | Booking driver only. One category from wrong_connector, inaccurate_hours or misleading_listing. No attachments or comments. | 200 with id, category, status and outcome. A retry or repeated open category returns the same reference. The booking stays unchanged. |
| GET /api/reports/{id} | Reporter only | 200 with the current receipt. Other accounts receive 404. The same receipt appears under reports on the reporter's private booking card. |
| GET /api/operations/cases | Support sees open and assigned cases. Reviewers see only their assigned work. Exclude the owner and booking driver in either role. | Oldest first. Only reference, listing ID, category, status, version and creation time. |
| GET /api/operations/cases/{id} | Same relationship and grant checks as the queue | Case fields, status history and allowed action. An assigned reviewer can inspect the current public listing details. Revoking a reviewer reopens pending reviews and allows support to reassign existing holds without releasing them. |
| POST /api/operations/cases/{id}/actions | Support assigns an eligible reviewer by account ID. The assigned reviewer can dismiss with insufficient_information or duplicate. Include the displayed version. | Open → In review → Closed. Reject stale versions with 409. A dismissal shows the reporter a public outcome without identifying staff. |

The visit report endpoint and response remain unchanged. Keep one case per visit report event, including older reports on upgrade. Never replay old alerts. The evidence permission is independent of report review.

### People and permissions

Host and driver remain activities of one account. Grant additional staff permissions through a trusted local provisioning command. Record grants and revocations. Registration, profile edits and the seeded system host cannot grant access.

| Person | Can see and do | Boundary to test |
| --- | --- | --- |
| Reporter | Submit an eligible report and see their own reference, status and public outcome | No evidence, internal notes or other reports |
| Listing owner | Submit fictional evidence, see their listing status and correction request, resubmit | Cannot see reporter identity through the case, clear a hold or approve a revision |
| Support | Triage a queue with case ID, category, age, listing reference and status. Escalate to a reviewer | No evidence, grant management, suspension or direct booking edits |
| Reviewer | Inspect assigned cases, dismiss, suspend or restore with a reason | No own listing or participant case. Separate permission required to inspect evidence |
| Evidence reviewer | Inspect assigned evidence, request changes or approve a matching revision | No unrestricted file browsing or automatic permission to suspend |

Check the current grant, assignment and relationship on **every** request, including retries. Exclude conflicted staff from case queues and actions. If nobody eligible is available, leave the case awaiting assignment. Credentials, arrival codes and private entrance data stay outside all staff responses. Clear private views on logout, expiry or permission loss.

### Holds and corrections — YAANIQ-405 and YAANIQ-406

Use the [fixture](phase4_examples.json) with the case version and listing revision returned by the server. Reuse the same UUID for an identical retry. The station's owner receives a private `holds` list in `GET /api/market` with each reference, reason, version, revision and edit/submission flags. No reporter identity is included.

| Route | Command | Result |
| --- | --- | --- |
| POST /api/operations/cases/{id}/actions | Assigned reviewer sends `suspend`, the supplied `suspend_reason`, `version` and `revision`. | Closes the report with outcome `suspended`. The staff queue shows Suspended until released. All pending requests on that listing are declined. Existing confirmed and active visits keep their terms. |
| POST /api/stations/{station}/holds/{id}/corrections | Owner sends `submit_correction`, `version` and `revision` after saving an edit. | Acknowledges submission. A newer edit invalidates that revision. The hold remains effective. |
| POST /api/operations/cases/{id}/actions | Assigned reviewer sends `restore`, `version`, `revision` and reason `corrected` after reviewing a submission or `mistaken_hold` for an erroneous decision. | Releases only this hold. Other holds, archive, owner pause and prior declines remain intact. |

Stale writes return 409. The market, public busy slots, discovery and new booking writes all enforce holds. A dismissal queues a reporter alert. Suspension and release queue separate owner and reporter alerts, deduplicated if the same account fills both roles. The existing visit and booking alerts keep their original event links.

### Fictional host evidence — YAANIQ-407

All routes use the existing HTTP-only session, no-store responses and server-side authorization. Supply a UUID `Idempotency-Key` on writes. Send JSON with the exact fields below. Server validation rejects extra properties and unsupported fixture values. Requests never accept file uploads or free text.

| Route | Access and behavior |
| --- | --- |
| GET /api/stations/{id}/reviews | Owner only. Returns the current revision, status and, when applicable, an opaque review ID, version, expiry and correction reason. |
| POST /api/stations/{id}/reviews | Owner supplies `revision`, `permission_record` (demo_permission or demo_incomplete) and `checklist` (type2, ccs2 or both). Only one live request per listing. A new request after correction receives a new ID. |
| DELETE /api/reviews/{id}/evidence | Owner withdrawal clears the selection and removes any label. Repeating withdrawal is safe. |
| GET /api/operations/reviews | Support sees unassigned submissions. Evidence reviewers see their own active assignments. Owners and drivers with a booking for that listing are excluded. |
| POST /api/operations/reviews/{id}/actions | Support sends action `assign`, reviewer account number `reviewer` and current `version`. The assigned evidence reviewer sends `approve` or `request_changes` with the displayed version. A change request requires reason `check_permission`, `check_connectors` or `check_listing`. |
| GET /api/operations/reviews/{id}/evidence | Only the assigned evidence reviewer. Returns the fictional selections, installed connector types, match result, version and remaining lifetime. Each successful read creates an audit event. |

Approval requires a prior inspection, a complete permission fixture and exact agreement with the current listing's connector types. Revocation returns pending work to Submitted. Stale versions and conflicting writes return 409. Host alerts contain the listing number and outcome only. Public station and discovery records expose just a boolean `reviewed` for this feature.

## Phase 5 local HTTPS

The [staging command](PILOT.md#try-the-browser-rehearsal) serves HTTPS on 127.0.0.1. It disables proxy header processing and access logs. It requires an exact same-origin Origin header for writes. Staging uses the separate `__Host-yaaniq_stage` cookie with Secure, HttpOnly, SameSite Strict and path /. The market response adds `staging: true` only in this mode. The browser uses that flag for the guide and local map. Server access checks operate independently of the flag.

`GET /readyz` returns `ready`, `requests` and `server_errors`. It returns 200 when the database opens at the expected version, no undelivered alert has exhausted retries and the current worker has completed a successful cycle within ten seconds. Otherwise it returns 503. Counters are process-local and exclude the probe itself and requests rejected by the initial host, scheme or origin checks. No request or participant details are returned. The endpoint exists only in the rehearsal.

## Station photos

The optional `photo` field accepts a base64-encoded still JPEG, PNG or WebP without a data URL prefix. The decoded limit is 5 MiB and 20 million pixels. The server saves a metadata-free JPEG up to 1440 pixels per side. Omit the field on PATCH to keep the current photo, or send null to remove it. On `GET /api/market`, a non-null `photo_revision` identifies an attached photo. Fetch its bytes from the station photo route. Display photos are separate from private review evidence.
