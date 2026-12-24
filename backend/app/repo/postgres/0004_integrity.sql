-- Install after snapshot import. Legacy rows are validated before v4 is published.
DO $$
BEGIN
 IF (SELECT version FROM schema_version) IS DISTINCT FROM 3 THEN
   RAISE EXCEPTION 'Expected PostgreSQL schema v3';
 END IF;
END $$;

ALTER TABLE bookings
 ALTER COLUMN driver SET NOT NULL,
 ADD CONSTRAINT whole_ist_slot CHECK (
   date_trunc('hour',starts_at AT TIME ZONE 'Asia/Kolkata') = starts_at AT TIME ZONE 'Asia/Kolkata'
   AND ends_at-starts_at IN (interval '1h',interval '2h',interval '3h',interval '4h')
   AND ends_at AT TIME ZONE 'Asia/Kolkata' <=
       date_trunc('day',starts_at AT TIME ZONE 'Asia/Kolkata') + interval '1 day'
 );
ALTER TABLE booking_events
 ALTER COLUMN booking_id SET NOT NULL, ALTER COLUMN kind SET NOT NULL,
 ALTER COLUMN actor_type SET NOT NULL, ALTER COLUMN occurred_at SET NOT NULL,
 ALTER COLUMN dedupe_key SET NOT NULL,
 ADD CHECK (actor_type IN ('driver','host','operator','system'));
ALTER TABLE notifications
 ALTER COLUMN user_id SET NOT NULL, ALTER COLUMN message SET NOT NULL,
 ALTER COLUMN created_at SET NOT NULL, ADD CHECK(event_id IS NULL OR booking_id IS NOT NULL);
ALTER TABLE session_history
 ALTER COLUMN session_id SET NOT NULL, ALTER COLUMN booking_id SET NOT NULL,
 ALTER COLUMN event_id SET NOT NULL;
ALTER TABLE charging_sessions
 ADD CHECK ((ended_at IS NULL AND outcome IS NULL AND reason IS NULL)
   OR (ended_at IS NOT NULL AND outcome IS NOT NULL AND outcome IN ('Completed','Interrupted')
       AND (outcome='Completed' OR reason IS NOT NULL))),
 ADD CONSTRAINT no_overlapping_visits EXCLUDE USING gist
   (unit_id WITH =, int8range(started_at,ended_at,'[)') WITH &&);
ALTER TABLE arrival_codes
 ALTER COLUMN booking_id SET NOT NULL, ALTER COLUMN version SET NOT NULL,
 ALTER COLUMN digest SET NOT NULL, ALTER COLUMN key_id SET NOT NULL,
 ALTER COLUMN issued_at SET NOT NULL, ALTER COLUMN expires_at SET NOT NULL,
 ALTER COLUMN failed_count SET NOT NULL,
 ADD CHECK (version BETWEEN 1 AND 3 AND failed_count BETWEEN 0 AND 5),
 ADD CHECK (expires_at>issued_at AND (consumed_at IS NULL OR invalidated_at IS NULL));
ALTER TABLE operation_receipts
 ALTER COLUMN fingerprint SET NOT NULL, ALTER COLUMN booking_id SET NOT NULL,
 ALTER COLUMN result_status SET NOT NULL;
ALTER TABLE visit_receipts
 ALTER COLUMN fingerprint SET NOT NULL, ALTER COLUMN booking_id SET NOT NULL,
 ALTER COLUMN status SET NOT NULL, ALTER COLUMN result SET NOT NULL, ALTER COLUMN created_at SET NOT NULL;

CREATE INDEX booking_timeline ON booking_events(booking_id,id);
CREATE INDEX session_timeline ON session_history(session_id,id);
CREATE INDEX visit_limits ON visit_receipts(user_id,operation,created_at);
CREATE INDEX code_deadline ON arrival_codes(expires_at)
 WHERE consumed_at IS NULL AND invalidated_at IS NULL;
CREATE INDEX unit_calendar ON bookings(unit_id,status,starts_at);
CREATE INDEX station_calendar ON bookings(station,status);
CREATE INDEX published_area_price ON stations(area,price) WHERE enabled=1 AND archived=0;

CREATE FUNCTION immutable_history() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 RAISE EXCEPTION 'Immutable audit record' USING ERRCODE='23514';
END $$;
CREATE TRIGGER protect_events BEFORE UPDATE OR DELETE OR TRUNCATE ON booking_events
 FOR EACH STATEMENT EXECUTE FUNCTION immutable_history();
CREATE TRIGGER protect_history BEFORE UPDATE OR DELETE OR TRUNCATE ON session_history
 FOR EACH STATEMENT EXECUTE FUNCTION immutable_history();
CREATE TRIGGER protect_visits BEFORE DELETE OR TRUNCATE ON charging_sessions
 FOR EACH STATEMENT EXECUTE FUNCTION immutable_history();
CREATE TRIGGER frozen_booking BEFORE UPDATE OF id,driver,station,unit_id,connector_id,
 starts_at,ends_at,amount,snap_title,snap_area,snap_plug,snap_kw,snap_price ON bookings
 FOR EACH ROW EXECUTE FUNCTION immutable_history();

CREATE FUNCTION check_event_origin() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF NOT EXISTS (
   SELECT 1 FROM bookings b JOIN stations s ON s.id=b.station WHERE b.id=NEW.booking_id
   AND (NEW.from_status IS NULL OR NEW.from_status=b.status)
   AND CASE NEW.actor_type WHEN 'driver' THEN NEW.user_id=b.driver
       WHEN 'host' THEN NEW.user_id=s.owner ELSE NEW.user_id IS NULL END
 ) THEN
   RAISE EXCEPTION 'Event origin mismatch' USING ERRCODE='23514';
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER event_origin BEFORE INSERT ON booking_events
 FOR EACH ROW EXECUTE FUNCTION check_event_origin();

CREATE FUNCTION check_booking_state() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF TG_OP='INSERT' THEN
   IF NEW.status NOT IN ('Requested','Confirmed') THEN
     RAISE EXCEPTION 'Invalid initial booking' USING ERRCODE='23514';
   END IF;
   RETURN NEW;
 END IF;
 IF NOT ((OLD.status='Requested' AND NEW.status IN ('Confirmed','Declined','Cancelled','Expired'))
      OR (OLD.status='Confirmed' AND NEW.status IN ('Active','Cancelled','Expired'))
      OR (OLD.status='Active' AND NEW.status IN ('Completed','Interrupted'))) THEN
   RAISE EXCEPTION 'Illegal booking transition' USING ERRCODE='23514';
 END IF;
 IF NOT EXISTS (SELECT 1 FROM booking_events WHERE booking_id=NEW.id
                AND from_status=OLD.status AND to_status=NEW.status) THEN
   RAISE EXCEPTION 'Transition event required' USING ERRCODE='23514';
 END IF;
 IF NEW.status IN ('Active','Completed','Interrupted') AND NOT EXISTS (
    SELECT 1 FROM charging_sessions WHERE booking_id=NEW.id
    AND ((NEW.status='Active' AND ended_at IS NULL) OR outcome=NEW.status)
 ) THEN
   RAISE EXCEPTION 'Session mismatch' USING ERRCODE='23514';
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER legal_transition BEFORE INSERT OR UPDATE OF status ON bookings
 FOR EACH ROW EXECUTE FUNCTION check_booking_state();

CREATE FUNCTION check_visit_write() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF TG_OP='INSERT' THEN
   IF NEW.ended_at IS NOT NULL OR NOT EXISTS (
      SELECT 1 FROM bookings WHERE id=NEW.booking_id AND status='Confirmed' FOR UPDATE
   ) THEN
     RAISE EXCEPTION 'Confirmed booking required' USING ERRCODE='23514';
   END IF;
 ELSIF OLD.ended_at IS NOT NULL OR NEW.ended_at IS NULL OR
       (NEW.id,NEW.booking_id,NEW.station_id,NEW.unit_id,NEW.started_at) IS DISTINCT FROM
       (OLD.id,OLD.booking_id,OLD.station_id,OLD.unit_id,OLD.started_at) THEN
   RAISE EXCEPTION 'Invalid session change' USING ERRCODE='23514';
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER visit_write BEFORE INSERT OR UPDATE ON charging_sessions
 FOR EACH ROW EXECUTE FUNCTION check_visit_write();

-- The application writes the visit before the transition event and status.
-- Require both halves of that operation to agree by commit.
CREATE FUNCTION check_visit_state() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF NOT EXISTS (SELECT 1 FROM charging_sessions c JOIN bookings b ON b.id=c.booking_id
                WHERE c.id=NEW.id AND b.status=coalesce(c.outcome,'Active')) THEN
   RAISE EXCEPTION 'Unpaired visit change' USING ERRCODE='23514';
 END IF;
 RETURN NULL;
END $$;
CREATE CONSTRAINT TRIGGER paired_visit AFTER INSERT OR UPDATE ON charging_sessions
 DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION check_visit_state();
DO $$
BEGIN
 IF EXISTS (
    SELECT 1 FROM bookings b LEFT JOIN charging_sessions c ON c.booking_id=b.id
    WHERE (b.status IN ('Active','Completed','Interrupted') AND c.id IS NULL)
       OR (c.id IS NOT NULL AND b.status<>coalesce(c.outcome,'Active'))
 ) THEN
   RAISE EXCEPTION 'Inconsistent imported visit state';
 END IF;
END $$;
UPDATE schema_version SET version=4;
