CREATE TABLE demo_areas(area integer PRIMARY KEY, point geography(Point,4326) NOT NULL);
CREATE FUNCTION set_neighbourhood() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 SELECT point INTO STRICT NEW.public_point FROM demo_areas WHERE area=NEW.area;
 RETURN NEW;
END $$;
CREATE TRIGGER station_location BEFORE INSERT OR UPDATE OF area,public_point ON stations
 FOR EACH ROW EXECUTE FUNCTION set_neighbourhood();
CREATE TABLE arrival_details (
 station bigint PRIMARY KEY REFERENCES stations,
 entrance text NOT NULL CHECK(entrance IN ('Demo gate A','Demo gate B','Demo gate C'))
);
UPDATE schema_version SET version=3;
