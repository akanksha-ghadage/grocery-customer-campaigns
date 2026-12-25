"""Copy the Parquet files from S3 into Snowflake (schema: raw) and check every row count.

Run cloud/snowflake_setup.sql once and pipeline/to_s3.py first. Each table is loaded under a
temporary name and swapped in only if its count is right, so a bad load can't replace good data.
"""
import os

import snowflake.connector

from pipeline.load import TABLES


def connect():
    return snowflake.connector.connect(
        account=os.environ["SNOWFLAKE_ACCOUNT"], user=os.getenv("SNOWFLAKE_USER", "GROCERY_LOADER"),
        private_key_file=os.environ["SNOWFLAKE_PRIVATE_KEY_PATH"], role="GROCERY_ROLE", warehouse="GROCERY_WH",
        database="GROCERY", schema="RAW")


def load(db) -> None:
    run = db.cursor().execute
    for table, (_, _, expected, types) in TABLES.items():
        columns = ", ".join(f"{name} {kind}" for name, kind in types.items())
        run(f"create or replace table raw.{table}_new ({columns})")
        run(f"copy into raw.{table}_new from @raw.landing/{table}/ match_by_column_name = case_insensitive")
        loaded = run(f"select count(*) from raw.{table}_new").fetchone()[0]
        if loaded != expected:
            raise SystemExit(f"{table}: loaded {loaded:,} rows, expected {expected:,}. The old table is unchanged.")
        run(f"create or replace table raw.{table} clone raw.{table}_new")
        run(f"drop table raw.{table}_new")
        print(f"{table:<22}{loaded:>10,} rows")


if __name__ == "__main__":
    with connect() as connection:
        load(connection)
