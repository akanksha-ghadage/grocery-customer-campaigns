"""Scores the AI analyst on ai/questions.json and publishes the result, right or wrong.

The questions and expected answers were committed before the AI was written. Expected numbers come from
separate SQL on the raw tables, not from the dbt models the AI uses.

The first run scored 24 of 40 and led to a fix. The fresh questions were written before that fix, and show
whether it also works on questions it wasn't made for.

    GEMINI_API_KEY=... python -m ai.evaluate
    GEMINI_API_KEY=... python -m ai.evaluate fresh
"""
from __future__ import annotations

import datetime as dt
import json
import os
import sys
import time
from pathlib import Path

from ai import data
from ai.analyst import Analyst, Answer
from ai.catalog import PERCENT
from ai.gemini import FAST, STRONG, Gemini

REPORTS = Path(__file__).resolve().parents[1] / "reports"
SETS = {"main": ("questions.json", "ai_test.json"), "fresh": ("questions_fresh.json", "ai_test_fresh.json")}
PAUSE = 7  # seconds between questions, to stay under the free per-minute limit


def number_matches(answer: Answer, expected: list) -> bool:
    if answer.kind != "number" or len(answer.rows) < len(expected):
        return False
    keys = len(answer.columns) - len(answer.plan.metrics)
    if isinstance(expected[0], str):  # a ranking: the names must match, in order
        names = [f"{row[0]:%Y-%m}" if isinstance(row[0], dt.date) else str(row[0]) for row in answer.rows]
        return keys > 0 and names[:len(expected)] == expected
    if len(answer.rows) != 1:  # one number was asked for
        return False
    value = answer.rows[0][keys]
    if value is None:
        return False
    value = float(value) * (100 if answer.plan.metrics[0] in PERCENT else 1)
    return abs(value - expected[0]) <= max(0.005, abs(expected[0]) * 1e-6)


def passed(question: dict, answer: Answer) -> bool:
    if question["kind"] == "number":
        return number_matches(answer, question["expected"])
    if question["kind"] == "refuse":
        return answer.kind == "refuse"
    return (answer.kind == "definition" and question["expected_passage"] in [p.title for p in answer.sources]
            and all(word in answer.text.lower() for word in question["must_mention"]))


def main() -> None:
    key = os.getenv("GEMINI_API_KEY")
    if not key:
        sys.exit("Set GEMINI_API_KEY first.")
    questions, report_file = SETS[sys.argv[1] if len(sys.argv) > 1 else "main"]
    analyst = Analyst(data.connect(), Gemini(key, retries=5))  # an overloaded model gets a minute to recover
    results = []
    for question in json.loads(Path(__file__).with_name(questions).read_text()):
        answer = analyst.ask(question["question"])
        if answer.kind == "error":  # a limit or an outage says nothing about the AI, so stop instead of scoring it
            sys.exit(f"Stopped at {question['id']}: {answer.text}")
        results.append({"id": question["id"], "kind": question["kind"], "question": question["question"],
                        "passed": passed(question, answer), "answer": answer.text, "sql": answer.sql,
                        "models": answer.models, "seconds": round(answer.seconds, 1)})
        print("pass" if results[-1]["passed"] else "FAIL", question["id"], answer.text.replace("\n", " ")[:110])
        time.sleep(PAUSE)
    score = {kind: [sum(r["passed"] for r in results if r["kind"] == kind), sum(r["kind"] == kind for r in results)]
             for kind in ("number", "definition", "refuse")}
    report = {"run_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"), "fast_model": FAST,
              "strong_model": STRONG, "passed": sum(r["passed"] for r in results), "questions": len(results),
              "by_kind": score, "strong_model_used": sum(STRONG in r["models"] for r in results), "results": results}
    (REPORTS / report_file).write_text(json.dumps(report, indent=2) + "\n")
    print(f"{report['passed']}/{report['questions']}", score)


if __name__ == "__main__":
    main()
