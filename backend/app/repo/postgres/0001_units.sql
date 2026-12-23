-- Assessment schema. Apply inside a fresh, transaction-local search path.
CREATE EXTENSION IF NOT EXISTS btree_gist WITH SCHEMA public;
CREATE TABLE schema_version(version integer PRIMARY KEY);
INSERT INTO schema_version VALUES (1);
CREATE TABLE users(
 id bigint PRIMARY KEY, name text, salt bytea, digest bytea, is_system int NOT NULL
);
CREATE UNIQUE INDEX unique_username ON users(lower(name));
CREATE TABLE sessions(token text PRIMARY KEY, uid bigint REFERENCES users, expires double precision);
CREATE TABLE stations(
 id bigint PRIMARY KEY, owner bigint REFERENCES users, title text, area int,
 price int CHECK(price>0), kind text, opens int, closes int, enabled int, instant int,
 archived int, public_point geography(Point,4326)
);
CREATE INDEX public_locations ON stations USING gist(public_point);
CREATE TABLE station_schedules(
 station_id bigint REFERENCES stations, weekday int, opens int, closes int,
 closed int, overridden int, PRIMARY KEY(station_id,weekday)
);
CREATE TABLE station_blackouts(
 station_id bigint REFERENCES stations, day date, PRIMARY KEY(station_id,day)
);
CREATE TABLE units(
 unit_id uuid PRIMARY KEY, station bigint NOT NULL REFERENCES stations,
 buffer_minutes int NOT NULL CHECK(buffer_minutes IN (0,15,30)), UNIQUE(station,unit_id)
);
CREATE TABLE connectors(
 connector_id uuid PRIMARY KEY, unit_id uuid NOT NULL REFERENCES units,
 plug text NOT NULL, kw double precision NOT NULL CHECK(kw>0), UNIQUE(unit_id,connector_id)
);
CREATE TABLE bookings(
 id bigint PRIMARY KEY, driver bigint REFERENCES users, station bigint NOT NULL,
 unit_id uuid NOT NULL, connector_id uuid NOT NULL, starts_at timestamptz NOT NULL,
 ends_at timestamptz NOT NULL, amount int NOT NULL, status text NOT NULL,
 snap_title text, snap_area int, snap_plug text, snap_kw double precision, snap_price int,
 CHECK(status IN ('Requested','Confirmed','Active','Completed','Interrupted','Expired','Cancelled','Declined')),
 CHECK(ends_at>starts_at), UNIQUE(id,station,unit_id),
 FOREIGN KEY(station,unit_id) REFERENCES units(station,unit_id),
 FOREIGN KEY(unit_id,connector_id) REFERENCES connectors(unit_id,connector_id),
 EXCLUDE USING gist(unit_id WITH =, tstzrange(starts_at,ends_at,'[)') WITH &&)
 WHERE (status IN ('Confirmed','Active'))
);
CREATE UNIQUE INDEX one_request ON bookings(driver,unit_id,starts_at)
 WHERE status IN ('Requested','Confirmed','Active');
CREATE UNIQUE INDEX one_active ON bookings(unit_id) WHERE status='Active';
CREATE TABLE booking_events(
 id bigint PRIMARY KEY, booking_id bigint REFERENCES bookings, kind text, from_status text,
 to_status text, actor_type text, user_id bigint REFERENCES users, operator_ref text,
 case_ref text UNIQUE, reason text, occurred_at bigint, dedupe_key text UNIQUE, UNIQUE(id,booking_id)
);
CREATE TABLE notifications(
 id bigint PRIMARY KEY, user_id bigint REFERENCES users, booking_id bigint REFERENCES bookings,
 message text, created_at text, read_at text, event_id bigint,
 FOREIGN KEY(event_id,booking_id) REFERENCES booking_events(id,booking_id), UNIQUE(event_id,user_id)
);
CREATE TABLE charging_sessions(
 id bigint PRIMARY KEY, booking_id bigint NOT NULL UNIQUE, station_id bigint NOT NULL,
 unit_id uuid NOT NULL, started_at bigint NOT NULL, ended_at bigint, outcome text, reason text,
 UNIQUE(id,booking_id), FOREIGN KEY(booking_id,station_id,unit_id) REFERENCES bookings(id,station,unit_id),
 CHECK(ended_at IS NULL OR ended_at>=started_at)
);
CREATE UNIQUE INDEX one_open_visit ON charging_sessions(unit_id) WHERE ended_at IS NULL;
CREATE TABLE session_history(
 id bigint PRIMARY KEY, session_id bigint, booking_id bigint, event_id bigint UNIQUE,
 FOREIGN KEY(session_id,booking_id) REFERENCES charging_sessions(id,booking_id),
 FOREIGN KEY(event_id,booking_id) REFERENCES booking_events(id,booking_id)
);
CREATE TABLE operation_receipts(
 user_id bigint REFERENCES users, operation text, request_key text, fingerprint text,
 booking_id bigint REFERENCES bookings, result_status text, PRIMARY KEY(user_id,operation,request_key)
);
CREATE TABLE arrival_codes(
 id bigint PRIMARY KEY, booking_id bigint REFERENCES bookings, version int, digest bytea,
 key_id text, issued_at bigint, expires_at bigint, failed_count int, consumed_at bigint,
 invalidated_at bigint, invalidation_reason text, UNIQUE(booking_id,version)
);
CREATE UNIQUE INDEX one_live_code ON arrival_codes(booking_id)
 WHERE consumed_at IS NULL AND invalidated_at IS NULL;
CREATE TABLE visit_receipts(
 user_id bigint REFERENCES users, operation text, request_key text, booking_id bigint REFERENCES bookings,
 fingerprint bytea, key_id text, status int, result text, created_at bigint,
 PRIMARY KEY(user_id,operation,request_key)
);
