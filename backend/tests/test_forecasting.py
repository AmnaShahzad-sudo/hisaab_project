import numpy as np
import pandas as pd

import copilot
from analytics import Standardized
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
    series = _series(Standardized(frame, {}, "Amount"), "day")

    assert series.index.strftime("%Y-%m-%d").tolist() == [
        "2026-01-01", "2026-01-02", "2026-01-03"
    ]
    assert series.tolist() == [2.0, 0.0, 10.0]


def test_monthly_series_uses_month_start_periods():
    frame = pd.DataFrame({
        "date": pd.to_datetime(["2026-01-03", "2026-03-10"]),
        "revenue": [5, 9],
    })
    series = _series(Standardized(frame, {}, "Amount"), "month")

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
        "naive", "moving_average", "linear_trend"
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


def test_chat_forecast_question_does_not_require_ollama(client, sample, monkeypatch):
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
