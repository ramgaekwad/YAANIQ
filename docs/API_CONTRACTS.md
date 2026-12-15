# API contracts

Implemented locally under `/api/v1` for battery prediction only. Send `Authorization: Bearer <token>`. The separate public `GET /health` returns model_ready and model_version. Search, booking and simulation remain proposals.

## POST /battery/predict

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

## Search and booking interfaces

| Method and route | Required input | Success |
| --- | --- | --- |
| POST /vehicles | Model, connector types | 201 vehicle ID |
| POST /stations | Host location, units, connectors, hourly rates and windows | 201 private station ID |
| PATCH /stations/{id} | Publication state or refreshed availability | 200 updated state and expiry |
| POST /chargers/recommend | Owned vehicle ID, latitude, longitude, radius in metres, starts_at, ends_at | 200 ordered items with station, EVSE, connector IDs, coarse location, distance band, quote, bookable flag and reasons |
| POST /bookings | Vehicle, EVSE and connector IDs, starts_at, ends_at | 201 requested booking and quote |
| GET /bookings/{id} | Participant session | 200 current status, quote and authorized details |
| POST /bookings/{id}/accept | Host session | 200 confirmed |
| POST /bookings/{id}/cancel | Participant session | 200 cancelled |
| POST /bookings/{id}/code | Confirmed driver session | 200 temporary code visible to driver |
| POST /bookings/{id}/start | Host session and driver code | 200 active session ID |
| POST /bookings/{id}/complete | Host session, optional simulated kWh | 200 completed receipt |
| GET /sessions | Signed-in participant | 200 paginated history |

Use ISO 8601 timestamps with offsets. Example recommendation request follows.

```json
{
  "vehicle_id": "00000000-0000-4000-8000-000000000001",
  "lat": 18.52,
  "lon": 73.85,
  "radius_m": 3000,
  "starts_at": "2027-01-10T10:00:00+05:30",
  "ends_at": "2027-01-10T11:00:00+05:30"
}
```

Order by distance band, freshest availability, then EVSE ID. Return an empty list when nothing matches. For the demo, quote the booked duration at the listed hourly rate, rounding once to the nearest paise, half up. Simulated receipt equals accepted quote. Require a new request if the rate changes before acceptance.

## State and error rules

- Allow requested → confirmed → active → completed. Host may decline a request via `POST /bookings/{id}/decline`. Either participant may cancel requested or confirmed bookings. Expire unaccepted requests at their start and unused confirmations at their end.
- Require an `Idempotency-Key` on booking writes. Scope it to actor and operation. Replay identical requests with the original result. Reject key reuse with a different body. Expired or consumed codes stay invalid.
- Return 401 for missing authentication, 403 for disallowed roles, 404 for inaccessible private records, 409 for conflicts, 422 for invalid inputs, 429 for throttling and 503 for unavailable inference.
- Use a stable error body such as `{"error":{"code":"slot_taken","message":"Choose another time.","request_id":"demo-17"}}`.

## Later scenario endpoint

`POST /battery/simulate` accepts a complete baseline and changes to temperature or fast-charge ratio. Apply the same validation and model version twice. Return both estimates and their difference in percentage points. Label the result as a model comparison. Omit lifespan gains and causal claims.
