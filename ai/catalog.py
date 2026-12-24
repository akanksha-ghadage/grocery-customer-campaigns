"""Turns a request for metrics into SQL, using only the definitions in dbt.

The AI never writes SQL. It fills in a small form (metrics, splits, filters), and this module checks
the form against dbt/models/metrics/*.yml and builds one SELECT from it. An unknown metric, split or
value is refused with a message that says what is allowed.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

METRICS_DIR = Path(__file__).resolve().parents[1] / "dbt" / "models" / "metrics"
GRAINS = ("week", "month", "quarter")
AGGREGATES = {"sum": "sum({})", "count": "count({})", "count_distinct": "count(distinct {})"}
YEAR_ONLY = "household_status"  # compares two quarters, so it has no value for a single month
MAX_ROWS = 100
# Percentages, dollars and counts are shown differently.
PERCENT = {"slipping_share", "coupon_use_rate"}
DOLLARS = {"total_spend", "basket_spend_total", "spend_per_basket", "spend_per_active_household",
           "coupon_discount", "spend_lost_to_slipping"}


class PlanError(ValueError):
    """The request can't be answered as asked. The message is safe to show to people."""


@dataclass
class Plan:
    metrics: list[str]
    group_by: list[str] = field(default_factory=list)
    time_grain: str | None = None
    filters: list[dict] = field(default_factory=list)  # {"field": name, "values": [..]}
    start_date: str | None = None
    end_date: str | None = None
    order: str = "desc"  # by the first metric, unless split by time only
    limit: int = MAX_ROWS


class Catalog:
    def __init__(self, folder: Path = METRICS_DIR):
        self.metrics = {m["name"]: m for m in yaml.safe_load((folder / "metrics.yml").read_text())["metrics"]}
        self.models = {m["name"]: m for m in yaml.safe_load((folder / "semantic_models.yml").read_text())["semantic_models"]}
        self.measures, self.dimensions = {}, {}
        for model in self.models.values():
            for measure in model.get("measures", []):
                self.measures[measure["name"]] = (model["name"], measure)
            for dimension in model.get("dimensions", []):
                if dimension["type"] == "categorical":
                    self.dimensions[dimension["name"]] = (model["name"], dimension.get("expr", dimension["name"]))
        self.values: dict[str, list[str]] = {}

    def load_values(self, run) -> None:
        """Read the allowed values of each split from the data. `run` takes SQL and returns rows."""
        for name, (model, column) in self.dimensions.items():
            rows = run(f"select distinct {column} from {self.table(model)} where {column} is not null order by 1")
            self.values[name] = [str(row[0]).lower() if isinstance(row[0], bool) else str(row[0]) for row in rows]

    def table(self, model: str) -> str:
        return "marts." + re.fullmatch(r"ref\('(\w+)'\)", self.models[model]["model"]).group(1)

    def label(self, name: str) -> str:
        return self.metrics[name]["label"] if name in self.metrics else name.replace("_", " ").capitalize()

    def parts(self, metric: str) -> list[str]:
        """The simple metrics needed to work out a metric."""
        definition = self.metrics[metric]
        if definition["type"] == "ratio":
            return [definition["type_params"]["numerator"], definition["type_params"]["denominator"]]
        return [metric]

    def base(self, simple_metric: str) -> tuple[str, dict]:
        return self.measures[self.metrics[simple_metric]["type_params"]["measure"]]

    def join(self, base: str, dimension: str) -> tuple[str, str | None]:
        """(column, join clause) that brings a split onto a base table, or PlanError if they don't connect."""
        model, column = self.dimensions[dimension]
        if model == base:
            return f"base.{column}", None
        keys = {e["name"]: e for e in self.models[base]["entities"]}
        for entity in self.models[model]["entities"]:
            if entity["type"] == "primary" and entity["name"] in keys:
                on = f"{model}.{entity['expr']} = base.{keys[entity['name']]['expr']}"
                return f"{model}.{column}", f"inner join {self.table(model)} as {model} on {on}"
        raise PlanError(f"{self.label(base)} can't be split or filtered by {dimension.replace('_', ' ')}.")

    def check(self, plan: Plan) -> None:
        if not plan.metrics:
            raise PlanError("No metric was chosen.")
        for name in plan.metrics:
            if name not in self.metrics:
                raise PlanError(f"There is no metric called {name}.")
        for name in [*plan.group_by, *(f.get("field") for f in plan.filters)]:
            if name not in self.dimensions:
                raise PlanError(f"There is no split called {name}.")
        for item in plan.filters:
            if not item.get("values"):
                raise PlanError(f"The filter on {item['field']} has no value.")
            unknown = [v for v in item["values"] if v not in self.values.get(item["field"], [])]
            if unknown:
                raise PlanError(f"{', '.join(map(str, unknown))} isn't a value of {item['field'].replace('_', ' ')}.")
        if plan.time_grain not in (None, *GRAINS):
            raise PlanError(f"Time can be split by {', '.join(GRAINS)}.")
        for day in (plan.start_date, plan.end_date):
            if day is not None and not re.fullmatch(r"2017-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])", day):
                raise PlanError("The data covers one year, labelled 2017.")
        if plan.start_date and plan.end_date and plan.start_date > plan.end_date:
            raise PlanError("The start date is after the end date.")
        if plan.order not in ("asc", "desc") or not isinstance(plan.limit, int) or not 1 <= plan.limit <= MAX_ROWS:
            raise PlanError(f"Order must be asc or desc, and the limit 1 to {MAX_ROWS}.")

    def _aggregate(self, metric: str, plan: Plan) -> str:
        base, measure = self.base(metric)
        joins, columns, where = {}, [], []
        dated = plan.time_grain or plan.start_date or plan.end_date
        if dated and base == YEAR_ONLY:
            raise PlanError(f"{self.label(metric)} compares January to March with October to December, "
                            "so it can't be shown for other dates.")
        time_column = f"base.{self.models[base].get('defaults', {}).get('agg_time_dimension')}"
        if plan.time_grain:
            columns.append((f"date_trunc('{plan.time_grain}', {time_column})::date", plan.time_grain))
        for name in plan.group_by:
            column, clause = self.join(base, name)
            joins |= {clause: None} if clause else {}
            columns.append((column, name))
        for item in plan.filters:
            column, clause = self.join(base, item["field"])
            joins |= {clause: None} if clause else {}
            values = ", ".join("'" + str(v).replace("'", "''") + "'" for v in item["values"])
            where.append(f"{column}::text in ({values})")
        if plan.start_date:
            where.append(f"{time_column} >= '{plan.start_date}'")
        if plan.end_date:
            where.append(f"{time_column} <= '{plan.end_date}'")
        # Measures name plain columns, so point them at the base table before joining others.
        expression = re.sub(r"\b(?!case\b|when\b|then\b|else\b|end\b|int\b|\d)([a-z_]+)\b", r"base.\1", measure["expr"])
        lines = ["select"]
        lines += [f"    {column} as {alias}," for column, alias in columns]
        lines.append(f"    {AGGREGATES[measure['agg']].format(expression)} as {metric}")
        lines.append(f"from {self.table(base)} as base")
        lines += list(joins)
        if where:
            lines.append("where " + "\n  and ".join(where))
        if columns:
            lines.append("group by " + ", ".join(str(i + 1) for i in range(len(columns))))
        return "\n".join(lines)

    def sql(self, plan: Plan) -> str:
        self.check(plan)
        keys = ([plan.time_grain] if plan.time_grain else []) + plan.group_by
        simple = list(dict.fromkeys(p for metric in plan.metrics for p in self.parts(metric)))
        steps = [f"{name}_part as (\n" + "\n".join("    " + l for l in self._aggregate(name, plan).split("\n")) + "\n)"
                 for name in simple]
        outputs = []
        for metric in plan.metrics:
            parts = self.parts(metric)
            if len(parts) == 2:
                outputs.append(f"{parts[0]}::double precision / nullif({parts[1]}, 0) as {metric}")
            else:
                outputs.append(f"{metric} as {metric}")
        source = f"{simple[0]}_part"
        for name in simple[1:]:
            source += f"\nfull join {name}_part using ({', '.join(keys)})" if keys else f"\ncross join {name}_part"
        order = ""
        if keys:
            by_time = plan.time_grain and not plan.group_by and plan.limit == MAX_ROWS
            order = (f"\norder by {plan.time_grain}" if by_time
                     else f"\norder by {plan.metrics[0]} {plan.order} nulls last, {', '.join(keys)}")
        select = ",\n    ".join([*keys, *outputs])
        return f"with " + ",\n".join(steps) + f"\nselect\n    {select}\nfrom {source}{order}\nlimit {plan.limit}"

    def describe(self) -> str:
        """The metrics and splits, written out for the AI."""
        lines = ["METRICS"]
        for name, metric in self.metrics.items():
            bases = {self.base(part)[0] for part in self.parts(name)}
            splits = [d for d in self.dimensions if all(self._joins(b, d) for b in bases)]
            dates = "no dates" if YEAR_ONLY in bases else "dates allowed"
            lines.append(f"- {name}: {metric['description']} ({dates}; splits: {', '.join(splits)})")
        lines.append("SPLITS AND THEIR EXACT VALUES")
        lines += [f"- {name}: {' | '.join(values)}" for name, values in self.values.items()]
        return "\n".join(lines)

    def _joins(self, base: str, dimension: str) -> bool:
        try:
            self.join(base, dimension)
            return True
        except PlanError:
            return False


def show(metric: str, value) -> str:
    if value is None:
        return "no value"
    if metric in PERCENT:
        return f"{100 * value:.1f}%"
    if metric in DOLLARS:
        return f"${value:,.2f}"
    return f"{value:,.0f}"
