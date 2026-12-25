"""The cloud scripts, tested without any cloud account: moto stands in for S3, sqlglot reads the Snowflake SQL."""
import io
import subprocess
from decimal import Decimal
from pathlib import Path

import pytest

boto3 = pytest.importorskip("boto3")
moto = pytest.importorskip("moto")
sqlglot = pytest.importorskip("sqlglot")
pq = pytest.importorskip("pyarrow.parquet")

from pipeline import load, load_snowflake, to_s3

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.skipif(not (ROOT / "data" / "campaigns.rda").exists(), reason="needs pipeline/load.py to have run")
def test_files_reach_s3_with_every_row_and_cent(monkeypatch):
    for name, value in {"AWS_ACCESS_KEY_ID": "test", "AWS_SECRET_ACCESS_KEY": "test", "AWS_DEFAULT_REGION": "us-east-1",
                        "S3_BUCKET": "test-bucket"}.items():
        monkeypatch.setenv(name, value)
    with moto.mock_aws():
        s3 = boto3.client("s3")
        s3.create_bucket(Bucket="test-bucket")
        to_s3.main()
        for table, (_, _, expected, types) in load.TABLES.items():
            body = s3.get_object(Bucket="test-bucket", Key=f"raw/{table}/{table}.parquet")["Body"].read()
            found = pq.read_table(io.BytesIO(body))
            assert found.num_rows == expected and found.column_names == list(types)
            if table == "purchases":
                assert sum(v for v in found["sales_value"].to_pylist()) == Decimal("4596039.58")


class FakeSnowflake:
    """Records what is run and answers every count with a chosen number."""

    def __init__(self, count):
        self.count, self.ran = count, []

    def cursor(self):
        return self

    def execute(self, sql):
        self.ran.append(sql)
        return self

    def fetchone(self):
        return [self.count]


def test_a_short_load_never_replaces_the_old_table():
    db = FakeSnowflake(count=5)
    with pytest.raises(SystemExit, match="old table is unchanged"):
        load_snowflake.load(db)
    assert not any("clone" in sql for sql in db.ran)


def test_every_load_statement_is_valid_snowflake_sql(monkeypatch):
    monkeypatch.setattr(load_snowflake, "TABLES", {"campaigns": load.TABLES["campaigns"]})
    db = FakeSnowflake(count=6_589)
    load_snowflake.load(db)
    for sql in db.ran:
        sqlglot.parse_one(sql, read="snowflake")
    assert any("clone" in sql for sql in db.ran)


def test_no_model_uses_sql_that_only_postgresql_has():
    only_postgres = ("filter (where", "bool_or(", "generate_series(", "isodow", "::float8")
    for model in (ROOT / "dbt" / "models").rglob("*.sql"):
        text = model.read_text().lower()
        assert not [word for word in only_postgres if word in text], model.name


def test_no_secrets_in_the_repository():
    files = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split()
    assert not [f for f in files if f.endswith((".p8", ".pem", ".env"))]
