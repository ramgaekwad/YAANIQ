ALTER TABLE bookings RENAME COLUMN start TO start_hour;
ALTER TABLE bookings RENAME COLUMN end TO end_hour;
DROP INDEX IF EXISTS one_request;
CREATE UNIQUE INDEX one_request ON bookings(driver,station,day,start_hour)
 WHERE status IN ('Requested','Confirmed','Active');
CREATE UNIQUE INDEX booking_station ON bookings(id,station);
CREATE INDEX station_calendar ON bookings(station,status,day);

CREATE TABLE booking_events(
 id INTEGER PRIMARY KEY,
 booking_id INTEGER NOT NULL REFERENCES bookings(id),
 kind TEXT NOT NULL,
 from_status TEXT,
 to_status TEXT,
 actor_type TEXT NOT NULL CHECK(actor_type IN ('driver','host','system','operator')),
 user_id INTEGER REFERENCES users(id),
 operator_ref TEXT,
 case_ref TEXT UNIQUE,
 reason TEXT,
 occurred_at INTEGER NOT NULL,
 dedupe_key TEXT NOT NULL UNIQUE,
 UNIQUE(id,booking_id)
);
CREATE INDEX booking_timeline ON booking_events(booking_id,id);
ALTER TABLE notifications ADD COLUMN event_id INTEGER REFERENCES booking_events(id);
CREATE UNIQUE INDEX one_delivery ON notifications(event_id,user_id);

CREATE TABLE charging_sessions(
 id INTEGER PRIMARY KEY,
 booking_id INTEGER NOT NULL UNIQUE,
 station_id INTEGER NOT NULL,
 started_at INTEGER NOT NULL,
 ended_at INTEGER,
 outcome TEXT,
 reason TEXT,
 UNIQUE(id,booking_id),
 FOREIGN KEY(booking_id,station_id) REFERENCES bookings(id,station),
 CHECK((ended_at IS NULL AND outcome IS NULL AND reason IS NULL) OR
       (ended_at IS NOT NULL AND ended_at>=started_at AND outcome IS NOT NULL
        AND outcome IN ('Completed','Interrupted') AND
        (outcome='Completed' OR reason IS NOT NULL)))
);
CREATE UNIQUE INDEX one_open_visit ON charging_sessions(station_id) WHERE ended_at IS NULL;
CREATE TABLE session_history(
 id INTEGER PRIMARY KEY,
 session_id INTEGER NOT NULL,
 booking_id INTEGER NOT NULL,
 event_id INTEGER NOT NULL UNIQUE,
 FOREIGN KEY(session_id,booking_id) REFERENCES charging_sessions(id,booking_id),
 FOREIGN KEY(event_id,booking_id) REFERENCES booking_events(id,booking_id)
);
CREATE INDEX session_timeline ON session_history(session_id,id);

CREATE TABLE operation_receipts(
 user_id INTEGER NOT NULL REFERENCES users(id),
 operation TEXT NOT NULL,
 request_key TEXT NOT NULL,
 fingerprint TEXT NOT NULL,
 booking_id INTEGER NOT NULL REFERENCES bookings(id),
 result_status TEXT NOT NULL,
 PRIMARY KEY(user_id,operation,request_key)
);

CREATE TRIGGER initial_booking BEFORE INSERT ON bookings
WHEN NEW.status IS NULL OR NEW.status NOT IN ('Requested','Confirmed')
BEGIN SELECT RAISE(ABORT,'invalid initial state'); END;

CREATE TRIGGER visit_interval BEFORE INSERT ON charging_sessions
WHEN EXISTS(SELECT 1 FROM charging_sessions c WHERE c.station_id=NEW.station_id
 AND (c.ended_at IS NULL OR c.ended_at>NEW.started_at)
 AND (NEW.ended_at IS NULL OR NEW.ended_at>c.started_at))
BEGIN SELECT RAISE(ABORT,'overlapping visit'); END;

CREATE TRIGGER close_once BEFORE UPDATE ON charging_sessions
WHEN OLD.ended_at IS NOT NULL OR NEW.ended_at IS NULL OR NEW.started_at!=OLD.started_at
 OR NEW.booking_id!=OLD.booking_id OR NEW.station_id!=OLD.station_id OR NEW.id!=OLD.id
BEGIN SELECT RAISE(ABORT,'invalid visit change'); END;

CREATE TRIGGER require_visit BEFORE UPDATE OF status ON bookings
WHEN NEW.status IN ('Active','Completed','Interrupted') AND NOT EXISTS(
 SELECT 1 FROM charging_sessions WHERE booking_id=NEW.id AND station_id=NEW.station
 AND ((NEW.status='Active' AND ended_at IS NULL) OR outcome=NEW.status))
BEGIN SELECT RAISE(ABORT,'session mismatch'); END;

CREATE TRIGGER require_confirmation BEFORE INSERT ON charging_sessions
WHEN NEW.ended_at IS NOT NULL OR NOT EXISTS(
 SELECT 1 FROM bookings WHERE id=NEW.booking_id AND station=NEW.station_id AND status='Confirmed')
BEGIN SELECT RAISE(ABORT,'confirmed booking required'); END;

CREATE TRIGGER require_event BEFORE UPDATE OF status ON bookings
WHEN NOT EXISTS(SELECT 1 FROM booking_events WHERE booking_id=NEW.id
 AND from_status=OLD.status AND to_status=NEW.status)
BEGIN SELECT RAISE(ABORT,'transition event required'); END;

CREATE TRIGGER frozen_booking BEFORE UPDATE OF driver,station,day,start_hour,end_hour,amount,
 snap_title,snap_area,snap_plug,snap_kw,snap_price ON bookings
BEGIN SELECT RAISE(ABORT,'immutable booking terms'); END;
