"""Write the Power BI project (PBIP: TMDL model + PBIR report) under powerbi/, with its data files.

    python scripts/build_powerbi.py [--source FOLDER_OR_URL]

Reads app/data/*.parquet, so the report and the app show the same numbers. Open powerbi/GroceryCampaigns.pbip in
Power BI Desktop and press Refresh. The Source parameter says where the CSVs are: a web address or a local folder.
"""
from __future__ import annotations

import argparse
import json
import shutil
import uuid
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "powerbi"
NAME = "GroceryCampaigns"
SOURCE = "https://raw.githubusercontent.com/akanksha-ghadage/grocery-customer-campaigns/main/powerbi/data/"
THEME = Path(__file__).with_name("powerbi_base_theme_CY24SU10.json")


def tag(*parts) -> str:
    """Stable lineage tags, so regenerating the files gives a clean diff."""
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "grocery-customer-campaigns/" + "/".join(parts)))


# ---------------------------------------------------------------- semantic model
S, I, D, T = "string", "int64", "double", "dateTime"
PQ = {S: "type text", I: "Int64.Type", D: "type number", T: "type date"}
FMT = {I: "0", D: "#,0.00", T: "dd mmm yyyy", S: None}
# table -> columns as name:type, in the order of the CSV header
_SPEC = {
    "dim_household": "household_id:I status:S segment:S is_comparable:I is_slipping:I spend_jan_mar:D spend_oct_dec:D "
                     "age_band:S income_band:S",
    "contact_list": "contact_rank:I household_id:I spend_lost:D days_since_last_trip:I campaigns_sent:I",
    "fact_household_month": "household_id:I month_start:T baskets:I spend:D",
    "dim_campaign": "campaign_id:I campaign_type:S start_date:T end_date:T",
    "fact_mailings": "campaign_id:I household_id:I used_a_coupon:I",
    "campaign_effect": "comparison:S gap:D low:D high:D",
}
QUERIES = {
    "dim_household": """select household_id::int household_id, status, segment, is_comparable::int is_comparable,
        is_slipping::int is_slipping, spend_jan_mar::decimal(12,2) spend_jan_mar, spend_oct_dec::decimal(12,2) spend_oct_dec,
        age_band, income_band from mart_household_status join mart_household_segments using (household_id)
        join dim_household using (household_id) order by 1""",
    "contact_list": """select contact_rank, household_id::int household_id, spend_lost::decimal(12,2) spend_lost,
        days_since_last_basket days_since_last_trip, campaigns_sent from mart_contact_list order by 1""",
    "fact_household_month": """select household_id::int household_id, month_start, baskets, spend::decimal(12,2) spend
        from fct_household_month order by 1, 2""",
    "dim_campaign": "select campaign_id::int campaign_id, campaign_type, start_date, end_date from dim_campaign order by 1",
    "fact_mailings": """select campaign_id::int campaign_id, household_id::int household_id, used_a_coupon::int used_a_coupon
        from fct_campaign_mailings order by 1, 2""",
}
TABLES = {name: [(c, {"S": S, "I": I, "D": D, "T": T}[t]) for c, t in (item.split(":") for item in spec.split())]
          for name, spec in _SPEC.items()}

DIM_DATE_M = """let
    Months = List.Transform({1..12}, each #date(2017, _, 1)),
    AsTable = Table.FromList(Months, Splitter.SplitByNothing(), {"month_start"}),
    Typed = Table.TransformColumnTypes(AsTable, {{"month_start", type date}})
in
    Typed"""

# "Measures" is a reserved table name: Power BI Desktop refuses to open the project with it.
MEASURE_TABLE = "_Measures"
H = "dim_household"
MEASURES = [
    ("Total Spend", "SUM ( fact_household_month[spend] )", "$#,0", "Spend", "Dollars the shop received, after discounts."),
    ("Baskets", "SUM ( fact_household_month[baskets] )", "#,0", "Spend", "Number of shopping trips."),
    ("Spend per Basket", "DIVIDE ( [Total Spend], [Baskets] )", "$#,0.00", "Spend", "Total spend divided by baskets."),
    ("Active Households", "CALCULATE ( DISTINCTCOUNT ( fact_household_month[household_id] ), fact_household_month[baskets] > 0 )",
     "#,0", "Spend", "Households with at least one basket."),
    ("Comparable Households", "SUM ( dim_household[is_comparable] )", "#,0", "Slipping", "Households that spent in January to March."),
    ("Slipping Households", "SUM ( dim_household[is_slipping] )", "#,0", "Slipping",
     "Comparable households whose October to December spend was under half of January to March."),
    ("Slipping %", "DIVIDE ( [Slipping Households], [Comparable Households] )", "0.0%", "Slipping", "Slipping households divided by comparable households."),
    ("Spend Lost", "SUM ( contact_list[spend_lost] )", "$#,0", "Slipping", "January to March spend minus October to December spend, slipping households only."),
    ("Slipping Spend", "CALCULATE ( [Total Spend], dim_household[is_slipping] = 1 )", "$#,0", "Slipping", "Spend by slipping households."),
    ("Loss in Top 100", "DIVIDE ( CALCULATE ( [Spend Lost], contact_list[contact_rank] <= 100 ), [Spend Lost] )", "0%", "Slipping", "Share of the loss from the first 100 households on the list."),
    ("Mailings", "COUNTROWS ( fact_mailings )", "#,0", "Campaigns", "Times a campaign was sent to a household."),
    ("Coupon Use %", "DIVIDE ( SUM ( fact_mailings[used_a_coupon] ), [Mailings] )", "0.0%", "Campaigns", "Share of mailings where the household used a coupon. Not proof of extra spending."),
    ("Weekly Gap", "AVERAGE ( campaign_effect[gap] )", "$#,0.00", "Campaigns", "Extra weekly spend by households sent a campaign, against similar households."),
    ("Gap Low", "AVERAGE ( campaign_effect[low] )", "$#,0.00", "Campaigns", "Low end of the 95% range."),
    ("Gap High", "AVERAGE ( campaign_effect[high] )", "$#,0.00", "Campaigns", "High end of the 95% range."),
]
RELATIONSHIPS = [
    ("fact_household_month", "household_id", "dim_household", "household_id"),
    ("fact_household_month", "month_start", "dim_date", "month_start"),
    ("contact_list", "household_id", "dim_household", "household_id"),
    ("fact_mailings", "household_id", "dim_household", "household_id"),
    ("fact_mailings", "campaign_id", "dim_campaign", "campaign_id"),
]


def _column(table, name, dtype, fmt, hidden, sort_by=None):
    lines = [f"\tcolumn {name}", f"\t\tdataType: {dtype}"]
    if fmt:
        lines.append(f"\t\tformatString: {fmt}")
    if hidden:
        lines.append("\t\tisHidden")
    lines += [f"\t\tlineageTag: {tag(table, name)}", "\t\tsummarizeBy: none", f"\t\tsourceColumn: {name}"]
    if sort_by:
        lines.append(f"\t\tsortByColumn: {sort_by}")
    lines += ["", "\t\tannotation SummarizationSetBy = Automatic"]
    if dtype == T:
        lines += ["", "\t\tannotation UnderlyingDateTimeDataType = Date"]
    return "\n".join(lines) + "\n"


def _m_block(m: str) -> str:
    return "\n".join("\t\t\t\t" + line for line in m.splitlines())


def csv_m(table: str) -> str:
    cols = TABLES[table]
    types = ", ".join(f'{{"{c}", {PQ[t]}}}' for c, t in cols)
    return "\n".join([
        "let",
        f'    File = if Text.StartsWith(Source, "http") then Web.Contents(Source & "{table}.csv") else File.Contents(Source & "{table}.csv"),',
        '    Rows = Csv.Document(File, [Delimiter = ",", Encoding = 65001, QuoteStyle = QuoteStyle.Csv]),',
        "    Promoted = Table.PromoteHeaders(Rows, [PromoteAllScalars = true]),",
        f'    Typed = Table.TransformColumnTypes(Promoted, {{{types}}}, "en-US")',
        "in",
        "    Typed"])


def table_tmdl(table: str, cols, m: str) -> str:
    body = [f"table {table}", f"\tlineageTag: {tag(table)}", ""]
    body += [_column(table, c, t, FMT[t], False) for c, t in cols]
    body += [f"\tpartition {table} = m", "\t\tmode: import", "\t\tsource =", _m_block(m), "",
             "\tannotation PBI_ResultType = Table", ""]
    return "\n".join(body)


def measures_tmdl() -> str:
    body = [f"table {MEASURE_TABLE}", f"\tlineageTag: {tag('Measures')}", ""]
    for name, dax, fmt, folder, desc in MEASURES:
        body.append(f"\t/// {desc}")
        body.append(f"\tmeasure '{name}' = ```")
        body += ["\t\t\t" + line for line in dax.splitlines()]
        body.append("\t\t\t```")
        body.append(f"\t\tformatString: {fmt}")
        body.append(f"\t\tdisplayFolder: {folder}")
        body.append(f"\t\tlineageTag: {tag('Measures', name)}")
        body.append("")
    body += ["\tcolumn Value", "\t\tisHidden", "\t\tformatString: 0", f"\t\tlineageTag: {tag('Measures', 'Value')}",
             "\t\tsummarizeBy: sum", "\t\tisNameInferred", "\t\tsourceColumn: [Value]", "",
             "\t\tannotation SummarizationSetBy = Automatic", "",
             f"\tpartition {MEASURE_TABLE} = calculated", "\t\tmode: import", "\t\tsource = ```", "\t\t\t\t{0}", "\t\t\t\t```", ""]
    return "\n".join(body)


def write_model(source: str) -> None:
    sm = OUT / f"{NAME}.SemanticModel"
    d = sm / "definition"
    (d / "tables").mkdir(parents=True, exist_ok=True)
    (sm / "definition.pbism").write_text(json.dumps({"version": "4.1", "settings": {}}, indent=2) + "\n")
    (sm / ".platform").write_text(json.dumps({
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/gitIntegration/platformProperties/2.0.0/schema.json",
        "metadata": {"type": "SemanticModel", "displayName": NAME},
        "config": {"version": "2.0", "logicalId": tag("semantic-model")}}, indent=2) + "\n")
    (d / "database.tmdl").write_text("database\n\tcompatibilityLevel: 1567\n\n")
    tables = ["dim_date", *TABLES, MEASURE_TABLE]
    model = ["model Model", "\tculture: en-US", "\tdefaultPowerBIDataSourceVersion: powerBI_V3",
             "\tdiscourageImplicitMeasures", "\tsourceQueryCulture: en-US", "\tdataAccessOptions",
             "\t\tlegacyRedirects", "\t\treturnErrorValuesAsNull", "",
             "annotation __PBI_TimeIntelligenceEnabled = 0", "",
             f"annotation PBI_QueryOrder = {json.dumps(['Source', *tables[:-1]])}", ""]
    model += [f"ref table {t}" for t in tables] + [""]
    (d / "model.tmdl").write_text("\n".join(model))
    (d / "expressions.tmdl").write_text(
        f'expression Source = "{source}" meta [IsParameterQuery=true, Type="Text", IsParameterQueryRequired=true]\n'
        f"\tlineageTag: {tag('Source')}\n\n\tannotation PBI_ResultType = Text\n\n")
    rel = []
    for ft, fc, tt, tc in RELATIONSHIPS:
        rel += [f"relationship {tag('rel', ft, fc, tt)}", f"\tfromColumn: {ft}.{fc}", f"\ttoColumn: {tt}.{tc}", ""]
    (d / "relationships.tmdl").write_text("\n".join(rel) + "\n")
    (d / "tables" / "dim_date.tmdl").write_text(table_tmdl("dim_date", [("month_start", T)], DIM_DATE_M))
    for t, cols in TABLES.items():
        (d / "tables" / f"{t}.tmdl").write_text(table_tmdl(t, cols, csv_m(t)))
    (d / "tables" / f"{MEASURE_TABLE}.tmdl").write_text(measures_tmdl())


# ---------------------------------------------------------------- report

SCHEMA = "https://developer.microsoft.com/json-schemas/fabric/item/report/definition"


def lit(v):
    return {"expr": {"Literal": {"Value": v}}}


def field(entity, prop, measure=False):
    kind = "Measure" if measure else "Column"
    return {kind: {"Expression": {"SourceRef": {"Entity": entity}}, "Property": prop}}


def proj(entity, prop, measure=False, display=None):
    p = {"field": field(entity, prop, measure), "queryRef": f"{entity}.{prop}", "nativeQueryRef": display or prop}
    if display:
        p["displayName"] = display
    return p


def title(text):
    return {"title": [{"properties": {"show": lit("true"), "text": lit(f"'{text}'")}}]}


def visual(name, vtype, pos, roles=None, filters=None, title_text=None, objects=None):
    v = {"visualType": vtype}
    if roles:
        v["query"] = {"queryState": {role: {"projections": ps} for role, ps in roles.items()}}
    if objects:
        v["objects"] = objects
    if title_text:
        v["visualContainerObjects"] = title(title_text)
    v["drillFilterOtherVisuals"] = True
    out = {"$schema": f"{SCHEMA}/visualContainer/1.5.0/schema.json", "name": name,
           "position": {"x": pos[0], "y": pos[1], "z": pos[4], "height": pos[3], "width": pos[2], "tabOrder": pos[4]},
           "visual": v}
    if filters:
        out["filterConfig"] = {"filters": filters}
    return out


def textbox(name, text, pos, size="20pt"):
    v = visual(name, "textbox", pos)
    v["visual"]["objects"] = {"general": [{"properties": {"paragraphs": [{"textRuns": [
        {"value": text, "textStyle": {"fontWeight": "bold", "fontSize": size, "color": "#191919"}}]}]}}]}
    return v


def card(name, measure, pos, filters=None, label=None):
    # Whole numbers, not 55K; the title already names the card, so the label under the number is off.
    objects = {"labels": [{"properties": {"labelDisplayUnits": lit("1D")}}],
               "categoryLabels": [{"properties": {"show": lit("false")}}]}
    return visual(name, "card", pos, {"Values": [proj(MEASURE_TABLE, measure, True)]}, filters, label or measure, objects)


M = MEASURE_TABLE
PAGES = [
    ("action", "What to do", [
        textbox("a_title", "Contact 100 slipping customers first, and test the next campaign", (24, 16, 1200, 48, 0)),
        card("a_slip", "Slipping Households", (24, 80, 300, 110, 1000)),
        card("a_share", "Slipping %", (340, 80, 300, 110, 2000), None, "Share of households"),
        card("a_lost", "Spend Lost", (656, 80, 300, 110, 3000)),
        card("a_top", "Loss in Top 100", (972, 80, 284, 110, 3500), None, "Loss from the top 100"),
        visual("a_trend", "lineChart", (24, 206, 700, 490, 4000),
               {"Category": [proj("dim_date", "month_start", display="Month")], "Y": [proj(M, "Slipping Spend", True)]},
               None, "Monthly spend by slipping households"),
        visual("a_group", "clusteredBarChart", (740, 206, 516, 490, 5000),
               {"Category": [proj(H, "segment", display="Customer group")], "Y": [proj(M, "Spend Lost", True)]},
               None, "Spend lost by customer group"),
    ]),
    ("customers", "Slipping customers", [
        textbox("s_title", "Who to contact first", (24, 16, 900, 48, 0)),
        visual("s_group", "slicer", (24, 80, 300, 300, 1000), {"Values": [proj(H, "segment", display="Customer group")]},
               None, "Customer group"),
        visual("s_status", "slicer", (24, 396, 300, 300, 1500), {"Values": [proj(H, "status", display="Status")]}, None, "Status"),
        visual("s_list", "tableEx", (340, 80, 916, 616, 2000),
               {"Values": [proj("contact_list", "contact_rank", display="Rank"), proj(H, "household_id", display="Household"),
                           proj(H, "status", display="Status"), proj(H, "segment", display="Group"),
                           proj(H, "spend_jan_mar", display="Jan-Mar"), proj(H, "spend_oct_dec", display="Oct-Dec"),
                           proj(M, "Spend Lost", True),
                           proj("contact_list", "days_since_last_trip", display="Days since last trip")]},
               None, "Contact list, most spend lost first"),
    ]),
    ("campaigns", "Campaigns", [
        textbox("c_title", "Past campaigns cannot be shown to have raised spending", (24, 16, 1200, 48, 0)),
        visual("c_gap", "clusteredColumnChart", (24, 80, 616, 300, 1000),
               {"Category": [proj("campaign_effect", "comparison", display="Comparison")], "Y": [proj(M, "Weekly Gap", True)]},
               None, "Extra weekly spend per household sent a campaign"),
        visual("c_range", "tableEx", (656, 80, 600, 300, 2000),
               {"Values": [proj("campaign_effect", "comparison", display="Comparison"), proj(M, "Weekly Gap", True),
                           proj(M, "Gap Low", True), proj(M, "Gap High", True)]}, None, "95% ranges: the difference could be zero"),
        visual("c_type", "clusteredBarChart", (24, 396, 616, 300, 3000),
               {"Category": [proj("dim_campaign", "campaign_type", display="Campaign type")], "Y": [proj(M, "Coupon Use %", True)]},
               None, "Coupon use rate by campaign type"),
        visual("c_all", "tableEx", (656, 396, 600, 300, 4000),
               {"Values": [proj("dim_campaign", "campaign_id", display="Campaign"), proj("dim_campaign", "campaign_type", display="Type"),
                           proj(M, "Mailings", True), proj(M, "Coupon Use %", True)]}, None, "Every campaign"),
    ]),
]


def write_report() -> None:
    rp = OUT / f"{NAME}.Report"
    d = rp / "definition"
    if d.exists():
        shutil.rmtree(d)
    (d / "pages").mkdir(parents=True)
    (rp / "definition.pbir").write_text(json.dumps({
        "version": "4.0", "datasetReference": {"byPath": {"path": f"../{NAME}.SemanticModel"}}}, indent=2) + "\n")
    (rp / ".platform").write_text(json.dumps({
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/gitIntegration/platformProperties/2.0.0/schema.json",
        "metadata": {"type": "Report", "displayName": NAME},
        "config": {"version": "2.0", "logicalId": tag("report")}}, indent=2) + "\n")
    themes = rp / "StaticResources" / "SharedResources" / "BaseThemes"
    themes.mkdir(parents=True, exist_ok=True)
    shutil.copy(THEME, themes / "CY24SU10.json")
    (d / "version.json").write_text(json.dumps({"$schema": f"{SCHEMA}/versionMetadata/1.0.0/schema.json",
                                                "version": "2.0.0"}, indent=2) + "\n")
    (d / "report.json").write_text(json.dumps({
        "$schema": f"{SCHEMA}/report/1.2.0/schema.json",
        "themeCollection": {"baseTheme": {"name": "CY24SU10", "reportVersionAtImport": "5.61", "type": "SharedResources"}},
        "layoutOptimization": "None",
        "resourcePackages": [{"name": "SharedResources", "type": "SharedResources",
                              "items": [{"name": "CY24SU10", "path": "BaseThemes/CY24SU10.json", "type": "BaseTheme"}]}],
        "settings": {"useStylableVisualContainerHeader": True, "defaultDrillFilterOtherVisuals": True,
                     "allowChangeFilterTypes": True, "useEnhancedTooltips": True, "useDefaultAggregateDisplayName": True},
    }, indent=2) + "\n")
    (d / "pages" / "pages.json").write_text(json.dumps({
        "$schema": f"{SCHEMA}/pagesMetadata/1.0.0/schema.json", "pageOrder": [p[0] for p in PAGES],
        "activePageName": PAGES[0][0]}, indent=2) + "\n")
    for name, display, visuals in PAGES:
        pd_ = d / "pages" / name
        (pd_ / "visuals").mkdir(parents=True)
        (pd_ / "page.json").write_text(json.dumps({
            "$schema": f"{SCHEMA}/page/1.3.0/schema.json", "name": name, "displayName": display,
            "displayOption": "FitToPage", "height": 720, "width": 1280}, indent=2) + "\n")
        for v in visuals:
            (pd_ / "visuals" / v["name"]).mkdir()
            (pd_ / "visuals" / v["name"] / "visual.json").write_text(json.dumps(v, indent=2, ensure_ascii=False) + "\n")


def write_project() -> None:
    (OUT / f"{NAME}.pbip").write_text(json.dumps({
        "version": "1.0", "artifacts": [{"report": {"path": f"{NAME}.Report"}}],
        "settings": {"enableAutoRecovery": True}}, indent=2) + "\n")
    (OUT / ".gitignore").write_text("# Power BI Desktop's local files\n**/.pbi/localSettings.json\n**/.pbi/cache.abf\n")


def write_data() -> None:
    folder = OUT / "data"
    folder.mkdir(parents=True, exist_ok=True)
    db = duckdb.connect()
    for path in (ROOT / "app" / "data").glob("*.parquet"):
        db.execute(f"create view {path.stem} as select * from read_parquet('{path}')")
    for table, sql in QUERIES.items():
        db.execute(f"copy ({sql}) to '{folder / table}.csv' (header)")
    effect = json.loads((ROOT / "reports" / "campaign_effect.json").read_text())
    rows = [("1. During the campaign", "during_campaign"), ("2. Before it started", "before_campaign"), ("3. Difference", "difference")]
    (folder / "campaign_effect.csv").write_text("comparison,gap,low,high\n" + "".join(
        f"{label},{effect[key]['gap']},{effect[key]['low']},{effect[key]['high']}\n" for label, key in rows))
    for table, columns in TABLES.items():
        header = (folder / f"{table}.csv").open().readline().strip().split(",")
        assert header == [c for c, _ in columns], (table, header)


def main() -> None:
    parser = argparse.ArgumentParser(description="Write the Power BI project.")
    parser.add_argument("--source", default=SOURCE, help="where the CSVs are, ending in / or \\")
    write_data()
    write_model(parser.parse_args().source)
    write_report()
    write_project()
    print(f"Wrote {OUT.relative_to(ROOT)}/")


if __name__ == "__main__":
    main()
