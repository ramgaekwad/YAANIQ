DO $$
BEGIN
 IF (SELECT version FROM schema_version) IS DISTINCT FROM 4 THEN
   RAISE EXCEPTION 'Expected runtime schema v4';
 END IF;
END $$;
CREATE TRIGGER protect_moderation BEFORE UPDATE OR DELETE OR TRUNCATE ON moderation_events
 FOR EACH STATEMENT EXECUTE FUNCTION immutable_history();
UPDATE schema_version SET version=5;
