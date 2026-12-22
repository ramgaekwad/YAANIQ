CREATE TABLE arrival_codes(
 id INTEGER PRIMARY KEY,
 booking_id INTEGER NOT NULL REFERENCES bookings(id),
 version INTEGER NOT NULL CHECK(version BETWEEN 1 AND 3),
 digest BLOB NOT NULL,
 key_id TEXT NOT NULL,
 issued_at INTEGER NOT NULL,
 expires_at INTEGER NOT NULL CHECK(expires_at>issued_at),
 failed_count INTEGER NOT NULL DEFAULT 0 CHECK(failed_count BETWEEN 0 AND 5),
 consumed_at INTEGER,
 invalidated_at INTEGER,
 invalidation_reason TEXT,
 UNIQUE(booking_id,version),
 CHECK(consumed_at IS NULL OR invalidated_at IS NULL)
);
CREATE UNIQUE INDEX one_live_code ON arrival_codes(booking_id)
 WHERE consumed_at IS NULL AND invalidated_at IS NULL;
CREATE INDEX code_deadline ON arrival_codes(expires_at)
 WHERE consumed_at IS NULL AND invalidated_at IS NULL;

CREATE TRIGGER revoke_on_exit AFTER UPDATE OF status ON bookings
 WHEN OLD.status='Confirmed' AND NEW.status!='Active'
BEGIN
 UPDATE arrival_codes SET invalidated_at=(
 SELECT occurred_at FROM booking_events WHERE booking_id=NEW.id AND to_status=NEW.status ORDER BY id DESC LIMIT 1),
 invalidation_reason='revoked'
 WHERE booking_id=NEW.id AND consumed_at IS NULL AND invalidated_at IS NULL;
END;

CREATE TABLE visit_receipts(
 user_id INTEGER NOT NULL REFERENCES users(id),
 operation TEXT NOT NULL,
 request_key TEXT NOT NULL,
 booking_id INTEGER NOT NULL REFERENCES bookings(id),
 fingerprint BLOB NOT NULL,
 key_id TEXT,
 status INTEGER NOT NULL,
 result TEXT NOT NULL,
 created_at INTEGER NOT NULL,
 PRIMARY KEY(user_id,operation,request_key)
);
CREATE INDEX visit_limits ON visit_receipts(user_id,operation,created_at);

CREATE TRIGGER code_closed AFTER UPDATE OF invalidated_at, consumed_at ON arrival_codes
 WHEN OLD.invalidated_at IS NULL AND OLD.consumed_at IS NULL
 AND (NEW.invalidated_at IS NOT NULL OR NEW.consumed_at IS NOT NULL)
BEGIN
 INSERT INTO booking_events(booking_id,kind,actor_type,occurred_at,dedupe_key)
 VALUES(NEW.booking_id,'code_' || COALESCE(NEW.invalidation_reason,'consumed'),
 'system',COALESCE(NEW.invalidated_at,NEW.consumed_at),
 NEW.booking_id || ':code_closed:' || NEW.version);
END;
