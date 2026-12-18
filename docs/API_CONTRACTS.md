# API contracts

[Architecture](SYSTEM_ARCHITECTURE.md) · [Booking rules](SOFTWARE_REQUIREMENTS.md) · [Database](DATABASE_DESIGN.md)

## Phase 1 — Marketplace on port 8010

[Live schema when running](http://127.0.0.1:8010/docs) · [Source](../backend/market.py)

Use JSON and the same browser session. Registration and login set the HttpOnly `yaaniq_session` cookie for 24 hours. The server checks the same injected clock at issuance and validation. Expiry is absolute. At exactly 24 hours the token no longer grants access, even if a client resends it. Logout revokes only the presented session. Browsing is public. An expired or missing cookie yields an anonymous market with empty bookings and notifications. Protected endpoints return 401 for otherwise valid requests. Listing changes and reservations require the cookie. The battery API token has no role here.

| Method and path | Input | Success |
| --- | --- | --- |
| POST /api/account/register | name, password | 200 with user id and session cookie |
| POST /api/account/login | name, password | 200 with user id and session cookie |
| POST /api/logout | No body required | 200 and session revoked |
| GET /api/market | No parameters | 200 with user, areas, now, stations (with schedule, blackouts, buffer_minutes), bookings, busy slots, notifications |
| POST /api/stations | title, area, plug, kw, price, opens, closes, optional buffer_minutes | 201 with listing id |
| PATCH /api/stations/{id} | Owner only; optional title, area, plug, kw, price, opens, closes, buffer_minutes, reset_schedule | 200 (existing quotes stay frozen; 409 if live bookings incompatible) |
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

See the [state matrix](PHASE_2_IMPLEMENTATION_PLAN.md#booking-contract-and-permissions). Verified start, host completion and operator interruption are internal transaction functions only. No HTTP caller can supply verification, override state or read audit tables. No code issuance, visit UI or support login ships with these tickets.

### Booking lifecycle

| Current state | Allowed changes |
| --- | --- |
| Requested | Before start the host can accept or decline and either participant can cancel. Pause or displacement declines the request. At start the system expires it. |
| Confirmed | Either participant can cancel before start. During the slot only a blocked driver can cancel. A verified host start enters Active. At the exclusive end an unused booking expires. |
| Active | Host completion enters Completed. An audited operator interruption enters Interrupted. Passing the scheduled end keeps the visit active and blocks another start. |
| Declined, Cancelled, Expired, Completed, Interrupted | No outgoing changes. A successful retry can replay the recorded result without another transition. |

Start, completion and interruption are internal operations in this release. The public action route accepts only accept, decline and cancel. An HTTP rejection after reconciliation discards command writes while preserving due transitions and alerts. An unexpected database failure rolls back the entire transaction. Refresh the market after a conflict to obtain current state.

## Phase 2 — Proposed visit endpoints

These paths are design proposals. They do not exist yet.

| Method and path | Actor and result |
| --- | --- |
| POST /api/bookings/{id}/code | Confirmed driver receives a short-lived check-in code |
| POST /api/bookings/{id}/start | Host redeems the code once and receives an active session ID |
| POST /api/bookings/{id}/complete | Host ends the visit. Retries return the same summary |
| GET /api/bookings/{id}/summary | Participant reads booking ID, scheduled and actual times, optional measured energy and original estimate |

Check deadlines on the server. Reject unauthorized access and stale transitions. Never include arrival codes in logs. Phases 3–5 will need separate contracts for map queries and administrative review before implementation.

## Battery research

Paused service on port 8000. The first fenced JSON example below is also the [battery test fixture](../tests/test_battery.py). Keep it synchronized with the OpenAPI example. Send `Authorization: Bearer <token>` to `POST /api/v1/battery/predict`. Public `GET /health` reports readiness.

Authenticated, stateless calculation. Send a JSON object. Field names mirror the primary training data so a valid row can be passed directly to the feature transformer.

```json
{
  "Car_Model": "BYD Atto 3",
  "Battery_Type": "LFP",
  "Battery_Capacity_kWh": 60.0,
  "Vehicle_Age_Months": 36,
  "Total_Charging_Cycles": 450,
  "Avg_Temperature_C": 24.0,
  "Fast_Charge_Ratio": 0.35,
  "Avg_Discharge_Rate_C": 1.4,
  "Driving_Style": "Moderate",
  "Internal_Resistance_Ohm": 0.0335
}
```

Require a nonempty model. Allow other fields to be omitted or null. Validate supplied values before checking support. Age and cycles are nonnegative integers. Capacity, resistance and discharge rate are positive finite numbers. Temperature is finite. Ratio is in [0,1]. Style is Conservative, Moderate or Aggressive. Reject unknown keys including target, status and ID. Check vehicle combinations against the [coverage table](ML_AUDIT.md).

Resistance must be below 1 ohm because the legacy transformer treats larger values as milliohms. Example HTTP 200 for the local rebuild. The saved model uses version `soh-v1`.

```json
{
  "status": "estimated",
  "soh_pct": 94.91703033447266,
  "model_version": "soh-v1-rebuilt",
  "reason": null,
  "missing_fields": [],
  "warnings": ["prototype_estimate"]
}
```

Omitting resistance from that request returns HTTP 200 with the following body.

```json
{
  "status": "unavailable",
  "soh_pct": null,
  "model_version": "soh-v1-rebuilt",
  "reason": "missing_telemetry",
  "missing_fields": ["Internal_Resistance_Ohm"],
  "warnings": []
}
```

An unknown model or incompatible known profile takes precedence over missing inputs. Return the unavailable shape with reason `unsupported_profile` and an empty missing list. Reject predictions outside 0–100 or non-finite output with 503. Never substitute an estimated resistance silently.
