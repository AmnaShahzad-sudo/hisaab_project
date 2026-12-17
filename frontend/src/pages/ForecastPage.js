import React, { useEffect, useRef, useState } from "react";
import { Line } from "react-chartjs-2";

import { api } from "../api";
import { lineOptions, PALETTE } from "../charts";
import FilterBar from "../components/FilterBar";
import PageHeader from "../components/PageHeader";
import { longDate, money, shortDate, toParams } from "../format";

const MODELS = [
  ["naive", "Naive baseline"],
  ["seasonal_naive", "Seasonal naive"],
  ["moving_average", "Moving average"],
  ["linear_trend", "Linear trend"],
  ["exponential_smoothing", "Exponential smoothing"],
];

const PERIOD_LABELS = {
  day: { short: "days", label: "Daily" },
  week: { short: "weeks", label: "Weekly" },
  month: { short: "months", label: "Monthly" },
};

function periodLabel(value, grain) {
  if (grain === "month") {
    return new Date(`${value}T00:00:00`).toLocaleDateString(undefined, {
      month: "short",
      year: "numeric",
    });
  }
  return shortDate(value);
}

function ForecastPage({
  datasets, datasetId, onSelectDataset, dataset, onNavigate, loaded,
  filterOptions, filters, onFiltersChange,
}) {
  const [grain, setGrain] = useState("day");
  const [horizon, setHorizon] = useState(7);
  const [model, setModel] = useState("best");
  const [result, setResult] = useState(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const requestId = useRef(0);

  const params = {
    dataset_id: datasetId,
    grain,
    horizon,
    model,
    ...toParams(filters),
  };

  useEffect(() => {
    const request = ++requestId.current;
    if (!datasetId) {
      setResult(null);
      setError("");
      setLoading(false);
      return undefined;
    }

    setLoading(true);
    setError("");
    api.get("/forecast", params)
      .then((data) => {
        if (request === requestId.current) setResult(data);
      })
      .catch((cause) => {
        if (request === requestId.current) {
          setResult(null);
          setError(cause.message);
        }
      })
      .finally(() => {
        if (request === requestId.current) setLoading(false);
      });

    return () => {
      requestId.current += 1;
    };
  }, [datasetId, grain, horizon, model, filters]);

  const header = (
    <PageHeader
      title="Forecast"
      subtitle={dataset
        ? `${dataset.is_cleaned ? "Cleaned" : "Raw"} data · Revenue outlook`
        : "Revenue outlook and model validation"}
      datasets={datasets}
      datasetId={datasetId}
      onSelectDataset={onSelectDataset}
    />
  );

  if (!loaded) return <>{header}<div className="loading">Loading datasets…</div></>;

  if (!datasetId) {
    return (
      <>
        {header}
        <div className="card empty-state">
          <div className="empty-icon">
            <i className="ti ti-trending-up" aria-hidden="true" />
          </div>
          <h2>Upload data to start forecasting</h2>
          <p>Hisaab needs a date column and a sales amount to build a revenue forecast.</p>
          <button className="btn primary" onClick={() => onNavigate("data")}>
            <i className="ti ti-upload" aria-hidden="true" /> Go to Data
          </button>
        </div>
      </>
    );
  }

  const chartData = result ? (() => {
    const history = result.history;
    const future = result.forecast;
    const futureValues = Array(history.length + future.length).fill(null);
    if (history.length) futureValues[history.length - 1] = history[history.length - 1].actual;
    future.forEach((point, index) => {
      futureValues[history.length + index] = point.value;
    });

    return {
      labels: [...history, ...future].map((point) => periodLabel(point.period, grain)),
      datasets: [
        {
          label: "Actual revenue",
          data: [...history.map((point) => point.actual), ...future.map(() => null)],
          borderColor: PALETTE[0],
          backgroundColor: "rgba(35, 78, 112, 0.08)",
          fill: true,
          tension: 0.3,
          pointRadius: 2,
          borderWidth: 2.5,
        },
        {
          label: result.model_label,
          data: futureValues,
          borderColor: PALETTE[2],
          backgroundColor: PALETTE[2],
          borderDash: [6, 5],
          fill: false,
          tension: 0.25,
          pointRadius: 3,
          borderWidth: 2.5,
        },
      ],
    };
  })() : null;

  const chartConfig = {
    ...lineOptions,
    plugins: {
      ...lineOptions.plugins,
      legend: { display: true, position: "top", align: "end" },
    },
  };

  const totalForecast = result
    ? result.forecast.reduce((sum, point) => sum + point.value, 0)
    : null;
  const metrics = result && result.evaluation.metrics;
  const selectedMetrics = metrics && metrics[result.model];
  const naiveMetrics = metrics && metrics.naive;

  return (
    <>
      {header}
      <div className="forecast-controls">
        <div className="forecast-control-group">
          <span className="forecast-control-label">Period</span>
          <div className="segmented" role="group" aria-label="Forecast period">
            {["day", "week", "month"].map((value) => (
              <button
                key={value}
                className={grain === value ? "active" : ""}
                aria-pressed={grain === value}
                onClick={() => setGrain(value)}
              >
                {PERIOD_LABELS[value].label}
              </button>
            ))}
          </div>
        </div>
        <label className="forecast-control-group">
          <span className="forecast-control-label">Forecast horizon</span>
          <select value={horizon} onChange={(event) => setHorizon(Number(event.target.value))}>
            {[7, 12, 14, 30].map((value) => (
              <option key={value} value={value}>
                Next {value} {PERIOD_LABELS[grain].short}
              </option>
            ))}
          </select>
        </label>
        <label className="forecast-control-group">
          <span className="forecast-control-label">Model</span>
          <select value={model} onChange={(event) => setModel(event.target.value)}>
            <option value="best">Best on recent validation</option>
            {MODELS.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select>
        </label>
        <button
          className="btn"
          disabled={!result || loading}
          onClick={() => window.location.assign(api.url("/forecast/export", params))}
        >
          <i className="ti ti-file-spreadsheet" aria-hidden="true" />
          Export Excel
        </button>
      </div>

      <FilterBar options={filterOptions} value={filters} onChange={onFiltersChange} />

      {loading && <div className="loading">Updating forecast…</div>}
      {error && (
        <div className="card forecast-error">
          <i className="ti ti-alert-circle" aria-hidden="true" />
          <div>
            <strong>Forecast unavailable</strong>
            <p>{error}</p>
            {error.includes("columns") && (
              <p>Check that the dataset has date and revenue/amount roles in Data → Columns.</p>
            )}
          </div>
          <button className="btn sm" onClick={() => onNavigate("data")}>Review columns</button>
        </div>
      )}

      {result && !loading && (
        <>
          <div className="forecast-summary">
            <section className="card forecast-metric">
              <span className="forecast-metric-label">Projected revenue · next {horizon} {PERIOD_LABELS[grain].short}</span>
              <strong>{money(totalForecast)}</strong>
              <span className="forecast-metric-foot">{result.model_label}</span>
            </section>
            <section className="card forecast-metric">
              <span className="forecast-metric-label">Selected model MAPE</span>
              <strong>{selectedMetrics.mape === null ? "—" : `${selectedMetrics.mape}%`}</strong>
              <span className="forecast-metric-foot">
                Naive baseline: {naiveMetrics.mape === null ? "not measurable" : `${naiveMetrics.mape}%`}
              </span>
            </section>
            <section className="card forecast-metric">
              <span className="forecast-metric-label">Validation sample</span>
              <strong>{result.evaluation.test_points} periods</strong>
              <span className="forecast-metric-foot">
                {result.evaluation.enough_history ? "Rolling one-step backtest" : "Limited history"}
              </span>
            </section>
          </div>

          <section className="card chart-card forecast-chart-card">
            <div className="card-head">
              <div>
                <h2>Revenue forecast</h2>
                <p className="forecast-date-range">
                  Actual through {longDate(result.period_end)} · {horizon} future {PERIOD_LABELS[grain].short}
                </p>
              </div>
              <span className="card-sub">{PERIOD_LABELS[result.grain].label} revenue</span>
            </div>
            <div className="chart-box"><Line data={chartData} options={chartConfig} /></div>
          </section>

          <section className="card forecast-comparison">
            <div className="card-head">
              <div>
                <h2>Model validation</h2>
                <p className="forecast-date-range">
                  Recent rolling one-step predictions compared against actual sales.
                </p>
              </div>
              <span className="card-sub">{result.evaluation.test_points} test periods</span>
            </div>
            <div className="table-wrap">
              <table className="forecast-table">
                <thead>
                  <tr><th>Model</th><th>MAE</th><th>MAPE</th><th>MASE</th><th>Status</th></tr>
                </thead>
                <tbody>
                  {MODELS.map(([key, label]) => {
                    const row = metrics[key];
                    return (
                      <tr key={key}>
                        <td>{label}</td>
                        <td>{row.mae === null ? "Needs more history" : money(row.mae)}</td>
                        <td>{row.mape === null ? "—" : `${row.mape}%`}</td>
                        <td>{row.mase === null ? "—" : row.mase}</td>
                        <td>
                          {key !== result.best_model
                            ? "—"
                            : result.evaluation.enough_history
                            ? <span className="pill good">Best validated</span>
                            : <span className="pill neutral">Fallback</span>}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            <p className="forecast-note">{result.note}</p>
            <p className="forecast-method">
              MAPE excludes periods with zero actual revenue. Periods without recorded sales are treated as zero.
              Forecasts are estimates, not guarantees.
            </p>
          </section>
        </>
      )}
    </>
  );
}

export default ForecastPage;
