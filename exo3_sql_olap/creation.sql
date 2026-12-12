-- Data warehouse for NYC yellow taxi trips (PostgreSQL)
--
-- Constellation built on a snowflake:
--   * fact_trip       detail fact table, one row per trip
--   * agg_trip_daily  aggregate fact table, one row per day x pickup zone x payment type
--                     x rate code x vendor; shares the dimensions of fact_trip and is read
--                     by the dashboard instead of scanning millions of trips
--   * dimensions      dim_vendor, dim_rate_code, dim_payment_type, dim_date and
--                     dim_location, normalized into dim_borough (snowflake branch)
--   * etl_load        technical table, one row per monthly load (monitoring and lineage)
--
-- Monthly load procedure (exercise 2), idempotent: it can be re-run for the same month.
--   1. INSERT INTO etl_load (source_path, year, month) ... RETURNING load_id
--   2. SELECT delete_month(year, month);
--   3. append the cleaned trips of that month to fact_trip, with that load_id
--   4. SELECT refresh_agg_month(year, month);
--   5. UPDATE etl_load SET status = 'success', row counts, finished_at
-- Step 2 assumes that every trip loaded for a month has its pickup inside that month.

DROP FUNCTION IF EXISTS refresh_agg_month(INTEGER, INTEGER);
DROP FUNCTION IF EXISTS delete_month(INTEGER, INTEGER);
DROP FUNCTION IF EXISTS month_date_ids(INTEGER, INTEGER);

DROP TABLE IF EXISTS agg_trip_daily;
DROP TABLE IF EXISTS fact_trip;
DROP TABLE IF EXISTS etl_load;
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
-- Load tracking: one row per run of the monthly load (exercise 2, scheduled by exercise 6).
-- A re-run of a month creates a new row, so failed attempts stay visible.
-- ---------------------------------------------------------------------------

CREATE TABLE etl_load (
    load_id       INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    source_path   VARCHAR(255) NOT NULL,                -- e.g. s3a://nyc-raw/yellow/year=2024/month=03/
    year          SMALLINT     NOT NULL CHECK (year BETWEEN 2000 AND 2100),
    month         SMALLINT     NOT NULL CHECK (month BETWEEN 1 AND 12),
    status        VARCHAR(10)  NOT NULL DEFAULT 'running'
                               CHECK (status IN ('running', 'success', 'failed')),
    rows_read     BIGINT       CHECK (rows_read >= 0),
    rows_loaded   BIGINT       CHECK (rows_loaded >= 0),
    rows_rejected BIGINT       CHECK (rows_rejected >= 0),
    started_at    TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    finished_at   TIMESTAMP,

    CONSTRAINT chk_etl_load_chronology CHECK (finished_at IS NULL OR finished_at >= started_at)
);

-- ---------------------------------------------------------------------------
-- Detail fact table: one row per trip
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

    -- lineage: the monthly load that inserted the row
    load_id               INTEGER   NOT NULL REFERENCES etl_load (load_id),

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

-- Trips are appended month after month, so pickup_date_id follows the physical order of the
-- table: a BRIN index stays a few KB (a B-tree would take hundreds of MB) and makes the
-- monthly DELETE and date range filters fast.
CREATE INDEX idx_fact_trip_pickup_date      ON fact_trip USING BRIN (pickup_date_id)
    WITH (autosummarize = on);
-- Zone filters ("trips from / to this zone"). Low-cardinality keys (vendor, payment type,
-- rate code) are not indexed: a filter on them keeps a large share of the table, so PostgreSQL
-- would scan it anyway, and each index would slow down the load.
CREATE INDEX idx_fact_trip_pickup_location  ON fact_trip (pickup_location_id);
CREATE INDEX idx_fact_trip_dropoff_location ON fact_trip (dropoff_location_id);

-- ---------------------------------------------------------------------------
-- Aggregate fact table: one row per day x pickup zone x payment type x rate code x vendor.
-- Only additive measures (counts and sums), so any coarser level (month, borough, ...)
-- is obtained with SUM(); averages are computed at query time, e.g.
-- SUM(tip_amount_sum) / SUM(trip_count). Filled by refresh_agg_month(), never by hand.
-- The dropoff zone is left out (265 x 265 combinations); origin-destination analyses
-- use fact_trip.
--
-- Reversals: a refunded or disputed trip appears in the raw data as a second row with
-- negative amounts (in March 2024, 88 % of the rows with total_amount < 0 have a positive
-- "twin": same vendor, times and zones). So:
--   * amount sums include every row: they give the net revenue (a trip and its reversal cancel out);
--   * trip_count and the trip measures (passengers, distance, duration) only use the rows with
--     total_amount >= 0, so a refunded trip is not counted twice;
--   * reversal_count gives the number of reversal rows.
-- ---------------------------------------------------------------------------

CREATE TABLE agg_trip_daily (
    pickup_date_id        INTEGER  NOT NULL REFERENCES dim_date (date_id),
    pickup_location_id    SMALLINT NOT NULL REFERENCES dim_location (location_id),
    payment_type_id       SMALLINT NOT NULL REFERENCES dim_payment_type (payment_type_id),
    rate_code_id          SMALLINT NOT NULL REFERENCES dim_rate_code (rate_code_id),
    vendor_id             SMALLINT NOT NULL REFERENCES dim_vendor (vendor_id),

    -- trips (total_amount >= 0) and reversal rows (total_amount < 0)
    trip_count            BIGINT         NOT NULL CHECK (trip_count >= 0),
    reversal_count        BIGINT         NOT NULL CHECK (reversal_count >= 0),
    -- trip measures, over trips only; passenger_count can be NULL:
    -- average = passenger_count_sum / passenger_known_count
    passenger_count_sum   BIGINT         NOT NULL,
    passenger_known_count BIGINT         NOT NULL,
    trip_distance_sum     NUMERIC(14, 2) NOT NULL,
    duration_minutes_sum  NUMERIC(14, 2) NOT NULL,
    -- net amounts, over trips and reversals
    fare_amount_sum       NUMERIC(14, 2) NOT NULL,
    tip_amount_sum        NUMERIC(14, 2) NOT NULL,
    tolls_amount_sum      NUMERIC(14, 2) NOT NULL,
    total_amount_sum      NUMERIC(14, 2) NOT NULL,

    PRIMARY KEY (pickup_date_id, pickup_location_id, payment_type_id, rate_code_id, vendor_id),
    CONSTRAINT chk_agg_not_empty CHECK (trip_count + reversal_count > 0)
);

-- ---------------------------------------------------------------------------
-- Monthly load functions (called by exercise 2)
-- ---------------------------------------------------------------------------

-- First and last date_id of a month. The last one is always day 31: date_ids such as
-- 20240231 do not exist, so BETWEEN works for every month without computing its length.
CREATE FUNCTION month_date_ids(p_year INTEGER, p_month INTEGER,
                               OUT first_id INTEGER, OUT last_id INTEGER)
LANGUAGE plpgsql IMMUTABLE AS $$
BEGIN
    IF p_month NOT BETWEEN 1 AND 12 THEN
        RAISE EXCEPTION 'invalid month: %', p_month;
    END IF;
    first_id := p_year * 10000 + p_month * 100 + 1;
    last_id  := p_year * 10000 + p_month * 100 + 31;
END;
$$;

-- Deletes a month from both fact tables, before (re)loading it.
-- Returns the number of trips deleted (0 on the first load).
CREATE FUNCTION delete_month(p_year INTEGER, p_month INTEGER)
RETURNS BIGINT
LANGUAGE plpgsql AS $$
DECLARE
    m         RECORD;
    v_deleted BIGINT;
BEGIN
    m := month_date_ids(p_year, p_month);
    DELETE FROM agg_trip_daily WHERE pickup_date_id BETWEEN m.first_id AND m.last_id;
    DELETE FROM fact_trip      WHERE pickup_date_id BETWEEN m.first_id AND m.last_id;
    GET DIAGNOSTICS v_deleted = ROW_COUNT;
    RETURN v_deleted;
END;
$$;

-- Recomputes the aggregate rows of a month from fact_trip (only that month is scanned).
-- Returns the number of aggregate rows written.
CREATE FUNCTION refresh_agg_month(p_year INTEGER, p_month INTEGER)
RETURNS BIGINT
LANGUAGE plpgsql AS $$
DECLARE
    m          RECORD;
    v_inserted BIGINT;
BEGIN
    m := month_date_ids(p_year, p_month);
    DELETE FROM agg_trip_daily WHERE pickup_date_id BETWEEN m.first_id AND m.last_id;

    INSERT INTO agg_trip_daily (
        pickup_date_id, pickup_location_id, payment_type_id, rate_code_id, vendor_id,
        trip_count, reversal_count, passenger_count_sum, passenger_known_count,
        trip_distance_sum, duration_minutes_sum, fare_amount_sum, tip_amount_sum,
        tolls_amount_sum, total_amount_sum)
    SELECT
        pickup_date_id, pickup_location_id, payment_type_id, rate_code_id, vendor_id,
        -- trips only (a reversal row is not a new trip)
        COUNT(*) FILTER (WHERE total_amount >= 0),
        COUNT(*) FILTER (WHERE total_amount < 0),
        COALESCE(SUM(passenger_count) FILTER (WHERE total_amount >= 0), 0),
        COUNT(passenger_count) FILTER (WHERE total_amount >= 0),
        COALESCE(SUM(trip_distance) FILTER (WHERE total_amount >= 0), 0),
        COALESCE(SUM(EXTRACT(EPOCH FROM dropoff_datetime - pickup_datetime) / 60)
                 FILTER (WHERE total_amount >= 0), 0),
        -- net amounts: every row
        SUM(fare_amount),
        SUM(tip_amount),
        SUM(tolls_amount),
        SUM(total_amount)
    FROM fact_trip
    WHERE pickup_date_id BETWEEN m.first_id AND m.last_id
    GROUP BY pickup_date_id, pickup_location_id, payment_type_id, rate_code_id, vendor_id;

    GET DIAGNOSTICS v_inserted = ROW_COUNT;
    RETURN v_inserted;
END;
$$;
