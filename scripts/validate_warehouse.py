"""Run deterministic integrity checks against the Harvey DuckDB warehouse."""

from __future__ import annotations

from pathlib import Path

import duckdb


DATABASE = Path("data/warehouse/catastrophe_claims.duckdb")
CLAIMS_PARQUET = Path("data/processed/fct_nfip_claims.parquet")
MART_PARQUET = Path("data/processed/mart_county_event.parquet")


def main() -> None:
    connection = duckdb.connect(str(DATABASE), read_only=True)
    try:
        tables = {row[0] for row in connection.execute("SHOW TABLES").fetchall()}
        required = {
            "stg_fema_claims",
            "stg_noaa_events",
            "stg_nws_zone_county",
            "dim_county",
            "dim_disaster_event",
            "fct_nfip_claims",
            "bridge_noaa_event_county",
            "mart_county_event",
            "warehouse_build_metrics",
        }
        assert required <= tables, f"Missing tables: {sorted(required - tables)}"

        assert connection.execute("SELECT count(*) FROM fct_nfip_claims").fetchone()[0] == 91_435
        assert connection.execute(
            "SELECT count(*) FROM fct_nfip_claims WHERE county_fips IS NULL"
        ).fetchone()[0] == 81
        assert connection.execute("SELECT count(*) FROM bridge_noaa_event_county").fetchone()[0] == 208
        assert connection.execute("SELECT count(*) FROM mart_county_event").fetchone()[0] == 69
        assert connection.execute("SELECT sum(claim_count) FROM mart_county_event").fetchone()[0] == 91_354

        confidence = connection.execute(
            """
            SELECT confidence_tier, count(*), sum(claim_count)
            FROM mart_county_event
            GROUP BY confidence_tier
            ORDER BY confidence_tier
            """
        ).fetchall()
        expected = [
            ("high", 39, 84_815),
            ("medium_provisional", 11, 6_474),
            ("unmatched", 19, 65),
        ]
        assert confidence == expected, confidence

        claims_parquet_rows = connection.execute(
            "SELECT count(*) FROM read_parquet(?)", [str(CLAIMS_PARQUET)]
        ).fetchone()[0]
        mart_parquet_rows = connection.execute(
            "SELECT count(*) FROM read_parquet(?)", [str(MART_PARQUET)]
        ).fetchone()[0]
        assert claims_parquet_rows == 91_435
        assert mart_parquet_rows == 69

        print("Warehouse validation passed")
        print(f"- Tables: {len(tables)}")
        print(f"- Claims: {claims_parquet_rows:,}")
        print(f"- NOAA-county bridge rows: 208")
        print(f"- County-event rows: {mart_parquet_rows:,}")
        for tier, counties, claims in confidence:
            print(f"- {tier}: {counties:,} counties / {claims:,} claims")
    finally:
        connection.close()


if __name__ == "__main__":
    main()
