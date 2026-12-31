# Grocery customers and campaigns

**[Open the live app](https://grocery-customer-campaigns.streamlit.app)**

**Question.** Which customers of a grocery chain are cutting their spending, and which coupon campaigns are worth repeating?

**Answer.** 503 of 2,280 households (22%) cut their spending by more than half, a loss of $164,120. Contact the first 100 on
the list, who account for 55% of it. Past campaigns can't be shown to have raised spending: households sent them were
already spending more before anything was sent. Test the next campaign with a random holdout group.

[Read the one-page recommendation](reports/recommendation.md) · [Summary workbook](reports/Grocery_Summary.xlsx) ·
[Campaign money model](reports/Campaign_Model.xlsx) · [Tableau dashboard](tableau/Grocery_Customers.twbx) ·
[Methods](docs/methods.md) · [Data notes](docs/data_notes.md)

## How it fits together

1. `pipeline/load.py` downloads seven tables (1.69 million rows), checks them and loads them into PostgreSQL.
2. dbt cleans them (`staging`), then builds the tables for analysis (`marts`).
3. 14 metrics are defined once in [`metrics.yml`](dbt/models/metrics/metrics.yml), so every report gives the same number.
4. 48 data tests run on every build. One of them checks that every model adds up to the source, $4,596,039.58, to the cent.
5. `analysis/campaign_effect.py` compares households sent each campaign with similar ones that weren't, then repeats the
   comparison for the weeks before the campaign as a check on the method.
6. A Streamlit app, a Power BI report, a Tableau dashboard and an Excel workbook show the results.
7. An Excel model works out what a campaign must earn to pay for itself.
8. Every Monday, GitHub Actions rebuilds the database from the source and runs all the tests.

![Tableau dashboard](tableau/dashboard.png)

## Does a campaign pay for itself?

With a 25% margin, $1 to mail each household and $1,000 to set up, a Type A campaign needs **$1.17 extra a week from each
household** to break even. The data's estimate is $1.65, but the range runs from −$1.05 to $4.38, so a loss is possible.
The three costs are assumptions. Change them in the [model](reports/Campaign_Model.xlsx) and every answer updates.

## Run it on AWS and Snowflake

The same dbt models are written to run on Snowflake too, loaded from S3. A final check compares every table's row count and total with
PostgreSQL. So far this is tested with local stand-ins only and hasn't run on real accounts yet. See [cloud setup](docs/cloud_setup.md).

## The AI analyst

The app has an AI analyst, but the AI never writes SQL or types a number.

1. A small, fast Gemini model reads the question and fills in a form: metric, split, filters.
2. Code checks the form against the dbt metric definitions and builds the SQL. If the check fails, a stronger model gets one
   try with the reason.
3. Code runs the SQL and writes the answer. The app shows the metric's definition and the SQL.

Questions about meaning, such as "how do you decide a household is slipping?", use a small RAG step: the app searches the
project's own notes, and the AI must cite the passage it used. Without a valid citation, the passage is shown instead.

The [40 test questions](ai/questions.json) and their answers were written before the AI. The number answers come from separate
SQL on the raw tables. `python -m ai.evaluate` scores the AI and saves every answer, right or wrong.

| Test | Right |
|---|---|
| 40 questions, first run | 24 |
| 40 questions, after the fix | 39 |
| 14 fresh questions, written before the fix | 13 |

In the first run the AI left out filters, so a question about produce got the total for the whole shop. The form now requires
every field. Two answers are still wrong: it wouldn't say whether the 2017 dates are real, and it named "Not known" as the
age band that spent the most. Every answer is in [reports](reports).

## The finished tables

| Table | One row per |
| --- | --- |
| `fct_purchase_lines` | product in a basket |
| `fct_baskets` | shopping trip |
| `fct_household_month` | household and month, including months with no purchase |
| `fct_campaign_mailings` | household and campaign it was sent |
| `mart_household_status` | household, with its change in spending |
| `mart_household_segments` | household, with its customer group |
| `mart_contact_list` | slipping household, most spend lost first |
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

The build should end with `PASS=66 WARN=1 ERROR=0`. The warning is a known gap in the source, explained in the data notes.

To rebuild everything after that, from the main folder:

```bash
pip install -r requirements-dev.txt
python analysis/campaign_effect.py
python pipeline/export.py          # copies the finished tables into app/data for the app
python scripts/build_powerbi.py
python scripts/build_excel.py
python scripts/build_campaign_model.py
pwsh scripts/recalculate.ps1       # Windows with Excel: stores the answers in both workbooks
python scripts/build_tableau.py
python -m pytest
streamlit run app/streamlit_app.py # the app alone needs only app/requirements.txt, no database
```

For the AI, copy `.streamlit/secrets.example.toml` to `.streamlit/secrets.toml` and add a Gemini key.

For Power BI, open `powerbi/GroceryCampaigns.pbip` in Power BI Desktop and press Refresh. It reads its data from this
repository's web address.

## Read before quoting a number

The dates are relabelled, the households are frequent shoppers, and campaigns weren't sent at random.
See [docs/data_notes.md](docs/data_notes.md).

## Licence

Code is under the [MIT licence](LICENSE). The source data keeps its own licence.
