"""The Excel model and the Tableau dashboard must agree with the data, and with a second calculation done here."""
import json
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree

import pytest
from openpyxl import load_workbook

from ai import data

ROOT = Path(__file__).resolve().parents[1]
MODEL = ROOT / "reports" / "Campaign_Model.xlsx"
sys.path.insert(0, str(ROOT / "scripts"))


@pytest.fixture(scope="module")
def db():
    return data.connect()


@pytest.fixture(scope="module")
def book():
    return load_workbook(MODEL, data_only=True)


def test_no_formula_error(book):
    values = [cell.value for sheet in book for row in sheet.iter_rows() for cell in row]
    assert not [v for v in values if isinstance(v, str) and v.startswith("#")]


def test_campaign_sheet(book, db):
    ws = book["Campaign"]
    if ws["B12"].value is None:
        pytest.skip("run scripts/recalculate.ps1 to store the answers")
    homes, weeks = db.execute("""select round(avg(n)), avg(days_long) / 7 from (select campaign_id, days_long, count(*) as n
        from marts.dim_campaign join marts.fct_campaign_mailings using (campaign_id) where campaign_type = 'Type A' group by all)""").fetchone()
    effect = json.loads((ROOT / "reports" / "campaign_effect.json").read_text())["difference"]
    cost = homes * 1 + 1000
    assert ws["B12"].value == pytest.approx(cost / (homes * weeks * 0.25))
    for cell, name in (("B9", "low"), ("C9", "gap"), ("D9", "high")):
        assert ws[cell].value == pytest.approx(homes * weeks * effect[name] * 0.25 - cost)


def test_win_back_sheet(book, db):
    ws = book["Win-back"]
    if ws["B9"].value is None:
        pytest.skip("run scripts/recalculate.ps1 to store the answers")
    lost = float(db.execute("select sum(spend_lost) from marts.mart_contact_list where contact_rank <= 100").fetchone()[0])
    assert ws["B9"].value == pytest.approx(lost * 0.2 * 0.5 * 0.25 - 500)
    assert ws["B11"].value == db.execute("select count(*) from marts.mart_contact_list where spend_lost > 200").fetchone()[0]


def test_test_size_matches_the_analysis(book):
    size = json.loads((ROOT / "reports" / "campaign_effect.json").read_text())["test_size"]["households_per_group"]["$5"]
    assert book["Holdout test"]["B10"].value in (size, None)


def test_tableau_data_matches(db):
    pytest.importorskip("tableauhyperapi")
    import build_tableau
    main, _ = build_tableau.rows()
    names = list(build_tableau.HOUSEHOLDS)
    lost = sum(row[names.index("Spend lost")] for row in main)
    slipping = {row[names.index("Household")] for row in main if row[names.index("Slipping")] == "Slipping"}
    homes, total = db.execute("select count(*), sum(spend_lost) from marts.mart_contact_list").fetchone()
    assert len(slipping) == homes and lost == pytest.approx(float(total))


def test_tableau_file_opens_and_its_dashboard_shows_every_sheet():
    with zipfile.ZipFile(ROOT / "tableau" / "Grocery_Customers.twbx") as file:
        assert "Data/Datasources/grocery.hyper" in file.namelist()
        root = ElementTree.fromstring(file.read("Grocery_Customers.twb"))
    sheets = {s.get("name") for s in root.iter("worksheet")}
    assert sheets and sheets <= {z.get("name") for z in root.iter("zone")}
