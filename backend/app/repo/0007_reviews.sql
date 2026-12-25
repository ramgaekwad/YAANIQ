-- Fictional evidence is disposable. Review history contains no fixture contents.
CREATE TABLE evidence_grants (
 user_id BIGINT PRIMARY KEY REFERENCES users(id)
);
CREATE TABLE listing_reviews (
 id TEXT PRIMARY KEY NOT NULL,
 station BIGINT NOT NULL REFERENCES stations(id),
 owner BIGINT NOT NULL REFERENCES users(id),
 revision INTEGER NOT NULL CHECK(revision>=0),
 status TEXT NOT NULL CHECK(status IN ('Submitted','In review','Reviewed','Changes requested','Withdrawn','Expired','Invalidated')),
 reviewer BIGINT REFERENCES users(id),
 inspected INTEGER NOT NULL DEFAULT 0 CHECK(inspected IN (0,1)),
 reason TEXT CHECK(reason IN ('check_permission','check_connectors','check_listing')),
 version INTEGER NOT NULL DEFAULT 1 CHECK(version>0),
 created_at BIGINT NOT NULL,
 expires_at BIGINT NOT NULL CHECK(expires_at>created_at),
 CHECK(reviewer IS NULL OR reviewer<>owner),
 CHECK(status NOT IN ('In review','Reviewed','Changes requested') OR reviewer IS NOT NULL),
 CHECK((status='Changes requested') = (reason IS NOT NULL))
);
CREATE UNIQUE INDEX one_live_review ON listing_reviews(station)
 WHERE status IN ('Submitted','In review','Reviewed');
CREATE INDEX review_expiry ON listing_reviews(expires_at)
 WHERE status IN ('Submitted','In review','Reviewed');
CREATE INDEX review_queue ON listing_reviews(status,reviewer,created_at);
CREATE INDEX owner_reviews ON listing_reviews(owner,station,created_at);
CREATE TABLE review_evidence (
 review_id TEXT PRIMARY KEY NOT NULL REFERENCES listing_reviews(id),
 permission_record TEXT NOT NULL CHECK(permission_record IN ('demo_permission','demo_incomplete')),
 checklist TEXT NOT NULL CHECK(checklist IN ('type2','ccs2','both'))
);
CREATE TABLE review_events (
 id TEXT PRIMARY KEY NOT NULL,
 review_id TEXT NOT NULL REFERENCES listing_reviews(id),
 actor BIGINT REFERENCES users(id),
 subject BIGINT REFERENCES users(id),
 action TEXT NOT NULL CHECK(action IN ('submit','assign','inspect','approve','request_changes','unassign','withdraw','expire','invalidate','restore_cleanup')),
 previous_status TEXT,
 next_status TEXT NOT NULL,
 occurred_at BIGINT NOT NULL,
 version INTEGER NOT NULL,
 reason TEXT
);
CREATE INDEX review_history ON review_events(review_id,version);
CREATE TABLE review_receipts (
 user_id BIGINT NOT NULL REFERENCES users(id),
 request_key TEXT NOT NULL,
 operation TEXT NOT NULL,
 review_id TEXT NOT NULL REFERENCES listing_reviews(id),
 PRIMARY KEY(user_id,request_key)
);
