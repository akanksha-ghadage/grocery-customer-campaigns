"""Did households spend more because they were sent a campaign?

For each campaign, households that were sent it are compared with similar households that weren't
sent any campaign at that time. "Similar" means the same spending band in each of the two
four-week blocks before the start. The comparison also adjusts for exact earlier spend and trips.

The same comparison is then run on the eight weeks BEFORE each campaign began. Nothing was sent
yet, so a fair comparison should find no gap there. If it does, the method is picking up
differences between the households, not the effect of the campaign.

Needs the marts in PostgreSQL. Writes reports/campaign_effect.csv and reports/campaign_effect.json.
"""
import json
import os
from pathlib import Path

import numpy as np
import pandas as pd
import psycopg
import statsmodels.api as sm

REPORTS = Path(__file__).resolve().parents[1] / "reports"
DAYS, WEEKS_BEFORE = 365, 8
SHIFT = 7 * WEEKS_BEFORE
BANDS = [-1, 10, 20, 35, 50, 75, 100, 150, np.inf]  # dollars per week
MIN_SENT, RESAMPLES, SEED = 20, 300, 8451


def load():
    with psycopg.connect(host=os.getenv("PGHOST", "localhost"), dbname=os.getenv("PGDATABASE", "grocery"),
                         user=os.getenv("PGUSER", "grocery"), password=os.getenv("PGPASSWORD", "grocery")) as db:
        def table(sql):
            rows = db.execute(sql)
            return pd.DataFrame(rows.fetchall(), columns=[c.name for c in rows.description])
        homes = table("select household_id from marts.dim_household order by 1").household_id
        baskets = table("select household_id, purchase_date - date '2017-01-01' as day, spend::float8 as spend from marts.fct_baskets")
        campaigns = table("""select campaign_id, campaign_type, start_date - date '2017-01-01' as first,
                                    end_date - date '2017-01-01' as last from marts.dim_campaign""").set_index("campaign_id")
        mailings = table("select campaign_id, household_id from marts.fct_campaign_mailings")
    place = {home: i for i, home in enumerate(homes)}
    spend, trips = np.zeros((len(homes), DAYS)), np.zeros((len(homes), DAYS))
    rows = baskets.household_id.map(place).to_numpy(), baskets.day.to_numpy(dtype=int)
    np.add.at(spend, rows, baskets.spend.to_numpy())
    np.add.at(trips, rows, 1)
    sent = {c: np.zeros(len(homes), dtype=bool) for c in campaigns.index}
    for campaign, home in mailings.itertuples(index=False):
        sent[campaign][place[home]] = True
    return spend, trips, campaigns, sent


def matched(spend, trips, campaigns, sent, campaign, before_start=False):
    """Matched households for one campaign, or None if the data can't support a comparison."""
    first, last = int(campaigns["first"][campaign]), int(campaigns["last"][campaign])
    if before_start:
        first, last = first - SHIFT, min(last - SHIFT, first - 1)
    if first < SHIFT or last >= DAYS:
        return None
    others = [c for c in campaigns.index if c != campaign
              and campaigns["first"][c] <= last and campaigns["last"][c] >= first - SHIFT]
    other_sent = np.any([sent[c] for c in others], axis=0) if others else np.zeros(len(spend), dtype=bool)
    frame = pd.DataFrame({
        "home": np.arange(len(spend)), "sent": sent[campaign].astype(int),
        "block1": spend[:, first - 56:first - 28].sum(1) / 4, "block2": spend[:, first - 28:first].sum(1) / 4,
        "trips": trips[:, first - 56:first].sum(1) / 8,
        "weekly_spend": spend[:, first:last + 1].sum(1) / ((last - first + 1) / 7)})
    frame = frame[((frame.sent == 1) | ~other_sent) & (frame.block1 + frame.block2 > 0)]
    band = pd.cut(frame.block1, BANDS, labels=False) * 10 + pd.cut(frame.block2, BANDS, labels=False)
    count = frame.groupby(band).sent.agg(["sum", "size"])
    usable = count[(count["sum"] > 0) & (count["size"] > count["sum"])]
    keep = band.isin(usable.index)
    frame, band = frame[keep].copy(), band[keep]
    ratio = usable["sum"] / (usable["size"] - usable["sum"])
    frame["weight"] = np.where(frame.sent == 1, 1.0, band.map(ratio))
    return frame if frame.sent.sum() >= MIN_SENT else None


def fit(frame, **options):
    x = frame[["sent", "block1", "block2", "trips"]].assign(const=1.0)
    return sm.WLS(frame.weekly_spend, x, weights=frame.weight).fit(**options)


def pooled(frames, weights=None):
    """Average gap over campaigns. Household weights allow resampling whole households."""
    gaps, sizes = [], []
    for frame in frames:
        w = frame.weight.to_numpy() * (1 if weights is None else weights[frame.home.to_numpy()])
        x = np.column_stack([frame.sent, frame.block1, frame.block2, frame.trips, np.ones(len(frame))])
        root = np.sqrt(w)[:, None]
        gaps.append(np.linalg.lstsq(x * root, frame.weekly_spend.to_numpy() * root[:, 0], rcond=None)[0][0])
        sizes.append((w * frame.sent).sum())
    return float(np.average(gaps, weights=sizes))


def main():
    data = load()
    campaigns = data[2]
    rows, during, before = [], [], []
    for campaign in sorted(campaigns.index, key=int):
        actual, placebo = matched(*data, campaign), matched(*data, campaign, before_start=True)
        row = {"campaign_id": campaign, "campaign_type": campaigns.campaign_type[campaign],
               "households_sent": int(data[3][campaign].sum())}
        for name, frame in (("during", actual), ("before", placebo)):
            if frame is None:
                continue
            result = fit(frame, cov_type="HC1")
            low, high = result.conf_int().loc["sent"]
            row |= {f"{name}_matched_sent": int(frame.sent.sum()), f"{name}_matched_not_sent": int((frame.sent == 0).sum()),
                    f"{name}_gap": result.params["sent"], f"{name}_low": low, f"{name}_high": high}
        rows.append(row)
        if actual is not None and placebo is not None:
            during.append(actual)
            before.append(placebo)

    # Resample households, not rows: one household appears in several campaigns.
    rng, homes = np.random.default_rng(SEED), len(data[0])
    draws = np.array([(pooled(during, w), pooled(before, w)) for w in
                      (rng.multinomial(homes, np.full(homes, 1 / homes)).astype(float) for _ in range(RESAMPLES))])
    draws = np.column_stack([draws, draws[:, 0] - draws[:, 1]])
    point = [pooled(during), pooled(before)]
    point.append(point[0] - point[1])
    low, high = np.percentile(draws, [2.5, 97.5], axis=0)
    summary = {name: {"gap": round(p, 2), "low": round(l, 2), "high": round(h, 2)}
               for name, p, l, h in zip(("during_campaign", "before_campaign", "difference"), point, low, high)}
    summary["campaigns_compared"] = len(during)

    # Size of a proper test: 80% power, 5% two-sided, for weekly spend adjusted for earlier spend.
    frame = matched(*data, "18")
    residual = frame.weekly_spend - fit(frame).fittedvalues
    spread = float(np.sqrt(np.average(residual ** 2, weights=frame.weight)))
    summary["test_size"] = {"weekly_spend_spread": round(spread, 2), "households_per_group": {
        f"${gain}": int(np.ceil(2 * (1.959964 + 0.841621) ** 2 * spread ** 2 / gain ** 2)) for gain in (3, 5, 10)}}

    REPORTS.mkdir(exist_ok=True)
    table = pd.DataFrame(rows)
    whole = [c for c in table if "matched" in c]
    table[whole] = table[whole].astype("Int64")
    table.round(2).to_csv(REPORTS / "campaign_effect.csv", index=False)
    (REPORTS / "campaign_effect.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(table.round(2).to_string(index=False))
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
