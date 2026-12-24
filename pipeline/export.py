"""Copy the marts from PostgreSQL into small files for the web app (app/data/*.parquet).

The app reads these files with DuckDB, so the public demo needs no hosted database or password.
"""
import os
import tempfile
from pathlib import Path

import duckdb
import psycopg

OUT = Path(__file__).resolve().parents[1] / "app" / "data"
TABLES = {
    "dim_campaign": "*", "dim_household": "*", "dim_product": "product_id, department, product_category, brand",
    "fct_baskets": "basket_id, household_id, purchase_date, spend",
    "fct_purchase_lines": "household_id, product_id, purchase_date, spend, coupon_discount",
    "fct_household_month": "household_id, month_start, baskets, spend",
    "fct_campaign_mailings": "*", "mart_household_status": "*", "mart_household_segments": "*", "mart_contact_list": "*",
}


TYPES = {"numeric": "decimal(18,6)", "text": "varchar", "boolean": "boolean", "date": "date"}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    duck = duckdb.connect()
    with psycopg.connect(host=os.getenv("PGHOST", "localhost"), dbname=os.getenv("PGDATABASE", "grocery"),
                         user=os.getenv("PGUSER", "grocery"), password=os.getenv("PGPASSWORD", "grocery")) as pg, \
            tempfile.TemporaryDirectory() as folder:
        for table, columns in TABLES.items():
            kinds = dict(pg.execute("select column_name, data_type from information_schema.columns "
                                    "where table_schema = 'marts' and table_name = %s order by ordinal_position",
                                    [table]).fetchall())
            names = list(kinds) if columns == "*" else columns.split(", ")
            types = {name: TYPES.get(kinds[name], "bigint") for name in names}
            text = Path(folder) / f"{table}.csv"
            with text.open("wb") as file, pg.cursor().copy(
                    f"copy (select {', '.join(names)} from marts.{table}) to stdout with (format csv)") as copy:
                for block in copy:
                    file.write(block)
            path = OUT / f"{table}.parquet"
            duck.execute(f"copy (select * from read_csv('{text}', header=false, columns={types}) order by all) "
                         f"to '{path}' (format parquet, compression zstd)")
            print(f"{table:<26}{path.stat().st_size / 1e6:6.1f} MB")


if __name__ == "__main__":
    main()
