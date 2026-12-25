# Database design

[Application source](../backend/market.py) · [Lifecycle](API_CONTRACTS.md#booking-lifecycle) · [Tests](TESTING_STRATEGY.md)

## SQLite schema version 7

The local database is `market.sqlite3`. First startup applies the baseline and visit migrations. Subsequent starts verify the schema and reconcile due bookings. Each station represents one reservable resource. Use fictional data.

| Table | Stored fields | Purpose |
| --- | --- | --- |
| users | id, name, salt, digest, is_system | Account identity and password verification |
| sessions | token, uid, expires | SHA-256 token digest, user and absolute Unix expiry. Valid only while server time is below expiry |
| stations | id, owner, title, area, plug, kw, price, kind, opens, closes, enabled, instant, buffer_minutes, archived | One listing with daily hours, area index and integer INR per hour |
| bookings | id, driver, station, day, start_hour, end_hour, amount, status, snap_title, snap_area, snap_plug, snap_kw, snap_price | Reservation with original terms and whole-INR estimate |
| station_schedules | station_id, weekday, opens, closes, closed, overridden | Weekly hours and inheritance |
| station_blackouts | station_id, day | Dates unavailable for booking |
| notifications | id, user_id, booking_id, message, created_at, read_at, event_id | Per-account inbox |

The server sets `amount = price × hours`. It remains the original quote even if the parties agree otherwise privately. Never interpret this field as money received or owed. Keep UPI handles, financial credentials, transfer IDs, screenshots and payment states out of the product schema.

### Overlap rule

A write starts with `BEGIN IMMEDIATE`. The server checks the same station across neighbouring IST dates. Hour 24 is midnight the next day. Compare half-open intervals with the station buffer added once to each end. Exact adjacency is allowed with zero buffer. An accepted request declines overlapping requests in the same transaction. A partial unique index guards duplicate live requests by the same driver, station, day and start. It cannot prevent all overlaps on its own.

## YAANIQ-201 and YAANIQ-202 — lifecycle storage

| Relation | Constraint and use |
| --- | --- |
| booking_events | Append-only ID, booking, kind, previous and next status, actor type, user or operator, case, reason, UTC microseconds and unique deduplication key. Baseline records only the state observed at upgrade. Overdue and blocked notices have no state edge. |
| charging_sessions | Unique booking with matching station, one open row per station, no overlapping visits, immutable start and one end at or after start. Completed or Interrupted outcome, with reason required for interruption. |
| session_history | Immutable ordered links between a session and its start, overdue and closure events. Composite keys require the same booking. Join events for timestamps. |
| notifications | Legacy event links remain null. New deliveries are unique per event and recipient. Existing read flags remain intact. |
| operation_receipts | Account, operation and UUID identify a successful booking command. Store normalized input or target, booking ID and result status to answer retries. |
| arrival_codes | Versioned digests, expiry, failed attempts, consumption and revocation. Only one live code per booking. |
| visit_receipts | Retry records for visit commands. Plaintext codes are excluded. |

Login sessions remain separate. Session times use UTC integer microseconds. Existing inbox timestamps retain their ISO format. The [visit API](API_CONTRACTS.md#phase-2-visit-contract) supports check-in and completion. Operator interruption remains internal. No energy is measured.

A writer takes the SQLite lock before reading the injected clock. Startup and lifecycle requests reconcile expiry and overdue alerts. A savepoint isolates the command, so HTTP rejection rolls back only its effects. Unexpected exceptions roll back the whole transaction. Approval, competing declines, events, receipts and inbox writes commit together. SQLite triggers enforce the state graph, require matching events and visits, freeze booking terms and reject history updates and deletes. Use repository connections with foreign keys and recursive triggers enabled. The audit log assumes trusted filesystem access.

### Upgrade and recovery

1. Stop other workers before upgrading. Keep the database and adjacent backups private. The [runner](../backend/app/repo/migrations.py) reads PRAGMA user_version under BEGIN IMMEDIATE. Unsupported versions, failed integrity checks and unsupported booking states stop startup.
2. For existing recognized older databases, the SQLite backup API creates a restricted sibling file named like `market.sqlite3.<timestamp>.<random>.bak`. A temporary in-memory restore must pass integrity and foreign key checks and match the source SQL dump. Keep the backup until the upgrade has been verified.
3. Version zero runs the additive baseline repairs, including the legacy system-account collision safeguard. Version one proceeds directly to [0002](../backend/app/repo/0002_visits.sql). SQLite renames both hour columns in place, preserving foreign keys, IDs, frozen estimates and snapshot values. Each prior booking receives one baseline event without synthetic visit times or new alerts.
4. [Version three](../backend/app/repo/0003_integrity.sql) adds guards in place. An existing version two database skips the baseline and visit migrations. Confirmed and Active reservations on one station and IST day must have disjoint scheduled intervals. Adjacent hours are legal. The service also checks cross-day buffers, actual release time and overdue occupancy. New events must match their source state and participant identity. Notification inserts must match the linked event's booking.
5. [Version four](../backend/app/repo/0004_arrivals.sql) adds arrival codes and visit receipts. All pending steps run in one transaction. An existing reservation collision aborts the upgrade for manual review, preserving both bookings. Failure rolls back schema, data and version together. [Version five](#phase-4-report-storage) adds staff grants and reports. Version six adds independent holds and inbox delivery. [Version seven](#fictional-listing-review-data) adds evidence review. Restarting at version seven validates the required objects and skips seeding and backfill. Startup reconciles overdue bookings separately after a successful migration.
6. For recovery, stop writers, preserve the failed database and any WAL/SHM files, and follow the [snapshot restore procedure](#recover-a-demo-snapshot) on a clean path with compatible application code. Run PRAGMA integrity_check and foreign_key_check, compare IDs, counts, quotes and inbox flags and rehearse startup on a copy. Reconcile any post-upgrade writes before switching. Never point Phase 1 SQL at version two or later.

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

## Phase 4 report storage

[Schema v6](../backend/app/repo/0006_cases.sql) extends the [v5 reporting tables](../backend/app/repo/0005_cases.sql) on both stores. SQLite widens the earlier constraints by copying the existing records into new tables inside the backup-protected transaction. The upgrade preserves case references, grants, receipts and history.

| Table | Guarantee |
| --- | --- |
| staff_grants | Support and reviewer grants are separate from ordinary account membership. The local provisioning command records changes. |
| report_cases | At most one unresolved report per reporter, booking and category. A visit report links to its original booking event. Concurrent decisions check the case version. |
| moderation_events | Append-only grant and case history. Each case version has at most one event. Local provisioning records the affected account and role. No operator login is implied by a CLI action. |
| moderation_receipts | A submitted UUID is bound to an account and intent. Replay returns the current state of the original case after checking access again. |
| listing_revisions | Editing a listing, its schedule or its units advances the revision. A reviewer checks the revision again when acting. |
| listing_holds | A separate row per suspended case records the station, reason, original and submitted revisions and release time. An active row prevents new reservations regardless of owner pause state. |
| moderation_deliveries | Each moderation event, account and channel has one delivery. The inbox insert and its notification ID commit together. |

The [backfill](../backend/app/repo/backfill_reports.sql) creates one case per historical visit report without replaying alerts. The [trial importer](../backend/app/repo/postgres/import_v4.py) accepts validated v4 through v7 snapshots. It preserves existing moderation data or runs the backfill on v4 data, then installs [PostgreSQL audit protection](../backend/app/repo/postgres/0005_cases.sql). Recreate disposable older trials from their source. SQLite remains the default.

The [inbox worker](../backend/app/repo/deliveries.py) checks for pending work every two seconds. It retries failed transactions after 1, 2, 4 and 8 seconds. The fifth failure requires [manual requeue](../README.md#try-the-phase-4-report-queue). A pending decision blocks later decisions for the same case and recipient so older outcomes cannot overtake newer ones. Other recipients and cases continue independently.

Before rolling back across v6, stop writers, preserve the current database and reconcile holds and undelivered decisions. An earlier server cannot enforce those holds. Never serve an older snapshot that would republish a suspended listing.

## Fictional listing review data

[Schema v7](../backend/app/repo/0007_reviews.sql) preserves all existing listings and starts them unreviewed. Support assigns a request using an opaque ID. The independent `evidence_reviewer` permission never grants the ability to suspend a listing. Only submitted fixture choices are stored.

| Table | Retention and purpose |
| --- | --- |
| evidence_grants | Dedicated evidence access. Revocation requeues unfinished assignments and clears prior inspection. |
| listing_reviews | Owner, station, revision, version, decision status and limited reason codes. A partial unique index enforces one live review per station. |
| review_evidence | Permission and connector fixture selections. Delete on withdrawal, requested changes, expiry, revision change, archive or recovery. |
| review_events | Append-only inspection, assignment, decision and removal history. Database triggers reject changes and deletion. Events omit the submitted selections. |
| review_receipts | Per-account UUID and operation for safe retries. Payload values are excluded. |

The testable default lifetime is 86,400 seconds from submission. Set `review_lifetime` on the application factory to a shorter positive number of seconds for tests. Badge reads and reviewer access check the deadline against the server clock. The background worker checks for expiry every two seconds. Startup and owner status checks also clean up expired payloads. Browser views can briefly show earlier state until refresh. Approval has no effect on an existing suspension.

## Recover a demo snapshot

An older backup cannot show which submissions were withdrawn afterward. For a current v7 SQLite backup, use the [recovery command](../backend/app/restore_reviews.py) before serving a restored copy. The destination must be new. Replace the example paths with private local paths outside source control.

```sh
.venv/bin/python -m backend.app.restore_reviews /private/path/snapshot.sqlite3 /private/path/recovered.sqlite3
```

The command validates the snapshot, clears all evidence, invalidates live reviews and records the cleanup in a separate restored database. Existing source files are unchanged. The PostgreSQL trial likewise excludes evidence from import and invalidates live reviews. New submissions are required to earn labels again.

For the [Phase 5 rehearsal](PHASE_5_RUNBOOK.md#recovery-of-an-isolated-backup), pass `--reset-access` to the same command. The recovered file also has no sessions, no live arrival codes and no staff grants. Revocations use the usual audit and assignment rules. Listing holds remain in force. Passwords and account records survive. The default restore behavior remains available for the Phase 4 exercise.

Keep recovery copies isolated until post-backup staff grants, sessions, holds, bookings and alert deliveries are reconciled. Raw backups can contain expired or withdrawn selections. Do not start the app against an unsanitized backup. A demo recovery does not set a production backup retention policy.

## Phases 4–5 — Governance

Only fictional fixtures are supported. Agree on retention, deletion, role access and backup handling before collecting personal information for a pilot.

## Phase 3 assessment — YAANIQ-301 and 302

The isolated target uses a station → unit → connector hierarchy. Keep integer station and booking IDs. Use stable UUIDs for units and connectors, with composite foreign keys enforcing that a selection belongs to its parent. Copy station schedules, rate and host membership at station scope. Move turnaround and mutual exclusion to the unit. Keep snapshots independent of subsequent rate edits.

The first importer targets a disposable assessment database only. Mint deterministic UUIDs for the single legacy unit and connector on each SQLite v4–v7 station. Retain the legacy status spelling during import and derive timezone-aware half-open intervals from IST day and hours. The earlier lowercase example requires an explicit mapping before use. No precise locations can be inferred from the SQLite area index. Keep public geography nullable until neighbourhood data has been reviewed.

[Shared fixture](phase3_examples.json) station 301 has two independent units. T11 must reject a booking through a second connector on occupied A while allowing the same interval on B. T09 checks matching available unit IDs. T10 checks that only neighbourhood-level fields reach the public response. See the [implementation plan](PHASE_3_IMPLEMENTATION_PLAN.md) for the disclosure and cutover gates.

### YAANIQ-303 · Optional PostgreSQL runtime

[prepare_trial](../backend/app/repo/postgres/runtime.py) imports a read-only v4–v7 snapshot into a new `trial_*` schema and applies [runtime migration 0002](../backend/app/repo/postgres/0002_runtime.sql) before committing. It returns a repository for `create_market_app(repo=repo)`. The default application still uses SQLite. The test setup uses a temporary database per Compose service and a separate schema per test.

- PostgreSQL keeps canonical booking instants. The calendar view projects IST days and hours, including hour 24. Identity sequences start after imported IDs. The default form creates a unit and connector with the listing. The legacy form cannot modify connector specs on a multi-connector site.
- Booking and visit commands lock the selected unit before sampling the server clock. Commands for an existing booking also serialize participant limits. Station edits lock the site's units in UUID order. Whole-market reconciliation limits its unit locks to those with Requested, Confirmed or Active bookings. Discovery uses a separate read-only snapshot.
- Reconcile expiry and overdue visits for the locked units, then run the command in a savepoint. Rejected HTTP commands preserve reconciliation. The exclusion constraint and unique open-session index provide a second check against conflicting writes.
- The PostgreSQL runtime remains an assessment store. SQLite remains authoritative until the cutover decision.

### YAANIQ-305–307 · Trial schema v3

Fresh runtime imports apply [0003_discovery.sql](../backend/app/repo/postgres/0003_discovery.sql). After loading stations, the importer seeds eight synthetic neighbourhood points and backfills station geography. A trigger derives each public geography from its area on insert and on location changes. Radius queries use PostGIS geography in metres. The separate arrival_details table accepts only three fictional gate labels. The local trial creates a new schema per launch. There is no in-place production migration or write to the SQLite source.

### Trial schema v4 · Booking and history integrity

The [fourth PostgreSQL migration](../backend/app/repo/postgres/0004_integrity.sql) runs within the import transaction after the trial geography has been populated. The importer checks the source SQLite schema before reading it. PostgreSQL validates slot boundaries, visit outcomes, event links and code limits, and rejects a mismatch between a booking and its imported visit.

New bookings can enter Requested or Confirmed. The database checks subsequent status changes against the allowed transitions, requires a matching event and verifies the actor's relationship to the booking. It rejects changes to the quoted terms and selected unit or connector. Audit events and session history are append-only. Visits require a confirmed booking and cannot overlap on the same unit. A visit may close once. The booking and visit must agree at commit, so an incomplete start or closure rolls back.

The application still enforces participant authorization, code verification, schedule exceptions and turnaround buffers. Keep database write access restricted. The trial checks do not authorize production cutover or prove protection against a database administrator.

### Discovery under concurrent writes

The PostgreSQL discovery endpoint uses one read-only repeatable-read transaction. It fetches matching stations with weekday overrides and blackouts, then batches connectors and, for dated searches, occupied intervals. It ignores elapsed unused confirmations and preserves overdue active visits and late closures. Search does not write expiry events. Reconciliation still occurs on market and booking operations. A reservation rechecks the slot after acquiring the relevant write lock. The SQLite demo retains its existing expiry transaction.
