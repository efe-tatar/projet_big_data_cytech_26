-- Data warehouse for NYC yellow taxi trips (PostgreSQL)
-- Snowflake model: one fact table (fact_trip) and six dimensions,
-- dim_location being normalized into dim_borough.

DROP TABLE IF EXISTS fact_trip;
DROP TABLE IF EXISTS dim_location;
DROP TABLE IF EXISTS dim_borough;
DROP TABLE IF EXISTS dim_vendor;
DROP TABLE IF EXISTS dim_rate_code;
DROP TABLE IF EXISTS dim_payment_type;
DROP TABLE IF EXISTS dim_date;

-- ---------------------------------------------------------------------------
-- Dimensions
-- ---------------------------------------------------------------------------

-- TPEP provider that sent the record (VendorID)
CREATE TABLE dim_vendor (
    vendor_id   SMALLINT     PRIMARY KEY,
    vendor_name VARCHAR(100) NOT NULL
);

-- Final rate code of the trip (RatecodeID), 99 = unknown
CREATE TABLE dim_rate_code (
    rate_code_id SMALLINT    PRIMARY KEY,
    description  VARCHAR(50) NOT NULL
);

-- How the passenger paid (payment_type)
CREATE TABLE dim_payment_type (
    payment_type_id SMALLINT    PRIMARY KEY,
    description     VARCHAR(50) NOT NULL
);

-- NYC borough (snowflake branch of dim_location)
CREATE TABLE dim_borough (
    borough_id   SMALLINT    PRIMARY KEY,
    borough_name VARCHAR(50) NOT NULL UNIQUE
);

-- TLC taxi zone, used for both pickup and dropoff (PULocationID, DOLocationID)
CREATE TABLE dim_location (
    location_id  SMALLINT     PRIMARY KEY,
    zone_name    VARCHAR(100) NOT NULL,
    service_zone VARCHAR(50)  NOT NULL,
    borough_id   SMALLINT     NOT NULL REFERENCES dim_borough (borough_id)
);

-- Calendar, one row per day; date_id has the form YYYYMMDD
CREATE TABLE dim_date (
    date_id     INTEGER     PRIMARY KEY,
    full_date   DATE        NOT NULL UNIQUE,
    year        SMALLINT    NOT NULL,
    quarter     SMALLINT    NOT NULL CHECK (quarter BETWEEN 1 AND 4),
    month       SMALLINT    NOT NULL CHECK (month BETWEEN 1 AND 12),
    month_name  VARCHAR(10) NOT NULL,
    day         SMALLINT    NOT NULL CHECK (day BETWEEN 1 AND 31),
    day_of_week SMALLINT    NOT NULL CHECK (day_of_week BETWEEN 1 AND 7), -- 1 = Monday
    day_name    VARCHAR(10) NOT NULL,
    is_weekend  BOOLEAN     NOT NULL
);

-- ---------------------------------------------------------------------------
-- Fact table: one row per trip
-- ---------------------------------------------------------------------------

CREATE TABLE fact_trip (
    trip_id               BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,

    -- dimension keys
    vendor_id             SMALLINT  NOT NULL REFERENCES dim_vendor (vendor_id),
    rate_code_id          SMALLINT  NOT NULL REFERENCES dim_rate_code (rate_code_id),
    payment_type_id       SMALLINT  NOT NULL REFERENCES dim_payment_type (payment_type_id),
    pickup_location_id    SMALLINT  NOT NULL REFERENCES dim_location (location_id),
    dropoff_location_id   SMALLINT  NOT NULL REFERENCES dim_location (location_id),
    pickup_date_id        INTEGER   NOT NULL REFERENCES dim_date (date_id),

    pickup_datetime       TIMESTAMP NOT NULL,
    dropoff_datetime      TIMESTAMP NOT NULL,

    -- NULL for Flex Fare trips (payment_type = 0), which do not report these fields
    passenger_count       SMALLINT CHECK (passenger_count >= 0),
    store_and_fwd_flag    CHAR(1)  CHECK (store_and_fwd_flag IN ('Y', 'N')),

    -- measures (amounts in USD, distance in miles)
    trip_distance         NUMERIC(10, 2) NOT NULL CHECK (trip_distance >= 0),
    fare_amount           NUMERIC(10, 2) NOT NULL,
    extra                 NUMERIC(10, 2) NOT NULL,
    mta_tax               NUMERIC(10, 2) NOT NULL,
    tip_amount            NUMERIC(10, 2) NOT NULL,
    tolls_amount          NUMERIC(10, 2) NOT NULL,
    improvement_surcharge NUMERIC(10, 2) NOT NULL,
    total_amount          NUMERIC(10, 2) NOT NULL,
    congestion_surcharge  NUMERIC(10, 2),          -- NULL for Flex Fare trips
    airport_fee           NUMERIC(10, 2),          -- NULL for Flex Fare trips
    cbd_congestion_fee    NUMERIC(10, 2),          -- NULL before January 2025

    CONSTRAINT chk_trip_chronology CHECK (dropoff_datetime >= pickup_datetime)
);

-- Indexes on the foreign keys used by dashboard queries
CREATE INDEX idx_fact_trip_pickup_date     ON fact_trip (pickup_date_id);
CREATE INDEX idx_fact_trip_pickup_location ON fact_trip (pickup_location_id);
CREATE INDEX idx_fact_trip_dropoff_location ON fact_trip (dropoff_location_id);
CREATE INDEX idx_fact_trip_vendor          ON fact_trip (vendor_id);
CREATE INDEX idx_fact_trip_payment_type    ON fact_trip (payment_type_id);
CREATE INDEX idx_fact_trip_rate_code       ON fact_trip (rate_code_id);
