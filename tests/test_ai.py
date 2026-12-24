"""Checks that need no AI key and no database: they use the app's data files."""
import json
from pathlib import Path

import pytest

from ai import data
from ai.analyst import Analyst, to_plan
from ai.catalog import YEAR_ONLY, Plan, PlanError
from ai.evaluate import passed
from ai.gemini import FAST, STRONG, GeminiError

AI = Path(__file__).resolve().parents[1] / "ai"
QUESTIONS = {q["id"]: q for q in json.loads((AI / "questions.json").read_text())}
READY = json.loads((AI / "ready_made.json").read_text())


def form(*metrics, **fields):
    blank = {"group_by": [], "time_grain": "none", "filters": [], "start_date": "", "end_date": "", "order": "desc",
             "limit": 0, "reason": ""}
    return {"action": "metric", "metrics": list(metrics), **blank, **fields}


class FakeGemini:
    def __init__(self, *replies):
        self.replies, self.calls = list(replies), []

    def json(self, model, system, message, schema):
        self.calls.append((model, message))
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


@pytest.fixture(scope="session")
def analyst():
    return Analyst(data.connect())


def with_replies(analyst, *replies):
    client = FakeGemini(*replies)
    return Analyst(analyst.db, client, analyst.catalog, analyst.search), client


@pytest.mark.parametrize("item", READY, ids=lambda i: i["id"])
def test_metric_definitions_match_separate_sql(analyst, item):
    """The expected answers come from raw tables, so this also checks the dbt models."""
    answer = analyst.run(to_plan(item["plan"]))
    assert passed(QUESTIONS[item["id"]], answer), answer.text


def test_every_metric_runs_with_every_split_it_allows(analyst):
    catalog, ran = analyst.catalog, 0
    for metric in catalog.metrics:
        bases = {catalog.base(p)[0] for p in catalog.parts(metric)}
        for split in catalog.dimensions:
            if all(catalog._joins(b, split) for b in bases):
                grain = None if YEAR_ONLY in bases else "quarter"
                assert analyst.run(Plan([metric], [split], grain)).rows
                ran += 1
    assert ran > 80


def test_splits_add_up_to_the_total(analyst):
    total = analyst.run(Plan(["total_spend"])).rows[0][0]
    for split in ("department", "segment", "age_band", "status"):
        assert sum(r[1] for r in analyst.run(Plan(["total_spend"], [split])).rows) == total


@pytest.mark.parametrize("plan", [
    Plan([]), Plan(["profit"]), Plan(["total_spend"], ["phone_number"]), Plan(["baskets"], ["department"]),
    Plan(["slipping_share"], time_grain="month"), Plan(["total_spend"], start_date="2019-01-01"),
    Plan(["total_spend"], filters=[{"field": "department", "values": ["x' or 1=1 --"]}]),
    Plan(["total_spend"], order="desc; drop table x"), Plan(["total_spend"], limit=10**6),
    Plan(["total_spend"], time_grain="month'); drop table x --"),
])
def test_bad_requests_are_refused(analyst, plan):
    with pytest.raises(PlanError):
        analyst.catalog.sql(plan)


def test_app_database_cannot_read_files(analyst):
    with pytest.raises(Exception, match="disabled"):
        analyst.db.cursor().execute("select * from read_text('/etc/passwd')")


def test_strong_model_is_used_only_after_a_failed_check(analyst):
    good = form("total_spend")
    bot, client = with_replies(analyst, good)
    assert bot.ask("Total spend?").kind == "number" and [c[0] for c in client.calls] == [FAST]
    bot, client = with_replies(analyst, form("revenue"), good)
    assert bot.ask("Total spend?").models == [FAST, STRONG]
    assert "There is no metric called revenue" in client.calls[1][1]
    bot, _ = with_replies(analyst, *[form("revenue")] * 2)
    assert bot.ask("Total spend?").kind == "refuse"


def test_a_form_with_a_gap_goes_to_the_strong_model(analyst):
    gap = {"action": "metric", "metrics": ["total_spend"]}
    full = form("total_spend", filters=[{"field": "department", "values": ["DELI"]}])
    bot, client = with_replies(analyst, gap, full)
    assert "department: DELI" in bot.ask("Deli spend?").text and "left out group_by" in client.calls[1][1]


def test_refusals_and_errors_are_kept_apart(analyst):
    bot, _ = with_replies(analyst, {"action": "refuse", "reason": "No forecasts."})
    assert (bot.ask("Next year?").kind, ) == ("refuse", )
    bot, _ = with_replies(analyst, GeminiError("limit"))
    assert bot.ask("Total spend?").kind == "error"


def test_definitions_need_a_real_source(analyst):
    route = {"action": "definition"}
    bot, _ = with_replies(analyst, route, {"answer": "Under half. [1] Also this. [9]"})
    answer = bot.ask("What is a slipping household?")
    assert answer.sources[0].title == "Slipping household" and "[9]" not in answer.text
    bot, _ = with_replies(analyst, route, {"answer": "Trust me."})
    answer = bot.ask("What is a slipping household?")
    assert "Trust me" not in answer.text and answer.sources


@pytest.mark.parametrize("item", [q for q in QUESTIONS.values() if q["kind"] == "definition"], ids=lambda q: q["id"])
def test_search_finds_the_right_passage(analyst, item):
    assert item["expected_passage"] in [p.title for p in analyst.search.top(item["question"])]
