"""Sales forecasting and rolling-origin evaluation."""

import io
import warnings

import numpy as np
import pandas as pd


MODELS = (
    "naive", "seasonal_naive", "moving_average", "linear_trend",
    "exponential_smoothing",
)
MODEL_LABELS = {
    "naive": "Naive baseline",
    "seasonal_naive": "Seasonal naive",
    "moving_average": "Moving average",
    "linear_trend": "Linear trend",
    "exponential_smoothing": "Exponential smoothing",
}
MEASURE_LABELS = {"revenue": "revenue", "quantity": "units"}
WINDOW = {"day": 7, "week": 4, "month": 3}
# periods in one seasonal cycle: a week of days, a year of weeks or months
SEASON = {"day": 7, "week": 52, "month": 12}
# a final week/month counts as complete once this share of its days is covered
COMPLETE_SHARE = 0.85


def _period_start(dates, grain):
    if grain == "day":
        return dates.dt.normalize()
    rule = "W-SUN" if grain == "week" else "M"
    return dates.dt.to_period(rule).dt.start_time


def _series(s, grain, measure="revenue", data_end=None):
    """
    One value per period, with periods without sales as 0.

    data_end is the last day the whole dataset covers. A product whose last
    sale was weeks earlier then gets its zero periods up to that day, and a
    half-finished final week or month can be recognised.

    Returns (series, start of the dropped incomplete period or None).
    """
    if not s.has("date", measure):
        raise ValueError(
            f"Forecasting needs both date and {MEASURE_LABELS[measure]} columns."
        )

    frame = s.frame[["date", measure]].copy()
    frame["date"] = pd.to_datetime(frame["date"], errors="coerce")
    frame[measure] = pd.to_numeric(frame[measure], errors="coerce")
    frame = frame.dropna(subset=["date", measure])
    frame = frame[np.isfinite(frame[measure])]
    if frame.empty:
        raise ValueError(
            f"No rows have both a valid date and {MEASURE_LABELS[measure]} value."
        )

    last_day = frame["date"].max().normalize()
    if data_end is not None:
        last_day = max(last_day, pd.Timestamp(data_end).normalize())

    frame["period"] = _period_start(frame["date"], grain)
    frequency = {"day": "D", "week": "W-MON", "month": "MS"}[grain]
    last_period = _period_start(pd.Series([last_day]), grain).iloc[0]
    grouped = frame.groupby("period")[measure].sum().sort_index()
    periods = pd.date_range(grouped.index.min(), last_period, freq=frequency)
    series = grouped.reindex(periods, fill_value=0).astype(float)

    if grain != "day" and len(series) >= 2:
        length = 7 if grain == "week" else last_period.days_in_month
        covered = (last_day - last_period).days + 1
        if covered / length < COMPLETE_SHARE:
            return series.iloc[:-1], last_period
    return series, None


def warm_up():
    """Import the statistics library early; the first import takes seconds."""
    import statsmodels.tsa.holtwinters  # noqa: F401


def _smooth(values, horizon, season):
    """Holt-Winters with two full cycles of history, simple smoothing otherwise."""
    from statsmodels.tsa.holtwinters import ExponentialSmoothing

    seasonal = "add" if len(values) >= 2 * season else None
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # convergence notes on tiny series
        fit = ExponentialSmoothing(
            values, trend=None, seasonal=seasonal,
            seasonal_periods=season if seasonal else None,
            initialization_method="estimated",
        ).fit()
        predicted = np.asarray(fit.forecast(horizon), dtype=float)
    if not np.isfinite(predicted).all():
        raise ValueError("exponential smoothing did not converge")
    return predicted


def _can_fit(model, count, grain):
    if model == "seasonal_naive":
        return count >= SEASON[grain]
    if model == "exponential_smoothing":
        return count >= 4
    return count >= 1


def _predict(values, horizon, model, window, season=7):
    values = np.asarray(values, dtype=float)
    if not len(values):
        return np.zeros(horizon, dtype=float)
    if model == "naive" or len(values) < 2:
        predicted = np.full(horizon, values[-1], dtype=float)
    elif model == "seasonal_naive":
        cycle = values[-season:]
        predicted = np.array([cycle[i % len(cycle)] for i in range(horizon)])
    elif model == "moving_average":
        predicted = np.full(horizon, values[-window:].mean(), dtype=float)
    elif model == "linear_trend":
        x = np.arange(len(values), dtype=float)
        slope, intercept = np.polyfit(x, values, 1)
        future_x = np.arange(len(values), len(values) + horizon, dtype=float)
        predicted = intercept + slope * future_x
    elif model == "exponential_smoothing":
        try:
            predicted = _smooth(values, horizon, season)
        except (ValueError, np.linalg.LinAlgError):
            predicted = np.full(horizon, values[-window:].mean(), dtype=float)
    else:
        raise ValueError(f"Unknown forecast model: {model}")
    return np.maximum(predicted, 0)  # sales cannot be negative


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
    window, season = WINDOW[grain], SEASON[grain]
    test_limit = min(14 if grain == "day" else 8, max(1, count // 4))
    first_origin = max(min(3, max(count - 1, 0)), count - test_limit)
    origins = range(first_origin, count) if count > 1 else range(0)
    # only models that can be fitted at every test point are compared
    usable = [m for m in MODELS if _can_fit(m, first_origin, grain)]
    actual, predictions = [], {model: [] for model in usable}

    for origin in origins:
        train = values[:origin]
        actual.append(values[origin])
        for model in usable:
            predictions[model].append(_predict(train, 1, model, window, season)[0])

    scale_values = values[:first_origin]
    scale = float(np.abs(np.diff(scale_values)).mean()) if len(scale_values) > 1 else 0
    metrics = {
        model: _metric_values(actual, predictions[model], scale)
        if model in usable else {"mae": None, "mape": None, "mase": None}
        for model in MODELS
    }
    test_points = len(actual)
    minimum_history = {"day": 8, "week": 12, "month": 12}[grain]
    enough_history = count >= minimum_history and test_points >= 3
    best_model = (
        min(usable, key=lambda model: metrics[model]["mae"])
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


def forecast(s, dataset_id, source, grain="day", horizon=7, model="best",
             filter_text=None, measure="revenue", data_end=None):
    if grain not in ("day", "week", "month"):
        raise ValueError("Grain must be 'day', 'week', or 'month'.")
    if model not in (*MODELS, "best"):
        raise ValueError("Choose best, " + ", ".join(MODELS[:-1]) + f", or {MODELS[-1]}.")

    values, partial = _series(s, grain, measure, data_end)
    if model != "best" and not _can_fit(model, len(values), grain):
        raise ValueError(
            f"{MODEL_LABELS[model]} needs more history than this data has "
            f"({len(values)} {grain}{'' if len(values) == 1 else 's'})."
        )
    evaluation = _evaluate(values.to_numpy(), grain)
    selected_model = evaluation["best_model"] if model == "best" else model
    predictions = _predict(
        values.to_numpy(), horizon, selected_model, WINDOW[grain], SEASON[grain]
    )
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

    if partial is not None:
        note += (
            f" The last {grain} in your data (from {partial.strftime('%d %b %Y')}) is "
            "not complete, so it is forecast instead of being used as history."
        )

    return {
        "dataset_id": dataset_id,
        "source": source,
        "grain": grain,
        "horizon": horizon,
        "model": selected_model,
        "model_label": MODEL_LABELS[selected_model],
        "best_model": evaluation["best_model"],
        "measure": measure,
        "revenue_formula": s.revenue_formula,
        "filter": filter_text,
        "period_start": values.index[0].strftime("%Y-%m-%d"),
        "period_end": values.index[-1].strftime("%Y-%m-%d"),
        "incomplete_period": partial.strftime("%Y-%m-%d") if partial is not None else None,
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
