# Grocery customers and campaigns

**Question.** Which customers of a grocery chain are cutting their spending, and which coupon campaigns are worth repeating?

**Status.** Step 1 of 5 is done: the database, dbt models, metric definitions and data checks. The analysis,
Power BI report and AI analyst come next.

**First number.** 503 of the 2,280 households that shopped in January to March (22%) spent less than half as much in
October to December, and 101 of them stopped completely.

## How it fits together

1. `pipeline/load.py` downloads seven tables (1.69 million rows), checks them and loads them into PostgreSQL.
2. dbt cleans them (`staging`), then builds the tables for analysis (`marts`).
3. 13 metrics are defined once in [`metrics.yml`](dbt/models/metrics/metrics.yml), so every report gives the same number.
4. 41 data tests run on every build. One of them checks that every model adds up to the source, $4,596,039.58, to the cent.

| Table | One row per |
| --- | --- |
| `fct_purchase_lines` | product in a basket |
| `fct_baskets` | shopping trip |
| `fct_household_month` | household and month, including months with no purchase |
| `fct_campaign_mailings` | household and campaign it was sent |
| `mart_household_status` | household, with its change in spending |
| `dim_household`, `dim_product`, `dim_campaign`, `dim_date` | household, product, campaign, day |

## Run it

Needs Python 3.13 and Docker.

```bash
docker compose up -d
pip install -r requirements.txt
python pipeline/load.py
cd dbt
export DBT_PROFILES_DIR=.        # PowerShell: $env:DBT_PROFILES_DIR = "."
dbt build
mf query --metrics slipping_share,coupon_use_rate
```

The build should end with `PASS=57 WARN=1 ERROR=0`. The warning is a known gap in the source, explained in the data notes.

## Read before quoting a number

The dates are relabelled, the households are frequent shoppers, and campaigns weren't sent at random.
See [docs/data_notes.md](docs/data_notes.md).
