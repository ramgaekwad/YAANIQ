# API contracts

[Architecture](SYSTEM_ARCHITECTURE.md) · [Booking rules](SOFTWARE_REQUIREMENTS.md) · [Database](DATABASE_DESIGN.md)

## Phase 1 — Marketplace on port 8010

[Live schema when running](http://127.0.0.1:8010/docs) · [Source](../backend/market.py)

Use JSON and the same browser session. Registration and login set the HttpOnly `vg` cookie for 24 hours. Browsing is public. Listing changes and reservations require the cookie. The battery API token has no role here.

| Method and path | Input | Success |
| --- | --- | --- |
| POST /api/account/register | name, password | 200 with user id and session cookie |
| POST /api/account/login | name, password | 200 with user id and session cookie |
| POST /api/logout | No body required | 200 and session revoked |
| GET /api/market | No parameters | 200 with user, areas, now, stations, bookings and busy slots |
| POST /api/stations | title, area, plug, kw, price, opens, closes | 201 with listing id |
| POST /api/stations/{id}/pause or /resume | Owner only | 200 |
| POST /api/bookings | station, day, start, hours | 201 with id and Requested or Confirmed status |
| POST /api/bookings/{id}/accept or /decline | Host only | 200 with new status |
| POST /api/bookings/{id}/cancel | Driver or host | 200 with Cancelled status |

### Request sequence

1. Register the host. Use a 3–24 character username with letters, digits, underscore or hyphen and an 8–128 character test password.
2. Read `GET /api/market`. The station's area is a zero-based index into `areas`. Publish with `{"title":"Demo Court","area":0,"plug":"Type 2","kw":7.4,"price":60,"opens":7,"closes":22}`. Connector choices are Type 2 and CCS2.
3. In the driver's separate session, use the returned station ID and a valid future IST date. Example body shape for a booking is `{"station":9,"day":"YYYY-MM-DD","start":10,"hours":2}`. Replace both example values. Never submit a price with the request.
4. The host accepts using the **booking** ID. Refresh the market for each participant. The example amount is 120 whole rupees. The driver sees the reservation under My bookings.

Public station rows cannot be booked even if their owner is null. The client filters station data locally. The public busy list contains confirmed station intervals without driver details. Changes from another account require refresh.

### Failure handling

| HTTP | Meaning | Client action |
| --- | --- | --- |
| 401 | Invalid credentials or missing session | Ask the user to sign in |
| 403 | Forbidden booking or access | Do not retry as another participant |
| 404 | Unknown booking or inaccessible listing | Refresh the list |
| 409 | Conflict, invalid time, duplicate or stale state | Reload availability before choosing a new action |
| 422 | Invalid fields or opening hours | Correct the request |

Marketplace errors use FastAPI's `detail` field. Successful bookings never depend on an external payment response. There are no payment endpoints or financial status fields. The value of `amount` is a quote only.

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
