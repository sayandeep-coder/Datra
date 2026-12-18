-- 003_weather.sql: optional enrichment tables (Open-Meteo). Core tables do not depend on these.
-- Matches are by customer-registered area name only; uncertain matches stay unresolved.

CREATE TABLE IF NOT EXISTS datra.location_master (
    location_id  integer PRIMARY KEY,
    area         text NOT NULL UNIQUE,
    status       text NOT NULL CHECK (status IN ('matched','ambiguous','not_found')),
    latitude     numeric(9,6),
    longitude    numeric(9,6),
    timezone     text,
    admin1       text,
    geonames_id  bigint,
    source       text NOT NULL
);

CREATE TABLE IF NOT EXISTS datra.weather_history (
    location_id     integer NOT NULL REFERENCES datra.location_master (location_id),
    observed_at     timestamp NOT NULL,
    timezone        text NOT NULL,
    temperature_c   numeric(5,2),
    rainfall_mm     numeric(7,2),
    humidity_pct    numeric(5,2),
    wind_speed_kmh  numeric(6,2),
    weather_code    smallint,
    source          text NOT NULL,
    PRIMARY KEY (location_id, observed_at)
);

CREATE INDEX IF NOT EXISTS ix_weather_observed_at ON datra.weather_history (observed_at);
