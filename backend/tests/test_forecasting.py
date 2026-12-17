import numpy as np
import pandas as pd
import pytest

import copilot
from analytics import Standardized
from forecast_chat import is_forecast_question
from forecasting import _predict, _series, forecast


def test_forecast_models_use_only_the_training_series():
    values = np.array([2.0, 4.0, 6.0, 8.0])

    assert _predict(values, 2, "naive", 2).tolist() == [8.0, 8.0]
    assert _predict(values, 2, "moving_average", 2).tolist() == [7.0, 7.0]
    assert _predict(values, 2, "linear_trend", 2).tolist() == [10.0, 12.0]


def test_daily_series_fills_days_without_sales():
    frame = pd.DataFrame({
        "date": pd.to_datetime(["2026-01-01", "2026-01-03", "2026-01-03"]),
        "revenue": [2, 4, 6],
    })
    series, _ = _series(Standardized(frame, {}, "Amount"), "day")

    assert series.index.strftime("%Y-%m-%d").tolist() == [
        "2026-01-01", "2026-01-02", "2026-01-03"
    ]
    assert series.tolist() == [2.0, 0.0, 10.0]


def test_monthly_series_uses_month_start_periods():
    frame = pd.DataFrame({
        "date": pd.to_datetime(["2026-01-03", "2026-03-10"]),
        "revenue": [5, 9],
    })
    series, _ = _series(
        Standardized(frame, {}, "Amount"), "month", data_end="2026-03-31"
    )

    assert series.index.strftime("%Y-%m-%d").tolist() == [
        "2026-01-01", "2026-02-01", "2026-03-01"
    ]
    assert series.tolist() == [5.0, 0.0, 9.0]


def test_short_history_uses_naive_baseline():
    frame = pd.DataFrame({
        "date": pd.date_range("2026-01-01", periods=3),
        "revenue": [10, 12, 14],
    })
    result = forecast(
        Standardized(frame, {}, "Amount"), 1, "cleaned", horizon=2
    )

    assert result["model"] == "naive"
    assert result["evaluation"]["enough_history"] is False
    assert [point["value"] for point in result["forecast"]] == [14.0, 14.0]


def test_forecast_endpoint_and_excel_export(client, sample):
    uploaded = client.post(
        "/upload",
        files={"file": ("khata_messy.csv", sample("khata_messy.csv"))},
    )
    assert uploaded.status_code == 200, uploaded.text
    dataset_id = uploaded.json()["id"]
    client.post(f"/datasets/{dataset_id}/clean")

    daily = client.get("/forecast", params={"dataset_id": dataset_id})
    assert daily.status_code == 200, daily.text
    result = daily.json()
    assert result["grain"] == "day"
    assert len(result["forecast"]) == 7
    assert result["forecast"][0]["period"] == "2026-12-14"
    assert set(result["evaluation"]["metrics"]) == {
        "naive", "seasonal_naive", "moving_average", "linear_trend",
        "exponential_smoothing",
    }

    weekly = client.get("/forecast", params={
        "dataset_id": dataset_id, "grain": "week", "horizon": 2,
    })
    assert weekly.status_code == 200, weekly.text
    assert len(weekly.json()["forecast"]) == 2

    monthly = client.get("/forecast", params={
        "dataset_id": dataset_id, "grain": "month", "horizon": 12,
    })
    assert monthly.status_code == 200, monthly.text
    assert len(monthly.json()["forecast"]) == 12
    assert monthly.json()["forecast"][0]["period"] == "2027-01-01"

    export = client.get("/forecast/export", params={"dataset_id": dataset_id})
    assert export.status_code == 200
    assert export.headers["content-type"].startswith(
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    assert export.content.startswith(b"PK")


def test_forecast_requires_date_and_revenue_roles(client):
    uploaded = client.post(
        "/upload",
        files={"file": ("quantities.csv", b"Product,Quantity\nTea,2\nRice,3\n")},
    )
    assert uploaded.status_code == 200, uploaded.text

    response = client.get("/forecast", params={"dataset_id": uploaded.json()["id"]})
    assert response.status_code == 400
    assert "date and revenue" in response.json()["detail"]


def test_chat_forecast_question_does_not_require_a_model(client, sample, monkeypatch):
    uploaded = client.post(
        "/upload",
        files={"file": ("khata_messy.csv", sample("khata_messy.csv"))},
    )
    dataset_id = uploaded.json()["id"]
    client.post(f"/datasets/{dataset_id}/clean")

    def no_model_call(*_args, **_kwargs):
        raise AssertionError("Forecast questions should not call the language model.")

    monkeypatch.setattr(copilot.nl2sql, "answer_with_sql", no_model_call)
    response = client.post("/copilot", params={
        "dataset_id": dataset_id,
        "question": "Next year, when will my sales increase?",
    })

    assert response.status_code == 200
    result = response.json()
    assert result["source"] == "forecast"
    assert "1 month of history" in result["answer"]
    assert "naive baseline" in result["answer"].lower()


# ------------------------------------------------ engine: edge cases


def _daily(values, start="2026-01-05", **columns):
    frame = pd.DataFrame({
        "date": pd.date_range(start, periods=len(values)), "revenue": values, **columns,
    })
    return Standardized(frame, {"product": "Item"}, "Amount")


def test_forecast_is_never_negative():
    assert (_predict(np.array([100.0, 60.0, 20.0]), 5, "linear_trend", 7) >= 0).all()


def test_seasonal_naive_repeats_the_last_week_and_wins_on_weekly_pattern():
    week = [10, 20, 30, 40, 50, 200, 5]
    result = forecast(_daily(week * 5), 1, "x", horizon=9, model="seasonal_naive")
    assert [p["value"] for p in result["forecast"]] == week + [10, 20]
    metrics = result["evaluation"]["metrics"]
    assert metrics["seasonal_naive"]["mae"] == 0 < metrics["naive"]["mae"]


def test_unfinished_final_week_is_not_used_as_history():
    # three full weeks from a Monday, then only two days of the next week
    result = forecast(_daily([10] * 23), 1, "x", grain="week", horizon=2)
    assert result["incomplete_period"] == "2026-01-26"
    assert [h["actual"] for h in result["history"]] == [70, 70, 70]
    assert result["forecast"][0] == {"period": "2026-01-26", "value": 70}
    assert "not complete" in result["note"]


def test_periods_after_a_products_last_sale_count_as_zero():
    result = forecast(_daily([10, 10]), 1, "x", data_end="2026-01-09")
    assert [h["actual"] for h in result["history"]] == [10, 10, 0, 0, 0]


def test_model_without_enough_history_is_refused():
    with pytest.raises(ValueError, match="needs more history"):
        forecast(_daily([1, 2, 3]), 1, "x", model="seasonal_naive")


# ------------------------------------------------ chat


def _shop():
    days = 28
    frame = pd.DataFrame({
        "date": list(pd.date_range("2026-01-05", periods=days)) * 2,
        "product": ["Sugar"] * days + ["Rice 5kg"] * days,
        "quantity": [2.0] * days + [1.0] * days,
        "revenue": [100.0] * days + [900.0] * days,
    })
    return Standardized(frame, {"product": "Item", "quantity": "Qty"}, "Amount")


@pytest.mark.parametrize("question, expected", [
    ("Forecast sales for next 7 days", "Rs. 7,000"),
    ("Forecast sugar sales for next week", "Rs. 700"),
    ("What will rice sales be tomorrow?", "Rs. 900"),
    ("How many sugar units will sell in the next 3 days?", "6 units"),
])
def test_chat_forecast_uses_the_named_product_period_and_measure(question, expected):
    reply = copilot.answer(question, _shop())
    if "week" in question:  # 4 weeks is too short to validate a weekly model
        assert "4 weeks of history for Sugar sales" in reply["answer"]
    assert reply["source"] == "forecast"
    assert expected in reply["answer"]


def test_chat_does_not_pretend_to_rank_future_products():
    reply = copilot.answer("Which product will make the most money next month?", _shop())
    assert "can't rank" in reply["answer"]


@pytest.mark.parametrize("question", [
    "What is the next best product by revenue?",
    "Total sales last month",
    "Which customer bought the most?",
])
def test_past_questions_are_not_forecasts(question):
    assert not is_forecast_question(question)
