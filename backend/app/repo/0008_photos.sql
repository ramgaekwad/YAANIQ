CREATE TABLE station_photos (
    station BIGINT PRIMARY KEY REFERENCES stations(id) ON DELETE CASCADE,
    revision TEXT NOT NULL,
    jpeg BYTEA NOT NULL
);
