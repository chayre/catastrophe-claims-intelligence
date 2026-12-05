-- Rebuild the analytical layer from immutable staging tables.

CREATE OR REPLACE TABLE dim_disaster_event AS
SELECT
    'harvey_2017'::VARCHAR AS event_key,
    'Hurricane Harvey'::VARCHAR AS event_name,
    DATE '2017-08-25' AS loss_window_start,
    DATE '2017-09-10' AS loss_window_end,
    'TX'::VARCHAR AS state_code;

CREATE OR REPLACE TABLE dim_county AS
WITH cleaned AS (
    SELECT DISTINCT
        fips AS county_fips,
        trim(
            regexp_replace(
                name,
                '^(Inland|Coastal|Northern|Southern|Eastern|Western|Lower|Upper) ',
                '',
                'i'
            )
        ) AS county_name
    FROM stg_nws_zone_county
    WHERE length(fips) = 5
),
ranked AS (
    SELECT
        *,
        row_number() OVER (
            PARTITION BY county_fips
            ORDER BY length(county_name), county_name
        ) AS name_rank
    FROM cleaned
)
SELECT county_fips, county_name
FROM ranked
WHERE name_rank = 1;

CREATE OR REPLACE TABLE fct_nfip_claims AS
SELECT
    id::VARCHAR AS claim_id,
    'harvey_2017'::VARCHAR AS event_key,
    try_cast(dateOfLoss AS DATE) AS loss_date,
    countyCode::VARCHAR AS county_fips,
    floodEvent::VARCHAR AS flood_event,
    state::VARCHAR AS state_code,
    reportedCity::VARCHAR AS reported_city,
    reportedZipCode::VARCHAR AS reported_zip_code,
    try_cast(latitude AS DOUBLE) AS latitude,
    try_cast(longitude AS DOUBLE) AS longitude,
    occupancyType::VARCHAR AS occupancy_type,
    primaryResidenceIndicator::VARCHAR AS primary_residence_indicator,
    floodZoneCurrent::VARCHAR AS flood_zone_current,
    foundationType::VARCHAR AS foundation_type,
    try_cast(exteriorWaterDepth AS DOUBLE) AS exterior_water_depth,
    try_cast(interiorWaterDepth AS DOUBLE) AS interior_water_depth,
    try_cast(totalBuildingInsuranceCoverage AS DOUBLE) AS building_coverage,
    try_cast(totalContentsInsuranceCoverage AS DOUBLE) AS contents_coverage,
    coalesce(try_cast(netBuildingPaymentAmount AS DOUBLE), 0) AS net_building_payment,
    coalesce(try_cast(netContentsPaymentAmount AS DOUBLE), 0) AS net_contents_payment,
    coalesce(try_cast(netIccPaymentAmount AS DOUBLE), 0) AS net_icc_payment,
    coalesce(try_cast(netBuildingPaymentAmount AS DOUBLE), 0)
        + coalesce(try_cast(netContentsPaymentAmount AS DOUBLE), 0)
        + coalesce(try_cast(netIccPaymentAmount AS DOUBLE), 0) AS net_payment,
    try_cast(mostRecentPaymentDate AS TIMESTAMP) AS most_recent_payment_at
FROM stg_fema_claims;

CREATE OR REPLACE TABLE bridge_noaa_event_county AS
WITH harvey_episodes AS (
    SELECT DISTINCT episode_id
    FROM stg_noaa_events
    WHERE regexp_matches(
        coalesce(event_narrative, '') || ' ' || coalesce(episode_narrative, ''),
        '(?i)\bharvey\b'
    )
),
harvey_rows AS (
    SELECT n.*
    FROM stg_noaa_events n
    INNER JOIN harvey_episodes h USING (episode_id)
),
direct_counties AS (
    SELECT
        event_id,
        episode_id,
        lpad(state_fips, 2, '0') || lpad(cz_fips, 3, '0') AS county_fips,
        'direct_county'::VARCHAR AS geography_method,
        'not_applicable'::VARCHAR AS zone_name_validation,
        NULL::VARCHAR AS crosswalk_version
    FROM harvey_rows
    WHERE cz_type = 'C'
),
forecast_zones AS (
    SELECT
        n.event_id,
        n.episode_id,
        z.fips AS county_fips,
        'forecast_zone_crosswalk_2026'::VARCHAR AS geography_method,
        CASE
            WHEN upper(trim(regexp_replace(
                n.cz_name,
                '^(Inland|Coastal|Northern|Southern|Eastern|Western|Lower|Upper) ',
                '',
                'i'
            ))) = upper(trim(regexp_replace(
                z.name,
                '^(Inland|Coastal|Northern|Southern|Eastern|Western|Lower|Upper) ',
                '',
                'i'
            ))) THEN 'compatible'
            ELSE 'mismatch'
        END AS zone_name_validation,
        'bp16ap26 (published 2026-04-16)'::VARCHAR AS crosswalk_version
    FROM harvey_rows n
    INNER JOIN stg_nws_zone_county z
        ON z.state = 'TX'
        AND lpad(z.zone, 3, '0') = lpad(n.cz_fips, 3, '0')
    WHERE n.cz_type = 'Z'
)
SELECT * FROM direct_counties
UNION ALL
SELECT * FROM forecast_zones;

CREATE OR REPLACE TABLE mart_county_event AS
WITH claim_summary AS (
    SELECT
        event_key,
        county_fips,
        count(*) AS claim_count,
        round(sum(net_payment), 2) AS total_net_payment,
        round(sum(net_building_payment), 2) AS total_building_payment,
        round(sum(net_contents_payment), 2) AS total_contents_payment,
        round(sum(net_icc_payment), 2) AS total_icc_payment,
        round(avg(net_payment), 2) AS mean_net_payment,
        round(median(net_payment), 2) AS median_net_payment,
        round(avg((net_payment = 0)::INTEGER), 6) AS zero_payment_rate,
        round(avg(exterior_water_depth), 3) AS mean_exterior_water_depth,
        round(avg((exterior_water_depth IS NOT NULL)::INTEGER), 6) AS water_depth_coverage,
        min(loss_date) AS fema_loss_date_min,
        max(loss_date) AS fema_loss_date_max
    FROM fct_nfip_claims
    WHERE county_fips IS NOT NULL AND length(county_fips) = 5
    GROUP BY event_key, county_fips
),
noaa_summary AS (
    SELECT
        b.county_fips,
        count(DISTINCT b.event_id) AS noaa_event_count,
        string_agg(DISTINCT n.event_type, ' | ' ORDER BY n.event_type) AS noaa_event_types,
        string_agg(DISTINCT b.episode_id, ' | ' ORDER BY b.episode_id) AS noaa_episode_ids,
        string_agg(DISTINCT b.event_id, ' | ' ORDER BY b.event_id) AS noaa_event_ids,
        min(try_cast(n.begin_date_time AS TIMESTAMP))::DATE AS noaa_begin_date_min,
        max(try_cast(n.end_date_time AS TIMESTAMP))::DATE AS noaa_end_date_max,
        string_agg(
            DISTINCT nullif(trim(n.event_narrative), ''),
            '\n\n'
        ) FILTER (WHERE nullif(trim(n.event_narrative), '') IS NOT NULL) AS noaa_event_narrative,
        string_agg(
            DISTINCT nullif(trim(n.episode_narrative), ''),
            '\n\n'
        ) FILTER (WHERE nullif(trim(n.episode_narrative), '') IS NOT NULL) AS noaa_episode_narrative,
        string_agg(DISTINCT b.geography_method, ' | ' ORDER BY b.geography_method) AS geography_methods,
        CASE
            WHEN bool_or(b.zone_name_validation = 'mismatch') THEN 'mismatch_present'
            WHEN bool_or(b.geography_method = 'forecast_zone_crosswalk_2026') THEN 'compatible'
            ELSE 'not_applicable'
        END AS zone_name_validation,
        max(b.crosswalk_version) AS crosswalk_version
    FROM bridge_noaa_event_county b
    INNER JOIN stg_noaa_events n USING (event_id, episode_id)
    GROUP BY b.county_fips
)
SELECT
    c.event_key,
    c.county_fips,
    coalesce(d.county_name, 'Unknown') AS county_name,
    c.* EXCLUDE (event_key, county_fips),
    coalesce(n.noaa_event_count, 0) AS noaa_event_count,
    n.noaa_event_types,
    n.noaa_episode_ids,
    n.noaa_event_ids,
    n.noaa_begin_date_min,
    n.noaa_end_date_max,
    n.noaa_event_narrative,
    n.noaa_episode_narrative,
    n.geography_methods,
    n.zone_name_validation,
    CASE
        WHEN n.geography_methods LIKE '%direct_county%' THEN 'named_event_date_direct_county'
        WHEN n.geography_methods LIKE '%forecast_zone%' THEN 'named_event_date_forecast_zone_crosswalk_2026'
        ELSE 'no_harvey_noaa_geography'
    END AS join_method,
    CASE
        WHEN n.geography_methods LIKE '%direct_county%' THEN 'high'
        WHEN n.geography_methods LIKE '%forecast_zone%' THEN 'medium_provisional'
        ELSE 'unmatched'
    END AS confidence_tier,
    coalesce(n.crosswalk_version, 'not_used') AS crosswalk_version
FROM claim_summary c
LEFT JOIN noaa_summary n USING (county_fips)
LEFT JOIN dim_county d USING (county_fips);

CREATE OR REPLACE TABLE warehouse_build_metrics AS
SELECT 'fema_claim_rows' AS metric, count(*)::DOUBLE AS value FROM fct_nfip_claims
UNION ALL
SELECT 'fema_missing_county_rows', count(*)::DOUBLE FROM fct_nfip_claims WHERE county_fips IS NULL
UNION ALL
SELECT 'noaa_event_rows', count(*)::DOUBLE FROM stg_noaa_events
UNION ALL
SELECT 'bridge_rows', count(*)::DOUBLE FROM bridge_noaa_event_county
UNION ALL
SELECT 'county_event_rows', count(*)::DOUBLE FROM mart_county_event;
