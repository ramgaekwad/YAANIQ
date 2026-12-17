# Database design

[Application source](../backend/market.py) · [Lifecycle](SOFTWARE_REQUIREMENTS.md#booking-lifecycle) · [Tests](TESTING_STRATEGY.md)

## Phase 1 — SQLite today

The local database is `market.sqlite3`. Startup creates tables and inserts missing fixtures. Each station represents one reservable resource. Use fictional data.

| Table | Stored fields | Purpose |
| --- | --- | --- |
| users | id, name, salt, digest | Account identity and password verification |
| sessions | token, uid, expires | SHA-256 token digest, user and absolute Unix expiry. Valid only while server time is below expiry |
| stations | id, owner, title, area, plug, kw, price, kind, opens, closes, enabled, instant, buffer_minutes, archived | One listing with daily hours, area index and integer INR per hour |
| bookings | id, driver, station, day, start, end, amount, status, snap_title, snap_area, snap_plug, snap_kw, snap_price | Reservation with original terms and whole-INR estimate |
| station_schedules | station_id, weekday, opens, closes, closed, overridden | Weekly hours and inheritance |
| station_blackouts | station_id, day | Dates unavailable for booking |
| notifications | id, user_id, booking_id, message, created_at, read_at | Per-account inbox |

The server sets `amount = price × hours`. It remains the original quote even if the parties agree otherwise privately. Never interpret this field as money received or owed. Keep UPI handles, financial credentials, transfer IDs, screenshots and payment states out of the product schema.

### Overlap rule

A write starts with `BEGIN IMMEDIATE`. The server checks the same station across neighbouring IST dates. Hour 24 is midnight the next day. Compare half-open intervals with the station buffer added once to each end. Exact adjacency is allowed with zero buffer. An accepted request declines overlapping requests in the same transaction. A partial unique index guards duplicate live requests by the same driver, station, day and start. It cannot prevent all overlaps on its own.

## Phase 2 — Proposed additions

| Record | Planned contents | Invariant |
| --- | --- | --- |
| booking_events | booking, prior state, next state, actor, timestamp | Keep transitions auditable and exclude secrets |
| checkin_codes | booking, digest, expiry, attempts, consumed time | One live code per booking |
| charging_sessions | unique booking, started time, ended time, optional kWh and source | One visit per booking. Unmeasured energy remains null. |

Keep login sessions separate from charging sessions. Derive a visit summary from the booking and charging session. Store new timestamps in UTC and display IST. Preserve existing INR units unless a reviewed migration explicitly converts them.

## Phase 3 — Proposed PostgreSQL and PostGIS migration

1. Back up SQLite and rehearse restoration. Record row counts, booking statuses and sample price estimates.
2. Map each station to a station, a charging unit (EVSE) and a connector. Preserve links to host and driver. Add optional vehicle profiles, opening windows and schedule exceptions.
3. Convert local day and hour pairs to timezone-aware intervals. Treat end hour 24 as midnight on the following date. Preserve historical quotes and map status casing explicitly.
4. Store exact geography separately from public neighbourhoods. Add spatial and ownership indexes. Give each independently reservable unit its own calendar.
5. Replay conflict tests, check counts and quotes, and rehearse rollback before switching databases.

### Future database constraint

The example assumes non-null UUID unit IDs, timezone-aware timestamps and lowercase statuses after migration. It is not a SQLite migration.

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

Lock the unit when confirming or starting. Check an earlier session has ended before permitting a new start. Translate interval conflicts to HTTP 409.

## Phases 4–5 — Governance

Plan separate listing reviews, participant reports, notifications and audit records. Document retention, deletion, role access and backup handling before collecting personal information for a pilot.
