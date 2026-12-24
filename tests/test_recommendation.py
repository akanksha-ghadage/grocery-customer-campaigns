"""The numbers written in the recommendation must still match the data."""
import json
from pathlib import Path

import pytest

from ai import data

ROOT = Path(__file__).resolve().parents[1]
TEXT = " ".join((ROOT / "reports" / "recommendation.md").read_text().split())


@pytest.fixture(scope="module")
def db():
    return data.connect()


def test_slipping_numbers(db):
    comparable, slipping, stopped, lost, doubled = db.execute("""
        select count(*) filter (where is_comparable), count(*) filter (where is_slipping), count(*) filter (where status = 'Stopped'),
               sum(spend_jan_mar - spend_oct_dec) filter (where is_slipping),
               count(*) filter (where is_comparable and spend_oct_dec > 2 * spend_jan_mar) from marts.mart_household_status""").fetchone()
    assert f"{slipping} of {comparable:,} households ({slipping / comparable:.0%})" in TEXT
    assert f"${lost:,.0f}. {stopped} of them stopped" in TEXT
    assert f"{doubled} households more than doubled" in TEXT


def test_trips_and_baskets(db):
    t1, t2, b1, b2 = db.execute("""
        select sum(baskets) filter (where month_start < '2017-04-01') / count(distinct household_id),
               sum(baskets) filter (where month_start >= '2017-10-01') / count(distinct household_id),
               sum(spend) filter (where month_start < '2017-04-01') / sum(baskets) filter (where month_start < '2017-04-01'),
               sum(spend) filter (where month_start >= '2017-10-01') / sum(baskets) filter (where month_start >= '2017-10-01')
        from marts.fct_household_month join marts.mart_household_status using (household_id) where is_slipping""").fetchone()
    assert f"{t1:.1f} trips each in January to March and {t2:.1f} in October to December, a drop of {1 - t2 / t1:.0%}" in TEXT
    assert f"from ${b1:.2f} to ${b2:.2f}" in TEXT


def test_every_large_department_fell_by_more_than_half(db):
    rows = db.execute("""
        select sum(l.spend) filter (where purchase_date < '2017-04-01') as before, sum(l.spend) filter (where purchase_date >= '2017-10-01') as after
        from marts.fct_purchase_lines l join marts.dim_product using (product_id) join marts.mart_household_status using (household_id)
        where is_slipping group by department order by before desc nulls last limit 10""").fetchall()
    assert all(after < before / 2 for before, after in rows)


def test_campaign_numbers(db):
    effect = json.loads((ROOT / "reports" / "campaign_effect.json").read_text())
    during, before, gap = (effect[k] for k in ("during_campaign", "before_campaign", "difference"))
    assert f"${during['gap']:.2f} a week more" in TEXT and f"${before['gap']:.2f} a week more" in TEXT
    assert f"${gap['gap']:.2f} could be chance (95% range: −${-gap['low']:.2f} to ${gap['high']:.2f}, over {effect['campaigns_compared']}" in TEXT
    assert f"About {effect['test_size']['households_per_group']['$5']} households" in TEXT
    rates = [r[0] for r in db.execute("""select avg(used_a_coupon::int) from marts.fct_campaign_mailings
                                         join marts.dim_campaign using (campaign_id) group by campaign_type order by campaign_type""").fetchall()]
    assert f"{rates[0]:.1%} of Type A mailings, against {rates[1]:.1%} for Type B and {rates[2]:.1%} for Type C" in TEXT
