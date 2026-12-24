"""Grocery customers and campaigns: what a marketing manager should do, and an AI analyst to ask."""
import datetime as dt
import json
import sys
from decimal import Decimal
from pathlib import Path

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "app")]

import charts  # noqa: E402
from ai import data  # noqa: E402
from ai.analyst import Analyst, to_plan  # noqa: E402
from ai.catalog import DOLLARS, PERCENT, show  # noqa: E402
from ai.gemini import Gemini  # noqa: E402
from ai.rag import passages  # noqa: E402

REPO = "https://github.com/akanksha-ghadage/grocery-customer-campaigns"
SESSION_LIMIT, DAILY_LIMIT = 12, 250  # AI questions, to protect the free Gemini allowance
READY = ["N07", "N10", "N19", "N18", "N24", "N12"]

st.set_page_config(page_title="Grocery customers and campaigns", page_icon="🛒", layout="centered")


@st.cache_resource
def database():
    return data.connect()


@st.cache_data
def query(sql: str) -> pd.DataFrame:
    frame = database().cursor().execute(sql).df()
    for column in frame:  # charts can't draw exact decimals
        if len(frame) and isinstance(frame[column].iloc[0], Decimal):
            frame[column] = frame[column].astype(float)
    return frame


@st.cache_data
def report(name: str):
    path = ROOT / "reports" / name
    return json.loads(path.read_text()) if path.exists() else None


@st.cache_resource
def usage() -> dict:
    return {"day": None, "count": 0}


def analyst() -> Analyst:
    if "analyst" not in st.session_state:
        try:
            key = st.secrets.get("GEMINI_API_KEY")
        except FileNotFoundError:
            key = None
        st.session_state.analyst = Analyst(database(), Gemini(key) if key else None)
    return st.session_state.analyst


def plain(text: str) -> str:
    """Streamlit reads $...$ as maths, so write dollar signs literally."""
    return text.replace("$", r"\$")


def money(value: float) -> str:
    return f"${value:,.0f}"


def facts() -> dict:
    row = query("""
        select count(*) filter (where is_comparable) as comparable, count(*) filter (where is_slipping) as slipping,
               count(*) filter (where status = 'Stopped') as stopped,
               sum(spend_jan_mar - spend_oct_dec) filter (where is_slipping) as lost,
               count(*) filter (where is_comparable and spend_oct_dec > 2 * spend_jan_mar) as doubled
        from marts.mart_household_status""").iloc[0]
    top = query("select max(running_share_of_loss) as share from marts.mart_contact_list where contact_rank <= 100")
    early = query("""
        select dropped, avg(is_slipping::int) as share from (
            select s.is_slipping, q.spend < 0.5 * s.spend_jan_mar as dropped
            from marts.mart_household_status s
            join (select household_id, sum(spend) as spend from marts.fct_household_month
                  where month_start between '2017-04-01' and '2017-06-01' group by 1) q using (household_id)
            where s.is_comparable) group by 1""").set_index("dropped").share
    return {**row.to_dict(), "top100": top.share[0], "early": early[True], "not_early": early[False]}


def what_to_do():
    f, effect = facts(), report("campaign_effect.json")
    st.title("Contact 100 slipping customers first, and test the next campaign")
    st.write("For a marketing manager choosing who to contact and which coupon campaigns to fund.")
    a, b, c = st.columns(3)
    a.metric("Slipping households", f"{f['slipping']:,.0f}", help="Spent less than half as much in Oct–Dec as in Jan–Mar.")
    b.metric("Share of households", f"{f['slipping'] / f['comparable']:.0%}", help=f"Of {f['comparable']:,.0f} that shopped in Jan–Mar.")
    c.metric("Spend lost", money(f["lost"]), help="Their Jan–Mar spend minus their Oct–Dec spend.")

    st.subheader("What to do")
    st.markdown(plain(
        f"1. **Contact the top 100 on the list first.** They account for {f['top100']:.0%} of the spend lost.\n"
        f"2. **Check every quarter, not once a year.** Of households whose spend had already halved by April–June, "
        f"{f['early']:.0%} were slipping at the end of the year, against {f['not_early']:.0%} of the others.\n"
        f"3. **Hold some households back from the next campaign.** Past results can't show whether campaigns raised "
        f"spending. A random test with about {effect['test_size']['households_per_group']['$5']} households in each "
        f"group could detect a $5 weekly gain per household."))

    st.subheader("Slipping households spent less almost every month")
    frame = query("""select month_start as month, sum(spend) as spend from marts.fct_household_month
                     join marts.mart_household_status using (household_id) where is_slipping group by 1 order by 1""")
    st.altair_chart(charts.line(frame, "month", "spend", "Spend by slipping households"), width="stretch")
    st.caption(plain(
        f"Some of this is ordinary ups and downs: {f['doubled']:,.0f} other households more than doubled their spend over the "
        "same period. The source relabelled the dates, so this shows a pattern over one year, not the real year 2017."))


def slipping():
    st.title("Slipping customers stopped coming, more than they cut their baskets")
    change = query("""
        select sum(m.baskets) filter (where month_start < '2017-04-01') / count(distinct household_id) as trips_before,
               sum(m.baskets) filter (where month_start >= '2017-10-01') / count(distinct household_id) as trips_after,
               sum(m.spend) filter (where month_start < '2017-04-01') / sum(m.baskets) filter (where month_start < '2017-04-01') as basket_before,
               sum(m.spend) filter (where month_start >= '2017-10-01') / sum(m.baskets) filter (where month_start >= '2017-10-01') as basket_after
        from marts.fct_household_month m join marts.mart_household_status s using (household_id) where s.is_slipping""").iloc[0]
    a, b = st.columns(2)
    a.metric("Trips per household, Oct–Dec", f"{change.trips_after:.1f}",
             f"{change.trips_after / change.trips_before - 1:.0%} from {change.trips_before:.1f} in Jan–Mar")
    b.metric("Spend per trip, Oct–Dec", f"${change.basket_after:.2f}",
             f"{change.basket_after / change.basket_before - 1:.0%} from ${change.basket_before:.2f} in Jan–Mar")

    st.subheader("Which customer groups the lost spend came from")
    groups = query("""select segment, count(*) as households, sum(spend_lost) as lost from marts.mart_contact_list
                      group by 1 order by lost desc""")
    groups["text"] = [f"{money(l)} from {h} households" for l, h in zip(groups.lost, groups.households)]
    st.altair_chart(charts.bars(groups, "segment", "lost", "text", "Spend lost", [groups.segment[0]]), width="stretch")

    st.subheader("Contact list")
    left, right = st.columns([2, 1])
    chosen = left.multiselect("Customer group", list(groups.segment), placeholder="All groups")
    status = right.selectbox("Status", ["All", "Slipping", "Stopped"])
    table = query("""select contact_rank, household_id, status, segment, spend_jan_mar, spend_oct_dec, spend_lost,
                            days_since_last_basket, campaigns_sent, used_a_coupon from marts.mart_contact_list order by 1""")
    if chosen:
        table = table[table.segment.isin(chosen)]
    if status != "All":
        table = table[table.status == status]
    st.dataframe(table, hide_index=True, width="stretch", height=380, column_config={
        "contact_rank": "Rank", "household_id": "Household", "status": "Status", "segment": "Group",
        "spend_jan_mar": st.column_config.NumberColumn("Jan–Mar", format="$%.0f"),
        "spend_oct_dec": st.column_config.NumberColumn("Oct–Dec", format="$%.0f"),
        "spend_lost": st.column_config.NumberColumn("Lost", format="$%.0f"),
        "days_since_last_basket": "Days since last trip", "campaigns_sent": "Campaigns sent",
        "used_a_coupon": "Used a coupon"})
    st.caption(plain(f"{len(table)} households, {money(table.spend_lost.sum())} lost. Household numbers are codes. "
                     "The data has no names or contact details."))
    st.download_button("Download this list (CSV)", table.to_csv(index=False), "contact_list.csv", "text/csv")


def campaigns():
    effect = report("campaign_effect.json")
    during, before, gap = (effect[k] for k in ("during_campaign", "before_campaign", "difference"))
    st.title("Past campaigns can't be shown to have raised spending")
    st.markdown(plain(
        f"Households sent a campaign spent **${during['gap']:.2f} a week more** than similar households that weren't. "
        f"But they were already spending **${before['gap']:.2f} a week more** in the eight weeks before it started, when "
        f"nothing had been sent. The remaining ${gap['gap']:.2f} could be chance: its likely range runs from "
        f"−${abs(gap['low']):.2f} to ${gap['high']:.2f}."))
    frame = pd.DataFrame([{"when": label, **effect[key]} for label, key in (
        ("During the campaign", "during_campaign"), ("Before it started", "before_campaign"),
        ("Difference", "difference"))])
    st.altair_chart(charts.ranges(frame, "when", "gap", "low", "high", "Extra weekly spend per household sent a campaign"),
                    width="stretch")
    st.caption(f"Average of {effect['campaigns_compared']} campaigns with enough data before and during. Lines show 95% ranges.")

    st.subheader("Type A campaigns had the most coupon use")
    use = query("""select campaign_type, avg(used_a_coupon::int) as rate, count(*) as mailings from marts.fct_campaign_mailings
                   join marts.dim_campaign using (campaign_id) group by 1 order by rate desc""")
    use["text"] = [f"{r:.1%} of {m:,} mailings" for r, m in zip(use.rate, use.mailings)]
    st.altair_chart(charts.bars(use, "campaign_type", "rate", "text", "Coupon use rate", ["Type A"]), width="stretch")
    st.write("Type A coupons were picked for each household from what it had bought before. That makes Type A the best one "
             "to test first, but people may have used the coupons on things they would have bought anyway.")

    st.subheader("Every campaign")
    table = query("""select c.campaign_id::int as campaign, c.campaign_type, c.start_date, c.end_date, count(*) as sent,
                            100 * avg(m.used_a_coupon::int) as rate, c.is_fully_in_data
                     from marts.dim_campaign c join marts.fct_campaign_mailings m using (campaign_id)
                     group by all order by sent desc""")
    st.dataframe(table, hide_index=True, width="stretch", column_config={
        "campaign": "Campaign", "campaign_type": "Type", "start_date": st.column_config.DateColumn("Start", format="D MMM"),
        "end_date": st.column_config.DateColumn("End", format="D MMM"),
        "sent": "Households sent", "rate": st.column_config.NumberColumn("Used a coupon", format="%.1f%%"),
        "is_fully_in_data": "Fully in the data"})


def result(answer):
    """Show an answer with its working."""
    if answer.kind == "error":
        st.warning(answer.text)
        return
    if answer.kind == "refuse":
        st.info("I can't answer that from this data. " + plain(answer.text))
        return
    st.markdown(plain(answer.text))
    if answer.kind == "definition":
        for i, source in enumerate(answer.sources, 1):
            with st.expander(f"Source {i}: {source.title}"):
                st.markdown(plain(source.text))
        return
    metrics, keys = answer.plan.metrics, len(answer.columns) - len(answer.plan.metrics)
    if len(answer.rows) > 1 and keys == 1:
        name, value = answer.columns[0], answer.columns[1]
        frame = pd.DataFrame([(r[0], float(r[1] or 0)) for r in answer.rows], columns=["name", "value"])
        if answer.plan.time_grain and answer.plan.limit == 100:
            frame["name"] = pd.to_datetime(frame["name"])
            fmt = ".1%" if value in PERCENT else "$,.0f" if value in DOLLARS else ",.0f"
            st.altair_chart(charts.line(frame, "name", "value", analyst().catalog.label(value),
                                        "%d %b" if name == "week" else "%b", fmt), width="stretch")
        else:
            frame = frame.head(12)
            frame["name"] = [answer_key(answer, v) for v in frame["name"]]
            frame["text"] = [show(value, v) for v in frame["value"]]
            st.altair_chart(charts.bars(frame, "name", "value", "text", analyst().catalog.label(value),
                                        [frame["name"][0]]), width="stretch")
    if len(answer.rows) > 1:
        rows = [[answer_key(answer, v, c) for v, c in zip(r[:keys], answer.columns)]
                + [show(m, v) for m, v in zip(metrics, r[keys:])] for r in answer.rows]
        with st.expander("Table"):
            st.dataframe(pd.DataFrame(rows, columns=[analyst().catalog.label(c) for c in answer.columns]),
                         hide_index=True, width="stretch")
    with st.expander("How this was worked out"):
        for metric in metrics:
            st.markdown(plain(f"**{analyst().catalog.label(metric)}:** {analyst().catalog.metrics[metric]['description']}"))
        st.code(answer.sql, language="sql")


def answer_key(answer, value, column=None):
    return Analyst.key(answer.plan, column or answer.columns[0], value)


def ask():
    st.title("Ask the data")
    bot = analyst()
    st.write("Ask about spending, customer groups or campaigns. The AI picks the metric, code works out the number, and "
             "you can check the SQL behind it.")
    today, used = dt.date.today(), usage()
    if used["day"] != today:
        used.update(day=today, count=0)
    mine = st.session_state.setdefault("asked", 0)
    open_for_questions = bot.client is not None and mine < SESSION_LIMIT and used["count"] < DAILY_LIMIT
    with st.form("ask", clear_on_submit=False, border=False):
        question = st.text_input("Your question", max_chars=300, disabled=not open_for_questions,
                                 placeholder="Which age group is slipping the most?")
        sent = st.form_submit_button("Ask", type="primary", disabled=not open_for_questions)
    if bot.client is not None:
        st.caption("Your question goes to Google Gemini, and Google may use it to train its models. Please don't type "
                   "personal details.")
    if bot.client is None:
        st.info("The AI isn't switched on here yet. The ready-made questions below work without it.")
    elif not open_for_questions:
        st.info("The limit for AI questions has been reached. The ready-made questions below still work.")
    if sent and question.strip():
        st.session_state.asked += 1
        used["count"] += 1
        with st.spinner("Working it out"):
            st.session_state.answer = (question, bot.ask(question), True)

    st.markdown("**Ready-made questions** (no AI used)")
    texts = {q["id"]: q["question"] for q in json.loads((ROOT / "ai" / "questions.json").read_text())}
    plans = {p["id"]: p["plan"] for p in json.loads((ROOT / "ai" / "ready_made.json").read_text())}
    columns = st.columns(2)
    for i, key in enumerate(READY):
        if columns[i % 2].button(texts[key], key=key, width="stretch"):
            st.session_state.answer = (texts[key], bot.run(to_plan(plans[key])), False)
    if "answer" in st.session_state:
        question, answer, by_ai = st.session_state.answer
        st.divider()
        st.markdown(f"##### {plain(question)}")
        result(answer)
        if by_ai and answer.models:
            st.caption(f"{answer.seconds:.1f} seconds. Model: {answer.models[-1]}.")


def how_it_works():
    st.title("How it works, and what to be careful about")
    st.markdown(
        "The purchases are loaded into PostgreSQL, then cleaned, tested and turned into 14 metrics with dbt. This app reads "
        "a copy of the finished tables, and it uses the same metric definitions as the Power BI report.\n\n"
        "The AI fills in a form with a metric, a split and any filters. Code checks the form and builds the SQL. For "
        "questions about meaning, it answers from the notes below and links to the passage it used.")
    score = report("ai_test.json")
    st.subheader("How often the AI is right")
    if score:
        kinds = score["by_kind"]
        st.markdown(f"**{score['passed']} of {score['questions']}** test questions, on {score['run_at'][:10]}: "
                    f"{kinds['number'][0]} of {kinds['number'][1]} numbers, {kinds['definition'][0]} of "
                    f"{kinds['definition'][1]} definitions, and {kinds['refuse'][0]} of {kinds['refuse'][1]} questions it "
                    "should refuse. The questions were written before the AI was built.")
        first, fresh = report("ai_test_first_run.json"), report("ai_test_fresh.json")
        if first:
            st.markdown(f"The first run scored {first['passed']} of {first['questions']}, because the AI left out filters such "
                        "as a department. The form now makes it fill in every field."
                        + (f" On {fresh['questions']} new questions written before that fix, it gets **{fresh['passed']}** "
                           "right." if fresh else ""))
        wrong = [r for r in score["results"] + (fresh["results"] if fresh else []) if not r["passed"]]
        if wrong:
            with st.expander(f"The {len(wrong)} it got wrong"):
                for r in wrong:
                    st.markdown(plain(f"**{r['question']}** {r['answer']}"))
    else:
        st.write("The 40-question test hasn't been run yet, so there is no score to show.")
    st.subheader("Definitions and limits")
    for passage in passages():
        with st.expander(passage.title):
            st.markdown(plain(passage.text))
    st.markdown(f"[Code and tests on GitHub]({REPO})")


st.navigation([
    st.Page(what_to_do, title="What to do", icon=":material/flag:", default=True),
    st.Page(slipping, title="Slipping customers", icon=":material/trending_down:"),
    st.Page(campaigns, title="Campaigns", icon=":material/sell:"),
    st.Page(ask, title="Ask the data", icon=":material/chat:"),
    st.Page(how_it_works, title="How it works", icon=":material/info:"),
], position="top").run()
