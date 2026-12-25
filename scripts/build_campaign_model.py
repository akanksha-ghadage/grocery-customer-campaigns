"""Write the campaign money model, reports/Campaign_Model.xlsx.

It answers two questions: how much must a campaign earn to pay for itself, and how many slipping
households are worth contacting? Yellow cells are inputs. Everything else is a formula, so changing
an input changes every answer. Costs and margin aren't in the source data: they are assumptions.
"""
import json
from pathlib import Path

import duckdb
from build_excel import BLUE, BOLD, HEAD, NOTE, sheet
from openpyxl import Workbook
from openpyxl.chart import BarChart, Reference
from openpyxl.formatting.rule import CellIsRule
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.workbook.defined_name import DefinedName
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.worksheet.properties import PageSetupProperties

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "reports" / "Campaign_Model.xlsx"
INPUT = PatternFill("solid", fgColor="FFF2CC")
GOOD, BAD = PatternFill("solid", bgColor="DDF1E4"), PatternFill("solid", bgColor="FBE3E1")
MONEY, CENTS, WHOLE, SHARE = "$#,##0;-$#,##0", "$#,##0.00;-$#,##0.00", "#,##0", "0%"


def heading(ws, row, *texts):
    for i, text in enumerate(texts, 1):
        ws.cell(row, i, text).font, ws.cell(row, i).fill = BOLD, HEAD
        ws.cell(row, i).alignment = Alignment(horizontal="left" if i == 1 else "right", wrap_text=True)


def page(ws, title, answer, widths):
    ws.sheet_view.showGridLines = False
    ws["A1"], ws["A1"].font = title, Font(bold=True, size=16)
    ws["A2"], ws["A2"].font = answer, BOLD
    for letter, width in zip("ABCDEFGH", widths):
        ws.column_dimensions[letter].width = width
    ws.page_setup.orientation, ws.page_setup.fitToHeight = "landscape", 1
    ws.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)


def colour(ws, area):
    ws.conditional_formatting.add(area, CellIsRule(operator="greaterThan", formula=["0"], fill=GOOD))
    ws.conditional_formatting.add(area, CellIsRule(operator="lessThan", formula=["0"], fill=BAD))


def main() -> None:
    db = duckdb.connect()
    for path in (ROOT / "app" / "data").glob("*.parquet"):
        db.execute(f"create view {path.stem} as select * from read_parquet('{path}')")
    contacts = db.execute("""select contact_rank, household_id::int, segment, spend_jan_mar, spend_oct_dec, spend_lost
        from mart_contact_list order by 1""").fetchall()
    campaigns = db.execute("""select campaign_id::int, campaign_type, days_long, count(*), sum(used_a_coupon::int)::int
        from dim_campaign join fct_campaign_mailings using (campaign_id) group by all order by 1""").fetchall()
    effect = json.loads((ROOT / "reports" / "campaign_effect.json").read_text())
    c_end, h_end = len(campaigns) + 1, len(contacts) + 1

    book = Workbook()
    ws = book.active
    ws.title = "Inputs"
    page(ws, "Inputs", "Change a yellow cell and every answer in this workbook changes with it.", (46, 14, 90))
    heading(ws, 4, "Input", "Value", "Where it comes from")
    ws["C4"].alignment = Alignment(horizontal="left", indent=1)
    inputs = [
        ("CampaignType", "Campaign type", "Type A", None, "Choose Type A, B or C. Type A had the highest coupon use."),
        ("Households", "Households sent a campaign",
         f"=ROUND(AVERAGEIF(Campaigns!B2:B{c_end},CampaignType,Campaigns!D2:D{c_end}),0)", WHOLE, "Data: average campaign of this type."),
        ("Weeks", "Length in weeks",
         f"=AVERAGEIF(Campaigns!B2:B{c_end},CampaignType,Campaigns!C2:C{c_end})/7", "0.0", "Data: average campaign of this type."),
        ("GainMiddle", "Extra weekly spend per household: estimate", effect["difference"]["gap"], CENTS,
         "Data: campaign comparison, after taking off the gap that was there before campaigns began."),
        ("GainLow", "Extra weekly spend per household: low", effect["difference"]["low"], CENTS, "Data: bottom of the 95% range."),
        ("GainHigh", "Extra weekly spend per household: high", effect["difference"]["high"], CENTS, "Data: top of the 95% range."),
        ("Margin", "Profit margin on groceries", 0.25, SHARE, "ASSUMPTION. Ask finance for the shop's gross margin."),
        ("MailCost", "Cost to print and send, per household", 1.0, CENTS, "ASSUMPTION. Ask marketing for the supplier's price."),
        ("SetupCost", "Fixed cost per campaign", 1000, MONEY, "ASSUMPTION. Design and staff time."),
        ("Contacted", "Slipping households to contact", 100, WHOLE, "Your choice, from 1 to 503. The list starts with the most money lost."),
        ("ContactCost", "Cost to contact one household", 5.0, CENTS, "ASSUMPTION. A call or letter with a voucher."),
        ("ReturnRate", "Share who come back", 0.20, SHARE, "ASSUMPTION. Not known until it is tried."),
        ("Recovered", "Share of their lost spend that returns", 0.50, SHARE, "ASSUMPTION. Not known until it is tried."),
    ]
    for r, (name, label, value, fmt, source) in enumerate(inputs, 5):
        ws.cell(r, 1, label)
        cell = ws.cell(r, 2, value)
        cell.alignment = Alignment(horizontal="right")
        if not str(value).startswith("="):
            cell.fill = INPUT
        if fmt:
            cell.number_format = fmt
        ws.cell(r, 3, source).alignment = Alignment(indent=1)
        book.defined_names[name] = DefinedName(name, attr_text=f"Inputs!$B${r}")
    kinds = DataValidation(type="list", formula1='"Type A,Type B,Type C"', allow_blank=False)
    number = DataValidation(type="whole", operator="between", formula1="1", formula2=str(len(contacts)),
                            error=f"Enter a whole number from 1 to {len(contacts)}.")
    share = DataValidation(type="decimal", operator="between", formula1="0", formula2="1", error="Enter a share from 0% to 100%.")
    for rule in (kinds, number, share):
        rule.showErrorMessage = True
        ws.add_data_validation(rule)
    kinds.add("B5")
    number.add("B14")
    for cell in ("B11", "B16", "B17"):
        share.add(cell)
    ws["A19"] = "Spend is what the shop received after discounts, so the cost of the coupons is already taken off."
    ws["A20"] = "The estimate and range pool 12 campaigns of all types. They are too few to give each type its own."
    ws["A19"].font = ws["A20"].font = NOTE

    ws = book.create_sheet("Campaign")
    page(ws, "Does a campaign pay for itself?",
         '="It needs "&TEXT(B12,"$0.00")&" extra a week from each household. The estimate is "&TEXT(GainMiddle,"$0.00")'
         '&", but it could be anywhere from "&TEXT(GainLow,"$0.00;-$0.00")&" to "&TEXT(GainHigh,"$0.00")&"."', (44, 14, 14, 14, 14, 14))
    heading(ws, 4, "One campaign", "Low", "Estimate", "High")
    lines = [("Extra weekly spend per household", ("=GainLow", "=GainMiddle", "=GainHigh"), CENTS),
             ("Extra spend over the campaign", [f"={c}5*Households*Weeks" for c in "BCD"], MONEY),
             ("Profit on that spend", [f"={c}6*Margin" for c in "BCD"], MONEY),
             ("Cost of the campaign", ["=Households*MailCost+SetupCost"] * 3, MONEY),
             ("Net result", [f"={c}7-{c}8" for c in "BCD"], MONEY)]
    for r, (label, formulas, fmt) in enumerate(lines, 5):
        ws.cell(r, 1, label)
        for c, formula in enumerate(formulas, 2):
            ws.cell(r, c, formula).number_format = fmt
    for cell in ws[9]:
        cell.font = BOLD
    colour(ws, "B9:D9")
    ws["A12"], ws["B12"] = "Break-even: extra weekly spend needed", "=(MailCost+SetupCost/Households)/(Weeks*Margin)"
    ws["A12"].font = ws["B12"].font = BOLD
    ws["B12"].number_format = CENTS
    heading(ws, 15, "Net result if the gain and margin differ", 0.15, 0.20, 0.25, 0.30, 0.35)
    for cell in ws[15][1:]:
        cell.number_format = '0%" margin"'
    for r, gain in enumerate((0, 1, 2, 3, 4, 5), 16):
        ws.cell(r, 1, gain).number_format = '$0.00" extra a week"'
        ws.cell(r, 1).alignment = Alignment(horizontal="left")
        for c in "BCDEF":
            ws[f"{c}{r}"] = f"=$A{r}*Households*Weeks*{c}$15-(Households*MailCost+SetupCost)"
            ws[f"{c}{r}"].number_format = MONEY
    colour(ws, "B16:F21")
    ws["A23"] = "Green cells make money and red cells lose it. The data can't yet say which row the shop is in. A holdout test can."
    ws["A23"].font = NOTE

    ws = book.create_sheet("Holdout test")
    page(ws, "How big must the test be?",
         '="To detect "&TEXT(B5,"$0.00")&" a week, send the campaign to "&TEXT(B10,"#,##0")&" households and hold back "&TEXT(B10,"#,##0")&"."',
         (52, 14, 60))
    heading(ws, 4, "Test design", "Value")
    design = [("Smallest gain worth finding, per household a week", 5, CENTS, True),
              ("Spread of weekly spend, after adjusting for earlier spend", effect["test_size"]["weekly_spend_spread"], CENTS, True),
              ("Chance of a false alarm", 0.05, SHARE, True), ("Chance of finding a real gain", 0.80, SHARE, True)]
    for r, (label, value, fmt, _) in enumerate(design, 5):
        ws.cell(r, 1, label)
        ws.cell(r, 2, value).number_format, ws.cell(r, 2).fill = fmt, INPUT
    ws["A10"], ws["B10"] = "Households in each group", "=ROUNDUP(2*(NORMSINV(1-B7/2)+NORMSINV(B8))^2*B6^2/B5^2,0)"
    ws["A11"], ws["B11"] = "Group size needed to detect the break-even gain", "=ROUNDUP(2*(NORMSINV(1-B7/2)+NORMSINV(B8))^2*B6^2/Campaign!B12^2,0)"
    ws["A10"].font = ws["B10"].font = BOLD
    ws["B10"].number_format = ws["B11"].number_format = WHOLE
    ws["A13"] = "A smaller gain needs a much bigger test. If the group size is more than the shop has, only a larger gain can be proved."
    ws["A13"].font = NOTE

    lost = f"'Contact list'!$F$2:$F${h_end}"
    rank = f"'Contact list'!$A$2:$A${h_end}"
    ws = book.create_sheet("Win-back")
    page(ws, "How many slipping households are worth contacting?",
         '="Contacting the first "&Contacted&" breaks even if "&TEXT(B10,"0.0%")&" of them come back."', (52, 14, 14, 14, 14, 14))
    heading(ws, 4, "One round of contact", "Value")
    lines = [("Spend lost by these households, per quarter", f'=SUMIF({rank},"<="&Contacted,{lost})', MONEY),
             ("Spend won back in a quarter", "=B5*ReturnRate*Recovered", MONEY),
             ("Profit on that spend", "=B6*Margin", MONEY), ("Cost of contacting them", "=Contacted*ContactCost", MONEY),
             ("Net result after one quarter", "=B7-B8", MONEY),
             ("Break-even: share who must come back", "=B8/(B5*Recovered*Margin)", "0.0%"),
             ("Households that lost enough to be worth the cost", f'=COUNTIF({lost},">"&ContactCost/(ReturnRate*Recovered*Margin))', WHOLE)]
    for r, (label, formula, fmt) in enumerate(lines, 5):
        ws.cell(r, 1, label)
        ws.cell(r, 2, formula).number_format = fmt
    for r in (9, 11):
        ws.cell(r, 1).font = ws.cell(r, 2).font = BOLD
    colour(ws, "B9")
    heading(ws, 14, "Net result if a different share comes back", 0.05, 0.10, 0.20, 0.30, 0.40)
    for cell in ws[14][1:]:
        cell.number_format = '0%" return"'
    for r, count in enumerate((50, 100, 200, 300, len(contacts)), 15):
        ws.cell(r, 1, count).number_format = '"First "0" households"'
        ws.cell(r, 1).alignment = Alignment(horizontal="left")
        for c in "BCDEF":
            ws[f"{c}{r}"] = f'=SUMIF({rank},"<="&$A{r},{lost})*{c}$14*Recovered*Margin-$A{r}*ContactCost'
            ws[f"{c}{r}"].number_format = MONEY
    colour(ws, "B15:F19")
    ws["A21"] = "This counts one quarter of returned spend. Some households would have come back anyway, so test this with a holdout too."
    ws["A21"].font = NOTE
    chart = BarChart()
    chart.type, chart.style, chart.legend, chart.title = "col", 10, None, "Net result at a 20% return"
    chart.add_data(Reference(ws, min_col=4, min_row=15, max_row=19))
    chart.set_categories(Reference(ws, min_col=1, min_row=15, max_row=19))
    chart.series[0].graphicalProperties.solidFill, chart.series[0].invertIfNegative = BLUE, False
    chart.x_axis.delete = chart.y_axis.delete = False
    chart.x_axis.tickLblPos, chart.gapWidth = "low", 60
    chart.y_axis.majorGridlines, chart.y_axis.numFmt = None, "$#,##0"
    chart.height, chart.width = 8, 17
    ws.add_chart(chart, "A23")

    sheet(book, "Contact list", ["Rank", "Household", "Group", "Jan-Mar spend", "Oct-Dec spend", "Spend lost"], contacts,
          [None, None, None, "$#,##0.00", "$#,##0.00", "$#,##0.00"], [8, 12, 24, 15, 15, 13])
    sheet(book, "Campaigns", ["Campaign", "Type", "Days long", "Mailings", "Mailings with a coupon used"], campaigns,
          [None, None, None, WHOLE, WHOLE], [11, 10, 11, 11, 28])
    book.move_sheet("Inputs", offset=1)
    book.active = 0
    for tab in book:
        tab.sheet_view.tabSelected = tab.title == "Campaign"
    book.save(OUT)
    print(f"Wrote {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
