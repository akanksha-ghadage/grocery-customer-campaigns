"""Check that Snowflake gives the same answers as the app's files, which were built on PostgreSQL.

Compares the row count and the money total of every finished table. Exits with an error on any difference.
"""
from decimal import Decimal
from pathlib import Path

import duckdb

from pipeline.load_snowflake import connect

DATA = Path(__file__).resolve().parents[1] / "app" / "data"
MONEY = {"fct_purchase_lines": "spend", "fct_baskets": "spend", "fct_household_month": "spend",
         "mart_household_status": "spend_year", "mart_contact_list": "spend_lost", "mart_household_segments": "spend"}


def compare(run) -> list[str]:
    wrong = []
    for path in sorted(DATA.glob("*.parquet")):
        table = path.stem
        total = f"sum({MONEY[table]})" if table in MONEY else "0"
        ours = duckdb.sql(f"select count(*), {total} from read_parquet('{path.as_posix()}')").fetchone()
        theirs = run(f"select count(*), {total} from marts.{table}").fetchone()
        same = ours[0] == theirs[0] and Decimal(ours[1]) == Decimal(theirs[1])
        print(f"{table:<26}{ours[0]:>10,} rows  {'same' if same else f'DIFFERENT: {ours} here, {theirs} in Snowflake'}")
        if not same:
            wrong.append(table)
    return wrong


if __name__ == "__main__":
    with connect() as connection:
        if compare(connection.cursor().execute):
            raise SystemExit("Snowflake doesn't match.")
