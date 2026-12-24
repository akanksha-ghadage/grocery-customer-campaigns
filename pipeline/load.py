"""Download the Complete Journey tables, check them, and load them into PostgreSQL (schema: raw).

Files are pinned to one commit and checked by SHA-256, so the row counts in the docs stay true.
Everything loads in one transaction: if a count is wrong, the old tables stay as they were.
"""
import hashlib
import os
import urllib.request
from pathlib import Path

import pandas as pd
import psycopg
import pyreadr

COMMIT = "5b5d06192b9856edd04e4d405787af2f2e4a1fef"
BASE = f"https://raw.githubusercontent.com/bradleyboehmke/completejourney/{COMMIT}/data"
DATA = Path(__file__).resolve().parents[1] / "data"
STORE_TIMEZONE = "America/New_York"

# table: (file, SHA-256, expected rows, column types)
TABLES = {
    "purchases": (
        "transactions.rds", "1fa0700033f1e5d9bb6b09e2be063d8d68474d346e95c50f2833e09d083e0007", 1_469_307,
        {"household_id": "text", "store_id": "text", "basket_id": "text", "product_id": "text",
         "quantity": "integer", "sales_value": "numeric(10,2)", "retail_disc": "numeric(10,2)",
         "coupon_disc": "numeric(10,2)", "coupon_match_disc": "numeric(10,2)", "week": "integer",
         "transaction_timestamp": "timestamp"}),
    "products": (
        "products.rda", "a80c6df33623b4af296ae9f317a6647e369db7e8ce7e7baed0e1bf44b9d979e5", 92_331,
        {"product_id": "text", "manufacturer_id": "text", "department": "text", "brand": "text",
         "product_category": "text", "product_type": "text", "package_size": "text"}),
    "demographics": (
        "demographics.rda", "8b80455bc841003b64e47f5e5c2221f6093b995e923d59e72a1f852c7e268980", 801,
        {"household_id": "text", "age": "text", "income": "text", "home_ownership": "text",
         "marital_status": "text", "household_size": "text", "household_comp": "text", "kids_count": "text"}),
    "campaign_descriptions": (
        "campaign_descriptions.rda", "601bd17ea1a6de92cc288f393164813fbaf293b997d44054dcf1f3ebbe8dacee", 27,
        {"campaign_id": "text", "campaign_type": "text", "start_date": "date", "end_date": "date"}),
    "campaigns": (
        "campaigns.rda", "33c7b3dc1bc722d465f97416fb1327c6a9a640190e464c73e354bce8c001a772", 6_589,
        {"campaign_id": "text", "household_id": "text"}),
    "coupons": (
        "coupons.rda", "4d87effce5b8813c0934b581a83292707347577743320ca746878de89cc16f34", 116_204,
        {"coupon_upc": "text", "product_id": "text", "campaign_id": "text"}),
    "coupon_redemptions": (
        "coupon_redemptions.rda", "4b68148175ed19300bb2615d68d1a0300a5f971db3240819ab5d92e5919e1598", 2_102,
        {"household_id": "text", "coupon_upc": "text", "campaign_id": "text", "redemption_date": "date"}),
}


def download(name: str, sha256: str) -> Path:
    DATA.mkdir(exist_ok=True)
    path = DATA / name
    if not path.exists():
        urllib.request.urlretrieve(f"{BASE}/{name}", path)
    found = hashlib.sha256(path.read_bytes()).hexdigest()
    if found != sha256:
        raise SystemExit(f"{name}: checksum is {found}, expected {sha256}. Delete it and run again.")
    return path


def to_store_time(times: pd.Series) -> pd.Series:
    """pyreadr returns UTC. The shops' own clock is what matters for days and months."""
    return times.dt.tz_localize("UTC").dt.tz_convert(STORE_TIMEZONE).dt.tz_localize(None)


def read(path: Path, types: dict) -> pd.DataFrame:
    frame = next(iter(pyreadr.read_r(str(path)).values()))
    if list(frame.columns) != list(types):
        raise SystemExit(f"{path.name}: unexpected columns {list(frame.columns)}")
    for column, kind in types.items():
        if kind == "timestamp":
            frame[column] = to_store_time(frame[column])
        elif kind == "integer":
            whole = frame[column].astype("int64")
            if (whole != frame[column]).any():
                raise SystemExit(f"{path.name}: {column} has fractions")
            frame[column] = whole
    return frame


def main() -> None:
    # Connection details come from PGHOST, PGPORT, PGDATABASE, PGUSER and PGPASSWORD.
    with psycopg.connect(host=os.getenv("PGHOST", "localhost"), dbname=os.getenv("PGDATABASE", "grocery"),
                         user=os.getenv("PGUSER", "grocery"), password=os.getenv("PGPASSWORD", "grocery")) as db:
        db.execute("create schema if not exists raw")
        for table, (file, sha256, expected, types) in TABLES.items():
            frame = read(download(file, sha256), types)
            db.execute(f"drop table if exists raw.{table} cascade")
            db.execute(f"create table raw.{table} ({', '.join(f'{c} {t}' for c, t in types.items())})")
            with db.cursor().copy(f"copy raw.{table} from stdin with (format csv)") as copy:
                copy.write(frame.to_csv(index=False, header=False))
            loaded = db.execute(f"select count(*) from raw.{table}").fetchone()[0]
            if loaded != expected:
                raise SystemExit(f"{table}: loaded {loaded:,} rows, expected {expected:,}")
            print(f"{table:<22}{loaded:>10,} rows")


if __name__ == "__main__":
    main()
