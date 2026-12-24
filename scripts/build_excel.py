"""Write the summary workbook, reports/Grocery_Summary.xlsx.

The Summary sheet is made of formulas over the data sheets, so filters and edits there carry through.
"""
import json
from pathlib import Path

import duckdb
from openpyxl import Workbook
from openpyxl.chart import BarChart, Reference
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.properties import PageSetupProperties

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "reports" / "Grocery_Summary.xlsx"
HEAD, BLUE = PatternFill("solid", fgColor="E8F0FB"), "257DE0"
BOLD, NOTE = Font(bold=True), Font(color="666666", italic=True)


def sheet(book, name, headers, rows, formats, widths):
    ws = book.create_sheet(name)
    ws.append(headers)
    for row in rows:
        ws.append([float(v) if v.__class__.__name__ == "Decimal" else v for v in row])
    for i, (fmt, width) in enumerate(zip(formats, widths), 1):
        ws.cell(1, i).font, ws.cell(1, i).fill = BOLD, HEAD
        ws.column_dimensions[get_column_letter(i)].width = width
        if fmt:
            for cell in ws[get_column_letter(i)][1:]:
                cell.number_format = fmt
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    return ws


def main() -> None:
    db = duckdb.connect()
    for path in (ROOT / "app" / "data").glob("*.parquet"):
        db.execute(f"create view {path.stem} as select * from read_parquet('{path}')")
    homes = db.execute("""select household_id::int, status, segment, spend_jan_mar, spend_oct_dec, spend_jan_mar - spend_oct_dec,
        age_band, income_band from mart_household_status join mart_household_segments using (household_id)
        join dim_household using (household_id) order by 1""").fetchall()
    contacts = db.execute("""select contact_rank, household_id::int, status, segment, spend_jan_mar, spend_oct_dec, spend_lost,
        days_since_last_basket, campaigns_sent, if(used_a_coupon, 'Yes', 'No') from mart_contact_list order by 1""").fetchall()
    campaigns = db.execute("""select campaign_id::int, campaign_type, start_date, end_date, count(*), sum(used_a_coupon::int)::int
        from dim_campaign join fct_campaign_mailings using (campaign_id) group by all order by 1""").fetchall()
    effect = json.loads((ROOT / "reports" / "campaign_effect.json").read_text())

    book = Workbook()
    ws = book.active
    ws.title = "Summary"
    ws.sheet_view.showGridLines = False
    ws["A1"], ws["A1"].font = "Grocery customers and campaigns", Font(bold=True, size=16)
    ws["A2"], ws["A2"].font = "Contact 100 slipping customers first, and test the next campaign before repeating old ones.", BOLD
    last, end = len(homes) + 1, len(contacts) + 1
    rows = [("Slipping customers", None, None),
            ("Households that shopped in Jan-Mar", f'=COUNTIF(Households!D2:D{last},">0")', "#,##0"),
            ("Slipping households", f"=COUNTA('Contact list'!B2:B{end})", "#,##0"),
            ("Slipping share", "=B6/B5", "0.0%"),
            ("Of which stopped completely", f"=COUNTIF('Contact list'!C2:C{end},\"Stopped\")", "#,##0"),
            ("Spend lost", f"=SUM('Contact list'!G2:G{end})", "$#,##0"),
            ("Share of loss from the first 100", f"=SUMIF('Contact list'!A2:A{end},\"<=100\",'Contact list'!G2:G{end})/B9", "0%")]
    for i, (label, value, fmt) in enumerate(rows, 4):
        ws.cell(i, 1, label)
        if value is None:
            ws.cell(i, 1).font, ws.cell(i, 1).fill, ws.cell(i, 2).fill = BOLD, HEAD, HEAD
        else:
            ws.cell(i, 2, value).number_format = fmt
    for i, text in enumerate(("Customer group", "Slipping households", "Spend lost"), 1):
        ws.cell(12, i, text).font, ws.cell(12, i).fill = BOLD, HEAD
    groups = db.execute("select segment from mart_contact_list group by 1 order by sum(spend_lost) desc").fetchall()
    for r, (group,) in enumerate(groups, 13):
        ws.cell(r, 1, group)
        ws.cell(r, 2, f"=COUNTIF('Contact list'!D$2:D${end},A{r})").number_format = "#,##0"
        ws.cell(r, 3, f"=SUMIF('Contact list'!D$2:D${end},A{r},'Contact list'!G$2:G${end})").number_format = "$#,##0"
    for i, text in enumerate(("Campaign type", "Mailings", "Coupon use rate"), 1):
        ws.cell(20, i, text).font, ws.cell(20, i).fill = BOLD, HEAD
    stop = len(campaigns) + 1
    for r, kind in enumerate(("Type A", "Type B", "Type C"), 21):
        ws.cell(r, 1, kind)
        ws.cell(r, 2, f"=SUMIF(Campaigns!B$2:B${stop},A{r},Campaigns!E$2:E${stop})").number_format = "#,##0"
        ws.cell(r, 3, f"=SUMIF(Campaigns!B$2:B${stop},A{r},Campaigns!F$2:F${stop})/B{r}").number_format = "0.0%"
    for i, text in enumerate(("Extra weekly spend, sent against not sent", "Estimate", "Low", "High"), 1):
        ws.cell(26, i, text).font, ws.cell(26, i).fill = BOLD, HEAD
    for r, (label, key) in enumerate((("During the campaign", "during_campaign"), ("Before it started", "before_campaign"),
                                      ("Difference", "difference")), 27):
        for c, v in enumerate((label, effect[key]["gap"], effect[key]["low"], effect[key]["high"]), 1):
            ws.cell(r, c, v).number_format = "$#,##0.00;-$#,##0.00"
    ws["A30"] = "The gap was there before campaigns began, so campaigns can't be given credit for it. Ranges are 95%."
    ws["A32"] = "The source relabelled the dates and doesn't say whether the data is real or simulated."
    ws["A30"].font = ws["A32"].font = NOTE
    ws.column_dimensions["A"].width = 42
    for column in "BCD":
        ws.column_dimensions[column].width = 20
    for row in ws.iter_rows(min_row=4, max_row=29, min_col=2, max_col=4):
        for cell in row:
            cell.alignment = Alignment(horizontal="right")
    chart = BarChart()
    chart.type, chart.style, chart.title, chart.legend = "bar", 10, "Spend lost by customer group", None
    chart.add_data(Reference(ws, min_col=3, min_row=13, max_row=17))
    chart.set_categories(Reference(ws, min_col=1, min_row=13, max_row=17))
    chart.series[0].graphicalProperties.solidFill = BLUE
    chart.x_axis.scaling.orientation, chart.gapWidth = "maxMin", 60
    chart.x_axis.delete = chart.y_axis.delete = False
    chart.y_axis.majorGridlines, chart.y_axis.numFmt = None, "$#,##0"
    chart.height, chart.width = 8, 17
    ws.add_chart(chart, "F4")
    ws.page_setup.orientation, ws.page_setup.fitToHeight = "landscape", 1
    ws.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)

    money = "$#,##0.00"
    sheet(book, "Contact list", ["Rank", "Household", "Status", "Group", "Jan-Mar spend", "Oct-Dec spend", "Spend lost",
                                 "Days since last trip", "Campaigns sent", "Used a coupon"], contacts,
          [None, None, None, None, money, money, money, None, None, None], [8, 12, 12, 24, 15, 15, 13, 20, 16, 15])
    sheet(book, "Campaigns", ["Campaign", "Type", "Start", "End", "Mailings", "Mailings with a coupon used"], campaigns,
          [None, None, "d mmm yyyy", "d mmm yyyy", "#,##0", "#,##0"], [11, 10, 14, 14, 11, 28])
    sheet(book, "Households", ["Household", "Status", "Group", "Jan-Mar spend", "Oct-Dec spend", "Change (lost is positive)",
                               "Age", "Income"], homes, [None, None, None, money, money, money, None, None],
          [12, 18, 24, 15, 15, 24, 12, 13])
    book.save(OUT)
    print(f"Wrote {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
