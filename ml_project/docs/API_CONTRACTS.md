# Battery research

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
