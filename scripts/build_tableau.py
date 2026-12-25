"""Write the Tableau dashboard, tableau/Grocery_Customers.twbx, from the same finished tables as the app.

A .twbx is a zip holding the data (a .hyper file) and a description of the sheets (a .twb file).
Open it in Tableau or the free Tableau Public. Needs: pip install tableauhyperapi
"""
import json
import tempfile
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr

import duckdb
from tableauhyperapi import (
    Connection,
    CreateMode,
    HyperProcess,
    Inserter,
    Nullability,
    SchemaName,
    SqlType,
    TableDefinition,
    TableName,
    Telemetry,
)

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "tableau" / "Grocery_Customers.twbx"
BLUE, GREY, INK, MUTED = "#257DE0", "#B4BAC4", "#1F2933", "#5F6B7A"
MAIN, TEST = "federated.households", "federated.campaigns"
TEXT, INT, REAL, DATE = SqlType.text(), SqlType.big_int(), SqlType.double(), SqlType.date()

# column: (type in the file, SQL)
HOUSEHOLDS = {
    "Household": (TEXT, "m.household_id"), "Month": (DATE, "m.month_start"), "Spend": (REAL, "m.spend::double"),
    "Trips": (INT, "m.baskets"), "Customer group": (TEXT, "g.segment"), "Change in spending": (TEXT, "s.status"),
    "Slipping": (TEXT, "if(s.is_slipping, 'Slipping', 'Everyone else')"), "Contact rank": (INT, "c.contact_rank"),
    "Share of loss up to here": (REAL, "c.running_share_of_loss::double"),
    "Spend lost": (REAL, """case when s.is_slipping and month(m.month_start) <= 3 then m.spend::double
                                 when s.is_slipping and month(m.month_start) >= 10 then -m.spend::double else 0 end"""),
    "Age": (TEXT, "h.age_band"), "Income": (TEXT, "h.income_band"),
}
CAMPAIGNS = {"Period": TEXT, "Point": TEXT, "Extra weekly spend": REAL}


def rows():
    db = duckdb.connect()
    for path in (ROOT / "app" / "data").glob("*.parquet"):
        db.execute(f"create view {path.stem} as select * from read_parquet('{path}')")
    main = db.execute(f"""select {', '.join(sql for _, sql in HOUSEHOLDS.values())} from fct_household_month m
        join mart_household_status s using (household_id) join mart_household_segments g using (household_id)
        join dim_household h using (household_id) left join mart_contact_list c using (household_id)
        where s.is_comparable order by m.household_id::int, m.month_start""").fetchall()
    effect = json.loads((ROOT / "reports" / "campaign_effect.json").read_text())
    test = [(label, point, float(effect[key][name])) for label, key in
            (("Before it was sent", "before_campaign"), ("During the campaign", "during_campaign"))
            for point, name in (("1 Low", "low"), ("2 Estimate", "gap"), ("3 High", "high"))]
    return main, test


def write_hyper(path: Path) -> None:
    main, test = rows()
    with HyperProcess(Telemetry.DO_NOT_SEND_USAGE_DATA_TO_TABLEAU, parameters={"log_config": ""}) as hyper, \
            Connection(hyper.endpoint, str(path), CreateMode.CREATE_AND_REPLACE) as db:
        db.catalog.create_schema(SchemaName("Extract"))
        for name, columns, data in (("households", {k: v[0] for k, v in HOUSEHOLDS.items()}, main), ("campaigns", CAMPAIGNS, test)):
            table = TableDefinition(TableName("Extract", name), [
                TableDefinition.Column(c, kind, Nullability.NULLABLE) for c, kind in columns.items()])
            db.catalog.create_table(table)
            with Inserter(db, table) as insert:
                insert.add_rows(data)
                insert.execute()
            print(f"{name:<12}{len(data):>8,} rows")


# ---- The workbook description -------------------------------------------------------------------

KIND = {TEXT: ("string", "dimension", "nominal"), INT: ("integer", "measure", "quantitative"),
        REAL: ("real", "measure", "quantitative"), DATE: ("date", "dimension", "ordinal")}
N = "[Parameters].[Contacted]"
CALCS = {  # name: (label, formula, datatype, format)
    "calc_slipping": ("Slipping households", 'COUNTD(IF [Slipping] = "Slipping" THEN [Household] END)', "integer", "n#,##0"),
    "calc_share": ("Share of customers slipping", 'COUNTD(IF [Slipping] = "Slipping" THEN [Household] END) / COUNTD([Household])', "real", "p0%"),
    "calc_covered": ("Share of the loss covered", f"SUM(IF [Contact rank] <= {N} THEN [Spend lost] END) / SUM([Spend lost])", "real", "p0%"),
    "calc_monthly": ("Spend per household", "SUM([Spend]) / COUNTD([Household])", "real", "c\"$\"#,##0;-\"$\"#,##0"),
    "calc_first": ("Contact now", f'IF [Contact rank] <= {N} THEN "Contact now" ELSE "Later" END', "string", None),
}
DOLLARS = 'c"$"#,##0;-"$"#,##0'


def column(name, kind):
    datatype, role, scale = KIND[kind]
    fmt = {"Spend": DOLLARS, "Spend lost": DOLLARS, "Extra weekly spend": 'c"$"0.00', "Share of loss up to here": "p0%"}.get(name)
    fmt = f" default-format={quoteattr(fmt)}" if fmt else ""
    return f"<column datatype='{datatype}' name='[{name}]' role='{role}' type='{scale}'{fmt} />"


def calc(name):
    label, formula, datatype, fmt = CALCS[name]
    role, scale = ("dimension", "nominal") if datatype == "string" else ("measure", "quantitative")
    shown = f" default-format={quoteattr(fmt)}" if fmt else ""
    return (f"<column caption={quoteattr(label)} datatype='{datatype}' name='[{name}]' role='{role}' type='{scale}'{shown}>"
            f"<calculation class='tableau' formula={quoteattr(formula)} /></column>")


PARAMETER = """<column caption='Households to contact' datatype='integer' name='[Contacted]' param-domain-type='range'
 role='measure' type='quantitative' value='100'><calculation class='tableau' formula='100' />
 <range granularity='10' max='500' min='10' /></column>"""


def source(name, caption, table, columns, extra=""):
    return f"""<datasource caption='{caption}' inline='true' name='{name}' version='18.1'>
 <connection class='federated'><named-connections><named-connection caption='grocery' name='hyper.{table}'>
 <connection authentication='auth-none' author-locale='en_US' class='hyper' dbname='Data/Datasources/grocery.hyper' default-settings='yes'
  schema='Extract' sslmode='' tablename='{table}' username='tableau_internal_user' /></named-connection></named-connections>
 <relation connection='hyper.{table}' name='{table}' table='[Extract].[{table}]' type='table' /></connection>
 <aliases enabled='yes' />{''.join(column(c, k) for c, k in columns.items())}{extra}
</datasource>"""


def instance(field):
    """'sum:Spend:qk' -> the line Tableau needs to use Spend, added up, as a number on a sheet."""
    how, name, kind = field.split(":")
    derivation = {"sum": "Sum", "avg": "Avg", "none": "None", "usr": "User", "tmn": "Month-Trunc"}[how]
    scale = {"qk": "quantitative", "nk": "nominal", "ok": "ordinal"}[kind]
    return f"<column-instance column='[{name}]' derivation='{derivation}' name='[{field}]' pivot='key' type='{scale}' />"


def run(text, size=10, colour=INK, bold=False):
    return f"<run{' bold=\"true\"' if bold else ''} fontcolor='{colour}' fontsize='{size}'>{escape(text)}</run>"


def worksheet(name, title, src, fields, mark, encodings, rows_, cols, label="", style="", filters="", pane_style=""):
    names = {f.split(":")[1] for f in fields}
    known = {k: v[0] for k, v in HOUSEHOLDS.items()} if src == MAIN else CAMPAIGNS
    needs = set(names)
    for n in names & CALCS.keys():
        needs |= {c for c in known if f"[{c}]" in CALCS[n][1]}
    uses_n = any(N in CALCS[n][1] for n in names & CALCS.keys())
    columns = "".join(column(c, k) for c, k in known.items() if c in needs) + "".join(calc(n) for n in CALCS if n in names)
    parameters = f"<datasource-dependencies datasource='Parameters'>{PARAMETER}</datasource-dependencies>" if uses_n else ""
    return f"""<worksheet name={quoteattr(name)}><layout-options><title><formatted-text>{title}</formatted-text></title></layout-options>
<table><view><datasources><datasource name='{src}' />{"<datasource name='Parameters' />" if uses_n else ""}</datasources>{parameters}
<datasource-dependencies datasource='{src}'>{columns}{''.join(instance(f) for f in fields)}</datasource-dependencies>
{filters}<aggregation value='true' /></view><style>{style}</style>
<panes><pane selection-relaxation-option='selection-relaxation-allow'><view><breakdown value='auto' /></view>
<mark class='{mark}' /><encodings>{encodings}</encodings>{label}<style>{pane_style}</style></pane></panes>
<rows>{rows_}</rows><cols>{cols}</cols></table></worksheet>"""


def f(field, src=MAIN):
    return f"[{src}].[{field}]"


def palette(field, colours):
    maps = "".join(f"<map to='{c}'><bucket>&quot;{v}&quot;</bucket></map>" for v, c in colours.items())
    return f"<encoding attr='color' field='[{field}]' type='palette'>{maps}</encoding>"


COLOURS = ("".join(instance(x) for x in ("none:Slipping:nk", "none:calc_first:nk")) + "<style><style-rule element='mark'>"
           + palette("none:Slipping:nk", {"Slipping": BLUE, "Everyone else": GREY})
           + palette("none:calc_first:nk", {"Contact now": BLUE, "Later": GREY}) + "</style-rule></style>")


QUIET = ("<style-rule element='gridline'><format attr='stroke-size' scope='rows' value='0' /><format attr='line-visibility' "
         "scope='rows' value='off' /><format attr='line-visibility' scope='cols' value='off' /></style-rule>"
         "<style-rule element='zeroline'><format attr='line-visibility' value='off' /></style-rule>"
         "<style-rule element='table-div'><format attr='line-visibility' scope='rows' value='off' />"
         "<format attr='line-visibility' scope='cols' value='off' /></style-rule><style-rule element='worksheet'>"
         "<format attr='display-field-labels' scope='rows' value='false' /></style-rule>")
SHOW = "<style-rule element='mark'><format attr='mark-labels-show' value='true' /></style-rule>"


def axis(*formats):
    return f"<style-rule element='axis'>{''.join(formats)}</style-rule>"


def hide(field, scope):
    return f"<format attr='display' class='0' field='{field}' scope='{scope}' value='false' />"


def name_axis(field, scope, text):
    return f"<format attr='title' class='0' field='{field}' scope='{scope}' value={quoteattr(text)} />"


def headline(text, *notes):
    """A chart title that states the finding, with a smaller line under it. Coloured words replace a legend."""
    return run(text, 13, INK, True) + "<run>Æ&#10;</run>" + "".join(run(words, 10, colour, colour != MUTED) for words, colour in notes)


def tile(name, field):
    text = f"<customized-label><formatted-text><run bold='true' fontcolor='{INK}' fontsize='24'><![CDATA[<{f(field)}>]]></run>" \
           "</formatted-text></customized-label>"
    return worksheet(name, run(name, 11, MUTED), MAIN, [field], "Text", f"<text column='{f(field)}' />", "", "", text,
                     QUIET + "<style-rule element='cell'><format attr='text-align' value='left' /></style-rule>", pane_style=SHOW)


def sheets():
    group, lost = f("none:Customer group:nk"), f("sum:Spend lost:qk")
    yield tile("Customers slipping", "usr:calc_slipping:qk")
    yield tile("Share of customers", "usr:calc_share:qk")
    yield tile("Spend lost", "sum:Spend lost:qk")
    yield tile("Loss covered by first calls", "usr:calc_covered:qk")
    solid = f"<style-rule element='mark'><format attr='mark-labels-show' value='true' /><format attr='mark-color' value='{BLUE}' />"
    yield worksheet("Loss by customer group", headline("High-value customers who went quiet cost the most", ("Spend lost by slipping customers", MUTED)),
                    MAIN, ["none:Customer group:nk", "sum:Spend lost:qk"], "Bar", f"<text column='{lost}' />", group, lost,
                    style=QUIET + axis(hide(lost, "cols")),
                    filters=f"<sort class='computed' column='{group}' direction='DESC' using='{lost}' />", pane_style=solid + "</style-rule>")
    slipping, month, monthly = f("none:Slipping:nk"), f("tmn:Month:qk"), f("usr:calc_monthly:qk")
    yield worksheet("Spend per household by month",
                    headline("They faded month by month, so check every quarter", ("Average monthly spend: ", MUTED), ("slipping customers", BLUE),
                             (" and everyone else", MUTED)), MAIN,
                    ["none:Slipping:nk", "tmn:Month:qk", "usr:calc_monthly:qk"], "Line", f"<color column='{slipping}' />", monthly, month,
                    style=QUIET + axis(name_axis(monthly, "rows", ""), name_axis(month, "cols", "")))
    rank, share, first = f("none:Contact rank:qk"), f("avg:Share of loss up to here:qk"), f("none:calc_first:nk")
    yield worksheet("Share of loss by contact order",
                    headline("A short list covers most of the loss", ("Share of the loss covered if you ", MUTED), ("contact now", BLUE),
                             (" the households that lost most", MUTED)), MAIN,
                    ["none:Contact rank:qk", "avg:Share of loss up to here:qk", "none:calc_first:nk"], "Area",
                    f"<color column='{first}' />", share, rank,
                    filters=f"<filter class='quantitative' column='{rank}' included-values='non-null' />",
                    style=QUIET + axis(name_axis(share, "rows", ""), name_axis(rank, "cols", "Households contacted, most money lost first")))
    period, point, extra = (f(x, TEST) for x in ("none:Period:nk", "none:Point:nk", "avg:Extra weekly spend:qk"))
    yield worksheet("Campaign households against similar ones",
                    headline("The gap was there before the campaigns were sent", ("Extra weekly spend against similar households: low, estimate and high", MUTED)),
                    TEST, ["none:Period:nk", "none:Point:nk", "avg:Extra weekly spend:qk"], "Line",
                    f"<path column='{point}' /><text column='{extra}' />", period, extra, style=QUIET + axis(hide(extra, "cols")),
                    pane_style=solid + "<format attr='mark-markers-mode' value='all' /></style-rule>")


DASHBOARD = "Slipping customers"


def dashboard():
    count = iter(range(3, 99))

    def zone(x, y, w, h, name="", inside="", kind=""):
        name = f" name={quoteattr(name)}" if name else ""
        return (f"<zone h='{h}' id='{next(count)}'{name}{kind} w='{w}' x='{x}' y='{y}'>{inside}"
                f"<zone-style><format attr='border-style' value='none' /><format attr='margin' value='6' /></zone-style></zone>")

    def words(x, y, w, h, text):
        return zone(x, y, w, h, inside=f"<formatted-text>{text}</formatted-text>", kind=" type-v2='text'")

    zones = [
        words(1000, 1000, 98000, 9500, run("Contact 100 slipping customers first", 22, INK, True) + "<run>Æ&#10;</run>" +
              run("A customer is slipping if they spent less than half as much in October to December as in January to March.", 11, MUTED)),
        zone(1000, 11000, 18500, 12500, "Customers slipping"), zone(20000, 11000, 18500, 12500, "Share of customers"),
        zone(39000, 11000, 18500, 12500, "Spend lost"), zone(58000, 11000, 20000, 12500, "Loss covered by first calls"),
        zone(79000, 11000, 20000, 12500, kind=f" mode='slider' param='{N}' type-v2='paramctrl'"),
        zone(1000, 24500, 48500, 34500, "Loss by customer group"), zone(50500, 24500, 48500, 34500, "Spend per household by month"),
        zone(1000, 60000, 48500, 34500, "Share of loss by contact order"),
        zone(50500, 60000, 48500, 34500, "Campaign households against similar ones"),
        words(1000, 94500, 98000, 4500, run("Ranges are 95%. Source: Complete Journey (84.51° and dunnhumby), which has relabelled dates and may be "
                                            "simulated data.", 9, MUTED))]
    return f"""<dashboard name='{DASHBOARD}'><style><style-rule element='table'><format attr='background-color' value='#FFFFFF' /></style-rule></style>
<size maxheight='900' maxwidth='1300' minheight='900' minwidth='1300' /><datasources><datasource name='Parameters' /></datasources>
<datasource-dependencies datasource='Parameters'>{PARAMETER}</datasource-dependencies>
<zones><zone h='100000' id='2' type-v2='layout-basic' w='100000' x='0' y='0'>{''.join(zones)}</zone></zones>
</dashboard>"""


def workbook() -> str:
    names = ["Customers slipping", "Share of customers", "Spend lost", "Loss covered by first calls", "Loss by customer group", "Spend per household by month",
             "Share of loss by contact order", "Campaign households against similar ones"]
    views = "".join(f"<viewpoint name={quoteattr(n)}><zoom type='entire-view' /></viewpoint>" for n in names)
    windows = f"<window class='dashboard' maximized='true' name='{DASHBOARD}'><viewpoints>{views}</viewpoints><active id='-1' /></window>"
    windows += "".join(f"<window class='worksheet' name={quoteattr(n)}><cards /></window>" for n in names)
    return f"""<?xml version='1.0' encoding='utf-8' ?>
<workbook source-build='2025.1.0 (20251.25.0313.1330)' source-platform='win' version='18.1' xmlns:user='http://www.tableausoftware.com/xml/user'>
<preferences><preference name='ui.encoding.shelf.height' value='24' /></preferences>
<datasources><datasource hasconnection='false' inline='true' name='Parameters' version='18.1'><aliases enabled='yes' />{PARAMETER}</datasource>
{source(MAIN, 'Households by month', 'households', {k: v[0] for k, v in HOUSEHOLDS.items()}, ''.join(calc(n) for n in CALCS) + COLOURS)}
{source(TEST, 'Campaign comparison', 'campaigns', CAMPAIGNS)}</datasources>
<worksheets>{''.join(sheets())}</worksheets><dashboards>{dashboard()}</dashboards><windows>{windows}</windows></workbook>"""


def main() -> None:
    OUT.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as folder:
        data = Path(folder) / "grocery.hyper"
        write_hyper(data)
        with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED) as file:
            file.writestr("Grocery_Customers.twb", workbook())
            file.write(data, "Data/Datasources/grocery.hyper")
    print(f"Wrote {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
