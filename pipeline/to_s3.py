"""Check the source tables and put them in S3 as Parquet files: s3://<bucket>/raw/<table>/<table>.parquet.

Uses the same download, checksum and row count checks as load.py. Set S3_BUCKET first. AWS sign-in
comes from the usual place (`aws configure` or `aws login`), never from this repository.
"""
import io
import os

import boto3
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from pipeline.load import TABLES, download, read

ARROW = {"text": pa.string(), "integer": pa.int64(), "numeric(10,2)": pa.decimal128(10, 2), "date": pa.date32(),
         "timestamp": pa.timestamp("us")}


def to_parquet(frame: pd.DataFrame, types: dict) -> bytes:
    frame = frame.copy()
    for column, kind in types.items():
        if kind == "numeric(10,2)":  # exact cents, so totals still match to the cent
            frame[column] = frame[column].map(lambda v: None if pd.isna(v) else f"{v:.2f}").astype("string")
    table = pa.Table.from_pandas(frame, preserve_index=False)
    columns = [table[c].cast(pa.string()).cast(ARROW[k]) if k == "numeric(10,2)" else table[c].cast(ARROW[k])
               for c, k in types.items()]
    out = io.BytesIO()
    pq.write_table(pa.table(columns, names=list(types)), out, compression="zstd")
    return out.getvalue()


def main() -> None:
    bucket, s3 = os.environ["S3_BUCKET"], boto3.client("s3")
    for table, (file, sha256, expected, types) in TABLES.items():
        frame = read(download(file, sha256), types)
        if len(frame) != expected:
            raise SystemExit(f"{table}: read {len(frame):,} rows, expected {expected:,}")
        body = to_parquet(frame, types)
        s3.put_object(Bucket=bucket, Key=f"raw/{table}/{table}.parquet", Body=body)
        print(f"{table:<22}{len(frame):>10,} rows {len(body) / 1e6:6.1f} MB")


if __name__ == "__main__":
    main()
