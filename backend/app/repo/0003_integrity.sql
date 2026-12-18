-- Whole-hour slots never cross the IST day boundary. Hour 24 is exclusive.
CREATE VIEW reserved_hours AS
 SELECT id,station,day,start_hour AS first_hour,end_hour AS last_hour
 FROM bookings WHERE status IN ('Confirmed','Active');

CREATE TRIGGER valid_booking BEFORE INSERT ON bookings
WHEN NEW.driver IS NULL OR NEW.station IS NULL OR NEW.amount IS NULL
 OR NEW.day IS NOT date(NEW.day,'+0 days') OR NEW.day IS NULL
 OR typeof(NEW.start_hour)!='integer' OR typeof(NEW.end_hour)!='integer'
 OR NEW.start_hour<0 OR NEW.end_hour>24 OR NEW.end_hour-NEW.start_hour NOT BETWEEN 1 AND 4
BEGIN SELECT RAISE(ABORT,'invalid booking terms'); END;

CREATE TRIGGER reserve_insert BEFORE INSERT ON bookings
WHEN NEW.status='Confirmed' AND EXISTS(
 SELECT 1 FROM reserved_hours WHERE station=NEW.station AND day=NEW.day
 AND first_hour<NEW.end_hour AND last_hour>NEW.start_hour)
BEGIN SELECT RAISE(ABORT,'overlapping reservation'); END;

CREATE TRIGGER reserve_update BEFORE UPDATE OF status ON bookings
WHEN NEW.status='Confirmed' AND EXISTS(
 SELECT 1 FROM reserved_hours WHERE station=NEW.station AND day=NEW.day
 AND first_hour<NEW.end_hour AND last_hour>NEW.start_hour AND id!=OLD.id)
BEGIN SELECT RAISE(ABORT,'overlapping reservation'); END;

CREATE TRIGGER event_origin BEFORE INSERT ON booking_events
WHEN (NEW.from_status IS NOT NULL AND NEW.from_status IS NOT
 (SELECT status FROM bookings WHERE id=NEW.booking_id))
 OR (NEW.actor_type='driver' AND NEW.user_id IS NOT
 (SELECT driver FROM bookings WHERE id=NEW.booking_id))
 OR (NEW.actor_type='host' AND (NEW.user_id IS NULL OR NEW.user_id IS NOT
 (SELECT s.owner FROM bookings b JOIN stations s ON b.station=s.id WHERE b.id=NEW.booking_id)))
 OR (NEW.actor_type IN ('operator','system') AND NEW.user_id IS NOT NULL)
BEGIN SELECT RAISE(ABORT,'event origin mismatch'); END;

CREATE TRIGGER delivery_booking BEFORE INSERT ON notifications
WHEN NEW.event_id IS NOT NULL AND NOT EXISTS(
 SELECT 1 FROM booking_events WHERE id=NEW.event_id AND booking_id=NEW.booking_id)
BEGIN SELECT RAISE(ABORT,'notification booking mismatch'); END;
