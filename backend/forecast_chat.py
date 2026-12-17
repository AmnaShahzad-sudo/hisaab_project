"""
Answers forecast questions in the Copilot ("sugar sales next week?").

No language model is involved: the question is matched to a period, a
product or category and a measure, and forecasting.py does the numbers.
"""

import re

import pandas as pd

import analytics
import forecasting

PERIOD = re.compile(r"\b(?:next|coming|upcoming|following)\s+(?:(\d+)\s+)?(day|week|month|year)s?\b")
FORECAST_WORDS = re.compile(r"\b(forecast\w*|predict\w*|projection\w*|projected)\b")
FUTURE_WORDS = re.compile(r"\b(tomorrow|future|upcoming|will|expected|expect)\b")
SALES_WORDS = re.compile(r"\b(sales?|sell|sold|revenue|income|money|earn|units?|make)\b")
UNIT_WORDS = re.compile(r"\b(how many|units?|quantity|pieces)\b")
INCREASE_WORDS = re.compile(r"\b(increase|rise|grow|higher)\b|\bgo up\b")
RANKING_WORDS = re.compile(
    r"\b(which|what) (products?|items?|category|categories|customers?|day)\b"
    r"|\bwho\b|\bcustomers?\b|\btop \d*|\b(per|each|every|by) (product|item|category|customer)"
)


def is_forecast_question(question):
    q = question.lower()
    if FORECAST_WORDS.search(q):
        return True
    return bool(SALES_WORDS.search(q) and (PERIOD.search(q) or FUTURE_WORDS.search(q)))


def _period(q):
    """(grain, horizon) asked for; the default is the next 7 days."""
    if re.search(r"\btomorrow\b", q):
        return "day", 1
    match = PERIOD.search(q)
    if match:
        count, unit = int(match.group(1) or 1), match.group(2)
        if unit == "year":
            return "month", max(1, min(count * 12, 30))
        return unit, max(1, min(count, 30))
    if "year" in q or INCREASE_WORDS.search(q):
        return "month", 12
    if "month" in q:
        return "month", 1
    if "week" in q:
        return "week", 1
    return "day", 7


def _find_value(q, values):
    """
    The product or category named in the question, or None. The full name
    wins ("rice 5kg"); otherwise one distinctive word is enough ("rice"),
    as long as it points to a single value.
    """
    values = [str(v) for v in values]
    for value in sorted(values, key=len, reverse=True):
        if re.search(rf"\b{re.escape(value.lower())}(s|es)?\b", q):
            return value
    words = set(re.findall(r"[^\W\d_]{3,}", q))
    words |= {w[:-1] for w in words if w.endswith("s")}
    hits = [
        v for v in values
        if any(w in words for w in re.findall(r"[^\W\d_]{3,}", v.lower()))
    ]
    return hits[0] if len(hits) == 1 else None


def _date_label(period, grain):
    date = pd.Timestamp(period)
    if grain == "month":
        return date.strftime("%B %Y")
    if grain == "week":
        return f"the week of {date.strftime('%d %b %Y')}"
    return date.strftime("%d %b %Y")


def _plural(count, word):
    return f"{count} {word}{'' if count == 1 else 's'}"


def answer(question, s, filter_text=None):
    q = question.lower()

    def reply(text, calculation):
        if filter_text:
            calculation += f" Filter: {filter_text}."
        return {"question": question, "answer": text,
                "calculation": calculation, "source": "forecast"}

    data_end = None
    if s.has("date") and s.frame["date"].notna().any():
        data_end = s.frame["date"].max()

    # narrow to the product or category the question names
    subject, rows = None, s
    for role in ("product", "category"):
        if subject is None and s.has(role):
            subject = _find_value(q, s.frame[role].dropna().unique())
            if subject is not None:
                rows, _ = analytics.apply_filters(s, **{role: subject})

    if subject is None and RANKING_WORDS.search(q):
        return reply(
            "I can forecast your total sales, or one product or category at a "
            "time, but I can't rank them by future sales yet. Try \"forecast "
            "<product name> sales for next week\".",
            "No forecast was run.",
        )

    measure = "quantity" if UNIT_WORDS.search(q) and s.has("quantity") else "revenue"
    grain, horizon = _period(q)
    asks_increase = bool(INCREASE_WORDS.search(q))

    def run(periods):
        return forecasting.forecast(
            rows, None, "copilot", grain, periods, "best", filter_text,
            measure=measure, data_end=data_end,
        )

    try:
        result = run(horizon)
        if result["incomplete_period"]:
            # "next week" means the week after the half-finished one
            result = run(horizon + 1)
            result["forecast"] = result["forecast"][1:]
    except ValueError as error:
        return reply(
            f"I can't forecast sales from this dataset: {error}",
            "Forecasting requires valid date and revenue/amount columns.",
        )

    def amount(value):
        if measure == "quantity":
            return f"{value:,.0f} unit{'' if round(value) == 1 else 's'}"
        return f"Rs. {value:,.0f}"

    what = f"{subject} sales" if subject else "total sales"
    latest = result["history"][-1]["actual"]
    metrics = result["evaluation"]["metrics"]
    chosen, naive = metrics[result["model"]], metrics["naive"]
    if not result["evaluation"]["test_points"]:
        validation = "not enough history to measure the error"
    elif result["model"] == "naive":
        validation = f"average error on recent {grain}s {amount(naive['mae'])}"
    else:
        validation = (
            f"average error on recent {grain}s {amount(chosen['mae'])}, against "
            f"{amount(naive['mae'])} for the naive baseline"
        )
    basis = "units sold" if measure == "quantity" else (s.revenue_formula or "sales")
    calculation = (
        f"{result['model_label']} model on {what} per {grain} "
        f"({result['period_start']} to {result['period_end']}); {validation}. "
        f"Based on {basis}."
    )

    future = result["forecast"]
    total = sum(point["value"] for point in future)
    peak = max(future, key=lambda point: point["value"])
    span = _plural(horizon, grain)

    if not result["evaluation"]["enough_history"]:
        history = _plural(len(result["history"]), grain)
        purpose = "say when sales will increase" if asks_increase else "forecast reliably"
        return reply(
            f"I only have {history} of history for {what}, which isn't enough to "
            f"{purpose}. As a rough guide, the naive baseline repeats the last full "
            f"{grain}: about {amount(latest)} per {grain}.",
            calculation,
        )

    if asks_increase:
        first = next((p for p in future if p["value"] > latest), None)
        if first is None:
            text = (f"The {result['model_label']} forecast for {what} does not rise "
                    f"above the latest {grain} ({amount(latest)}) in the next {span}.")
        else:
            text = (f"The {result['model_label']} forecast for {what} first rises above "
                    f"the latest {grain} in {_date_label(first['period'], grain)}: about "
                    f"{amount(first['value'])}, against {amount(latest)}.")
        return reply(text, calculation)

    if horizon == 1:
        when = f"{'on' if grain == 'day' else 'in'} {_date_label(future[0]['period'], grain)}"
        return reply(f"Forecast for {what} {when}: about {amount(total)}.", calculation)

    text = (f"Forecast for {what} from {_date_label(future[0]['period'], grain)} to "
            f"{_date_label(future[-1]['period'], grain)} ({span}): about {amount(total)}.")
    if peak["value"] > min(p["value"] for p in future):
        text += (f" The highest {grain} is {_date_label(peak['period'], grain)} "
                 f"at about {amount(peak['value'])}.")
    return reply(text, calculation)
