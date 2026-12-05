"""Build the local DuckDB warehouse and compressed Parquet model inputs."""

from __future__ import annotations

import argparse
from pathlib import Path

import duckdb


FEMA_INPUT = Path("data/raw/openfema/nfip_claims_tx_harvey_2017.jsonl")
NOAA_INPUT = Path("data/raw/noaa/storm_events_tx_harvey_2017.csv")
NWS_INPUT = Path("data/raw/nws/bp16ap26_zone_county.dbx")
DATABASE_OUTPUT = Path("data/warehouse/catastrophe_claims.duckdb")
CLAIMS_PARQUET = Path("data/processed/fct_nfip_claims.parquet")
MART_PARQUET = Path("data/processed/mart_county_event.parquet")
TRANSFORM_SQL = Path("sql/warehouse.sql")


def sql_string(path: Path) -> str:
    return "'" + path.resolve().as_posix().replace("'", "''") + "'"


def ensure_inputs() -> None:
    missing = [path for path in (FEMA_INPUT, NOAA_INPUT, NWS_INPUT, TRANSFORM_SQL) if not path.exists()]
    if missing:
        formatted = ", ".join(str(path) for path in missing)
        raise FileNotFoundError(f"Missing warehouse input(s): {formatted}")


def build(database: Path) -> None:
    ensure_inputs()
    database.parent.mkdir(parents=True, exist_ok=True)
    CLAIMS_PARQUET.parent.mkdir(parents=True, exist_ok=True)
    temporary_database = database.with_suffix(f"{database.suffix}.tmp")
    if temporary_database.exists():
        temporary_database.unlink()

    connection = duckdb.connect(str(temporary_database))
    try:
        connection.execute("PRAGMA threads=4")
        connection.execute(
            f"""
            CREATE OR REPLACE TABLE stg_fema_claims AS
            SELECT *
            FROM read_json_auto(
                {sql_string(FEMA_INPUT)},
                format='newline_delimited',
                union_by_name=true
            )
            """
        )
        connection.execute(
            f"""
            CREATE OR REPLACE TABLE stg_noaa_events AS
            SELECT *
            FROM read_csv_auto(
                {sql_string(NOAA_INPUT)},
                header=true,
                all_varchar=true,
                normalize_names=true
            )
            """
        )
        connection.execute(
            f"""
            CREATE OR REPLACE TABLE stg_nws_zone_county AS
            SELECT *
            FROM read_csv(
                {sql_string(NWS_INPUT)},
                delim='|',
                header=false,
                columns={{
                    'state':'VARCHAR', 'zone':'VARCHAR', 'cwa':'VARCHAR',
                    'name':'VARCHAR', 'state_zone':'VARCHAR', 'county':'VARCHAR',
                    'fips':'VARCHAR', 'time_zone':'VARCHAR', 'fe_area':'VARCHAR',
                    'latitude':'VARCHAR', 'longitude':'VARCHAR'
                }},
                null_padding=true,
                ignore_errors=true
            )
            """
        )
        connection.execute(TRANSFORM_SQL.read_text(encoding="utf-8"))
        connection.execute(
            f"COPY fct_nfip_claims TO {sql_string(CLAIMS_PARQUET)} (FORMAT PARQUET, COMPRESSION ZSTD)"
        )
        connection.execute(
            f"COPY mart_county_event TO {sql_string(MART_PARQUET)} (FORMAT PARQUET, COMPRESSION ZSTD)"
        )
        connection.execute("CHECKPOINT")

        print("Warehouse metrics")
        for metric, value in connection.execute(
            "SELECT metric, value FROM warehouse_build_metrics ORDER BY metric"
        ).fetchall():
            print(f"- {metric}: {value:,.0f}")
    finally:
        connection.close()

    temporary_database.replace(database)
    print(f"Wrote DuckDB warehouse to {database}")
    print(f"Wrote claims Parquet to {CLAIMS_PARQUET}")
    print(f"Wrote county-event Parquet to {MART_PARQUET}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--database", type=Path, default=DATABASE_OUTPUT)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    build(args.database)


if __name__ == "__main__":
    main()
