# Database design

Proposed PostgreSQL and PostGIS schema. No migrations have been applied. See [booking rules](API_CONTRACTS.md) and [concurrency tests](TESTING_STRATEGY.md).

## Tables

Use UUID primary keys, timezone-aware timestamps and explicit foreign keys. Quantities use decimal units and money uses integer paise.

| Table | Fields and constraints |
| --- | --- |
| users | Unique auth subject, display name, account state. A user can own vehicles and stations. |
| vehicles | Owner, model, optional chemistry and capacity, compatible connector types. |
| stations | Source, external reference, private host if applicable, precise geography point, coarse display point, publication state, availability expiry. Unique source and external reference for imports. |
| evses | Station, unit label, operational state, hourly rate in paise for private units. One reservable charging unit per row. |
| connectors | EVSE, connector type, maximum kW. Unique connector label within unit. |
| availability_windows | EVSE, start and end. Use explicit intervals for the first release. |
| bookings | Driver, vehicle, EVSE, selected connector, start, end, status, quoted paise, currency and request key. Unique driver and request key. |
| sessions | Unique booking, started at, ended at, optional kWh, measurement source, simulated amount. |
| checkin_codes | Booking, code digest, expiry, attempts, consumed at. At most one live code per booking. |
| telemetry | Vehicle, observation time, source, optional measurements with units and unique source event ID per vehicle. |
| predictions | Vehicle, telemetry reference, model version, schema version, result status, nullable SoH, reason and creation time. |
| outbox | Unique event ID, aggregate ID, event type, payload, attempts and processed time. |
| payment_events | Later sandbox phase. Unique provider event ID, booking, amount, currency and state. |

## Preventing double bookings

Two connectors sharing one EVSE share one reservation calendar. Validate that the selected connector belongs to the booked EVSE using a composite foreign key. Use a GiST index on exact station geography for radius queries. Index vehicle history by vehicle and observation time.

Proposed migration fragment for a disposable integration database, assuming UUID EVSE IDs and non-null timestamps and status.

```sql
CREATE EXTENSION IF NOT EXISTS btree_gist;
ALTER TABLE bookings
  ADD CONSTRAINT valid_interval CHECK (ends_at > starts_at),
  ADD CONSTRAINT no_overlapping_reservations
  EXCLUDE USING gist (
    evse_id WITH =,
    tstzrange(starts_at, ends_at, '[)') WITH &&
  ) WHERE (status IN ('confirmed', 'active'));
CREATE UNIQUE INDEX one_active_session_per_unit
  ON bookings (evse_id) WHERE status = 'active';
```

Lock the EVSE row before accepting or starting a booking. Recheck host status, schedule, ownership and competing bookings. Reject a start while another session is still active, even after its booked end. Map a conflicting reservation to HTTP 409. Commit the transition and outbox event together.

## Data handling

Keep precise coordinates separate from public responses. Restrict history to participants and telemetry to the vehicle owner. Use fictional fixtures for development. Decide deletion periods and export rules before any real data collection. Preserve price snapshots when a host changes rates.
