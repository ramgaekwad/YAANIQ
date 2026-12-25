-- Shared by SQLite and the disposable PostgreSQL trial.
CREATE TABLE staff_grants (
 user_id BIGINT NOT NULL REFERENCES users(id),
 role TEXT NOT NULL CHECK(role IN ('support','reviewer')),
 PRIMARY KEY(user_id,role)
);
CREATE TABLE report_cases (
 id TEXT PRIMARY KEY NOT NULL,
 booking_id BIGINT NOT NULL REFERENCES bookings(id),
 reporter BIGINT NOT NULL REFERENCES users(id),
 category TEXT NOT NULL CHECK(category IN ('wrong_connector','inaccurate_hours','misleading_listing','host_absent','interruption')),
 source_event BIGINT UNIQUE,
 created_at BIGINT NOT NULL,
 status TEXT NOT NULL DEFAULT 'Open' CHECK(status IN ('Open','In review','Closed')),
 version INTEGER NOT NULL DEFAULT 1 CHECK(version>0),
 reviewer BIGINT REFERENCES users(id),
 outcome TEXT CHECK(outcome IN ('insufficient_information','duplicate','suspended','restored')),
 FOREIGN KEY(source_event,booking_id) REFERENCES booking_events(id,booking_id),
 CHECK((source_event IS NOT NULL) = (category IN ('host_absent','interruption'))),
 CHECK(coalesce(outcome,'')='suspended' OR (status='Open') = (reviewer IS NULL)),
 CHECK((status='Closed') = (outcome IS NOT NULL))
);
CREATE UNIQUE INDEX one_open_report ON report_cases(reporter,booking_id,category) WHERE status<>'Closed';
CREATE INDEX case_queue ON report_cases(status,created_at);
CREATE INDEX assigned_cases ON report_cases(reviewer,status);
CREATE TABLE moderation_events (
 id TEXT PRIMARY KEY NOT NULL,
 case_id TEXT REFERENCES report_cases(id),
 actor BIGINT REFERENCES users(id),
 subject BIGINT REFERENCES users(id),
 action TEXT NOT NULL CHECK(action IN ('grant','revoke','report','assign','unassign','dismiss','suspend','submit_correction','restore')),
 reason TEXT NOT NULL,
 case_version INTEGER,
 previous_status TEXT,
 next_status TEXT,
 occurred_at BIGINT NOT NULL,
 listing_revision INTEGER,
 UNIQUE(case_id,case_version),
 CHECK((case_id IS NULL) = (case_version IS NULL))
);
CREATE INDEX case_history ON moderation_events(case_id,occurred_at);
CREATE TABLE moderation_receipts (
 user_id BIGINT NOT NULL REFERENCES users(id),
 request_key TEXT NOT NULL,
 intent TEXT NOT NULL,
 case_id TEXT NOT NULL REFERENCES report_cases(id),
 PRIMARY KEY(user_id,request_key)
);

CREATE TABLE listing_revisions (
 station BIGINT PRIMARY KEY REFERENCES stations(id),
 revision INTEGER NOT NULL CHECK(revision>0)
);
CREATE TABLE listing_holds (
 case_id TEXT PRIMARY KEY REFERENCES report_cases(id),
 station BIGINT NOT NULL REFERENCES stations(id),
 reason TEXT NOT NULL CHECK(reason IN ('connector_mismatch','incorrect_hours','misleading_listing','visit_issue')),
 revision INTEGER NOT NULL,
 submitted_revision INTEGER,
 released_at BIGINT
);
CREATE INDEX active_holds ON listing_holds(station) WHERE released_at IS NULL;

-- A single durable row per event and inbox recipient. Delivery and its receipt commit together.
CREATE TABLE moderation_deliveries (
 event_id TEXT NOT NULL REFERENCES moderation_events(id),
 recipient BIGINT NOT NULL REFERENCES users(id),
 channel TEXT NOT NULL DEFAULT 'inbox' CHECK(channel='inbox'),
 message TEXT NOT NULL,
 attempts INTEGER NOT NULL DEFAULT 0,
 next_attempt BIGINT NOT NULL,
 notification_id BIGINT UNIQUE REFERENCES notifications(id),
 PRIMARY KEY(event_id,recipient,channel)
);
CREATE INDEX due_deliveries ON moderation_deliveries(next_attempt) WHERE notification_id IS NULL;
