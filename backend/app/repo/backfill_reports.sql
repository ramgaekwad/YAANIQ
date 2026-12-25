INSERT INTO report_cases(id,booking_id,reporter,category,source_event,created_at)
 SELECT 'visit-' || id,booking_id,user_id,kind,id,occurred_at FROM booking_events
 WHERE kind IN ('host_absent','interruption') AND user_id IS NOT NULL;
INSERT INTO moderation_events(id,case_id,actor,action,reason,next_status,case_version,occurred_at)
 SELECT id,id,reporter,'report',category,'Open',1,created_at FROM report_cases;
