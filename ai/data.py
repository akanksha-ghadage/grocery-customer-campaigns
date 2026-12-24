"""Read-only access to the app's copy of the marts."""
from pathlib import Path

import duckdb

DATA = Path(__file__).resolve().parents[1] / "app" / "data"


def connect(folder: Path = DATA) -> duckdb.DuckDBPyConnection:
    db = duckdb.connect()
    db.execute("create schema marts")
    for path in sorted(folder.glob("*.parquet")):
        db.execute(f"create table marts.{path.stem} as select * from read_parquet('{path}')")
    # After loading, block files, network and settings changes for the rest of the session.
    db.execute("set enable_external_access = false")
    db.execute("set lock_configuration = true")
    return db
