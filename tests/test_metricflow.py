"""The app builds SQL from the same YAML as dbt's own engine, MetricFlow. Both must give the same numbers.

Needs PostgreSQL with the marts built, so it is skipped where PGHOST isn't set.
"""
import csv
import os
import subprocess
from pathlib import Path

import pytest

from ai import data
from ai.analyst import Analyst
from ai.catalog import Plan

DBT = Path(__file__).resolve().parents[1] / "dbt"
pytestmark = pytest.mark.skipif(not os.getenv("PGHOST"), reason="needs PostgreSQL")

CASES = [
    (["total_spend", "coupon_discount"], "department", "product__department"),
    (["spend_per_basket", "active_households"], "segment", "household__segment"),
    (["slipping_share", "spend_lost_to_slipping"], "age_band", "household__age_band"),
    (["coupon_use_rate", "campaign_mailings"], "campaign_type", "campaign__campaign_type"),
]


@pytest.mark.parametrize("metrics, split, mf_split", CASES, ids=[c[1] for c in CASES])
def test_same_numbers_as_metricflow(tmp_path, metrics, split, mf_split):
    out = tmp_path / "out.csv"
    subprocess.run(["mf", "query", "--metrics", ",".join(metrics), "--group-by", mf_split, "--csv", str(out)],
                   cwd=DBT, env=os.environ | {"DBT_PROFILES_DIR": str(DBT)}, check=True, capture_output=True)
    with out.open() as file:
        theirs = {row[mf_split]: [float(row[m]) for m in metrics] for row in csv.DictReader(file)}
    ours = {row[0]: [float(v) for v in row[1:]] for row in Analyst(data.connect()).run(Plan(metrics, [split])).rows}
    assert ours.keys() == theirs.keys()
    for key in ours:
        assert ours[key] == pytest.approx(theirs[key], rel=1e-9)
