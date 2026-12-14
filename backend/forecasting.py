"""Revenue forecasting and rolling-origin evaluation."""

import io

import numpy as np
import pandas as pd


MODELS = ("naive", "moving_average", "linear_trend")
MODEL_LABELS = {
    "naive": "Naive baseline",
    "moving_average": "Moving average",
    "linear_trend": "Linear trend",
}


def _series(s, grain):
    if not s.has("date", "revenue"):
        raise ValueError("Forecasting needs both date and revenue columns.")

    frame = s.frame[["date", "revenue"]].copy()
    frame["date"] = pd.to_datetime(frame["date"], errors="coerce")
    frame["revenue"] = pd.to_numeric(frame["revenue"], errors="coerce")
    frame = frame.dropna(subset=["date", "revenue"])
    frame = frame[np.isfinite(frame["revenue"])]
    if frame.empty:
        raise ValueError("No rows have both a valid date and revenue value.")

    if grain == "day":
        frame["period"] = frame["date"].dt.normalize()
        frequency = "D"
    elif grain == "week":
        frame["period"] = frame["date"].dt.to_period("W-SUN").dt.start_time
        frequency = "W-MON"
    else:
        frame["period"] = frame["date"].dt.to_period("M").dt.start_time
        frequency = "MS"

    grouped = frame.groupby("period")["revenue"].sum().sort_index()
    periods = pd.date_range(grouped.index.min(), grouped.index.max(), freq=frequency)
    return grouped.reindex(periods, fill_value=0).astype(float)


def _predict(values, horizon, model, window):
    values = np.asarray(values, dtype=float)
    if not len(values):
        return np.zeros(horizon, dtype=float)
    if model == "naive" or len(values) < 2:
        return np.full(horizon, values[-1], dtype=float)
    if model == "moving_average":
        return np.full(horizon, values[-window:].mean(), dtype=float)
    if model == "linear_trend":
        x = np.arange(len(values), dtype=float)
        slope, intercept = np.polyfit(x, values, 1)
        future_x = np.arange(len(values), len(values) + horizon, dtype=float)
        return intercept + slope * future_x
    raise ValueError(f"Unknown forecast model: {model}")


def _metric_values(actual, predicted, scale):
    errors = np.abs(np.asarray(actual, dtype=float) - np.asarray(predicted, dtype=float))
    mae = float(errors.mean()) if len(errors) else None
    nonzero = np.asarray(actual, dtype=float) != 0
    mape = (
        float((errors[nonzero] / np.abs(np.asarray(actual, dtype=float)[nonzero])).mean() * 100)
        if nonzero.any()
        else None
    )
    mase = mae / scale if mae is not None and scale > 0 else None
    return {
        "mae": round(mae, 2) if mae is not None else None,
        "mape": round(mape, 2) if mape is not None else None,
        "mase": round(mase, 3) if mase is not None else None,
    }


def _evaluate(values, grain):
    count = len(values)
    window = {"day": 7, "week": 4, "month": 3}[grain]
    test_limit = min(14 if grain == "day" else 8, max(1, count // 4))
    first_origin = max(min(3, max(count - 1, 0)), count - test_limit)
    origins = range(first_origin, count) if count > 1 else range(0)
    actual, predictions = [], {model: [] for model in MODELS}

    for origin in origins:
        train = values[:origin]
        actual.append(values[origin])
        for model in MODELS:
            predictions[model].append(_predict(train, 1, model, window)[0])

    scale_values = values[:first_origin]
    scale = float(np.abs(np.diff(scale_values)).mean()) if len(scale_values) > 1 else 0
    metrics = {
        model: _metric_values(actual, predictions[model], scale)
        for model in MODELS
    }
    test_points = len(actual)
    minimum_history = {"day": 8, "week": 12, "month": 12}[grain]
    enough_history = count >= minimum_history and test_points >= 3
    best_model = (
        min(MODELS, key=lambda model: metrics[model]["mae"])
        if enough_history
        else "naive"
    )
    return {
        "metrics": metrics,
        "test_points": test_points,
        "training_points": first_origin,
        "best_model": best_model,
        "enough_history": enough_history,
    }


def forecast(s, dataset_id, source, grain="day", horizon=7, model="best", filter_text=None):
    if grain not in ("day", "week", "month"):
        raise ValueError("Grain must be 'day', 'week', or 'month'.")
    if model not in (*MODELS, "best"):
        raise ValueError("Choose best, naive, moving_average, or linear_trend.")

    values = _series(s, grain)
    evaluation = _evaluate(values.to_numpy(), grain)
    selected_model = evaluation["best_model"] if model == "best" else model
    window = {"day": 7, "week": 4, "month": 3}[grain]
    predictions = _predict(values.to_numpy(), horizon, selected_model, window)
    if grain == "month":
        future_periods = pd.date_range(
            values.index[-1] + pd.offsets.MonthBegin(1),
            periods=horizon,
            freq="MS",
        )
    else:
        step = pd.Timedelta(days=1 if grain == "day" else 7)
        future_periods = [values.index[-1] + step * i for i in range(1, horizon + 1)]
    history_limit = {"day": 90, "week": 52, "month": 36}[grain]
    history = [
        {"period": period.strftime("%Y-%m-%d"), "actual": round(float(value), 2)}
        for period, value in values.iloc[-history_limit:].items()
    ]
    future = [
        {"period": period.strftime("%Y-%m-%d"), "value": round(float(value), 2)}
        for period, value in zip(future_periods, predictions)
    ]

    if not evaluation["enough_history"] and model == "best":
        note = (
            "Limited history: automatic selection uses the naive baseline because "
            "there are not enough validation periods to choose another model reliably."
        )
    elif not evaluation["enough_history"]:
        note = (
            f"Limited history: showing {MODEL_LABELS[selected_model]} as requested. "
            "Automatic selection would use the naive baseline."
        )
    elif selected_model == "naive":
        note = "The naive baseline had the lowest error on recent one-step validation."
    elif model == "best":
        note = (
            f"{MODEL_LABELS[selected_model]} had lower MAE than the naive baseline "
            f"on {evaluation['test_points']} recent one-step validation periods."
        )
    else:
        note = (
            f"Showing {MODEL_LABELS[selected_model]}. Automatic selection is "
            f"{MODEL_LABELS[evaluation['best_model']]} based on recent validation."
        )

    return {
        "dataset_id": dataset_id,
        "source": source,
        "grain": grain,
        "horizon": horizon,
        "model": selected_model,
        "model_label": MODEL_LABELS[selected_model],
        "best_model": evaluation["best_model"],
        "revenue_formula": s.revenue_formula,
        "filter": filter_text,
        "period_start": values.index[0].strftime("%Y-%m-%d"),
        "period_end": values.index[-1].strftime("%Y-%m-%d"),
        "history": history,
        "forecast": future,
        "evaluation": {
            "metrics": evaluation["metrics"],
            "test_points": evaluation["test_points"],
            "training_points": evaluation["training_points"],
            "enough_history": evaluation["enough_history"],
            "beats_naive": (
                selected_model != "naive"
                and evaluation["metrics"][selected_model]["mae"] is not None
                and evaluation["metrics"]["naive"]["mae"] is not None
                and evaluation["metrics"][selected_model]["mae"]
                < evaluation["metrics"]["naive"]["mae"]
            ),
        },
        "note": note,
    }


def export_xlsx(result):
    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        pd.DataFrame(result["history"]).to_excel(writer, sheet_name="History", index=False)
        pd.DataFrame(result["forecast"]).to_excel(writer, sheet_name="Forecast", index=False)
        rows = [
            {"model": MODEL_LABELS[name], **metrics}
            for name, metrics in result["evaluation"]["metrics"].items()
        ]
        pd.DataFrame(rows).to_excel(writer, sheet_name="Model comparison", index=False)
    return buffer.getvalue()
