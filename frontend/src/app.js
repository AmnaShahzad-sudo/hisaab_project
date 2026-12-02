import React, { useCallback, useEffect, useRef, useState } from "react";

import {
  Chart as ChartJS,
  CategoryScale,
  LinearScale,
  BarElement,
  Title,
  Tooltip,
  Legend,
  ArcElement,
  PointElement,
  LineElement,
} from "chart.js";

import { Bar, Doughnut, Line } from "react-chartjs-2";

import { api } from "./api";
import ChatWidget from "./ChatWidget";
import CleaningLog from "./CleaningLog";
import ColumnMapping from "./ColumnMapping";
import FilterBar, { EMPTY_FILTERS } from "./FilterBar";
import "./app.css";

ChartJS.register(
  CategoryScale,
  LinearScale,
  BarElement,
  Title,
  Tooltip,
  Legend,
  ArcElement,
  PointElement,
  LineElement
);

const COLORS = [
  "#6558d3", "#39a9a5", "#f4a261", "#e76f51", "#2a9d8f",
  "#8d99ae", "#e9c46a", "#264653", "#b5838d", "#90be6d",
];

const money = (value) =>
  value === null || value === undefined
    ? "—"
    : "Rs. " + Number(value).toLocaleString(undefined, { maximumFractionDigits: 0 });

const number = (value) =>
  value === null || value === undefined ? "—" : Number(value).toLocaleString();

// only send filters that are set
const toParams = (filters) => {
  const params = {};
  Object.entries(filters).forEach(([key, value]) => {
    if (value) params[key] = value;
  });
  return params;
};

function App() {
  // datasets
  const [datasets, setDatasets] = useState([]);
  const [datasetId, setDatasetId] = useState(null);
  const [dataset, setDataset] = useState(null);
  const [roleOptions, setRoleOptions] = useState([]);
  const [loaded, setLoaded] = useState(false);

  // filters
  const [filters, setFilters] = useState(EMPTY_FILTERS);
  const [filterOptions, setFilterOptions] = useState(null);

  // dashboard data
  const [analytics, setAnalytics] = useState(null);
  const [charts, setCharts] = useState(null);
  const [preview, setPreview] = useState(null);
  const [dataQuality, setDataQuality] = useState(null);
  const [cleaningLog, setCleaningLog] = useState(null);
  const [forecast, setForecast] = useState(null);

  // upload
  const [selectedFile, setSelectedFile] = useState(null);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);

  // ignore slow responses that arrive after a newer filter was chosen
  const analyticsRequest = useRef(0);

  const loadDatasets = useCallback(async (selectId) => {
    try {
      const list = await api.get("/datasets");
      setDatasets(list);
      setDatasetId((current) => {
        if (selectId !== undefined) return selectId;
        if (list.some((d) => d.id === current)) return current;
        return list.length ? list[0].id : null;
      });
    } catch (error) {
      setMessage(
        "Could not reach the backend. Is it running on http://127.0.0.1:8000?"
      );
    } finally {
      setLoaded(true);
    }
  }, []);

  // things that do not depend on filters
  const refreshDataset = useCallback(async (id) => {
    const params = { dataset_id: id };
    try {
      const [detail, previewData, qualityData, options] = await Promise.all([
        api.get(`/datasets/${id}`),
        api.get("/preview", { ...params, limit: 10 }),
        api.get("/data-quality", params),
        api.get("/filters", params),
      ]);
      setDataset(detail);
      setPreview(previewData);
      setDataQuality(qualityData);
      setFilterOptions(options);
      setCleaningLog(
        detail.is_cleaned
          ? await api.get(`/datasets/${id}/cleaning-log`, { limit: 50 })
          : null
      );
    } catch (error) {
      setMessage(error.message);
    }

    // forecasting is not built yet; show it only when the endpoint exists
    try {
      setForecast(await api.get("/forecast", params));
    } catch (error) {
      setForecast(null);
    }
  }, []);

  // cards and charts: these follow the filter bar
  const refreshAnalytics = useCallback(async (id, activeFilters) => {
    const request = ++analyticsRequest.current;
    const params = { dataset_id: id, ...toParams(activeFilters) };
    try {
      const [analyticsData, chartsData] = await Promise.all([
        api.get("/analytics", params),
        api.get("/charts", params),
      ]);
      if (request !== analyticsRequest.current) return; // outdated
      setAnalytics(analyticsData);
      setCharts(chartsData);
    } catch (error) {
      if (request === analyticsRequest.current) setMessage(error.message);
    }
  }, []);

  useEffect(() => {
    loadDatasets();
    api.get("/roles").then(setRoleOptions).catch(() => {});
  }, [loadDatasets]);

  // switching dataset: clear filters and reload everything
  useEffect(() => {
    setFilters(EMPTY_FILTERS);
    if (datasetId) {
      refreshDataset(datasetId);
    } else {
      setDataset(null);
    }
  }, [datasetId, refreshDataset]);

  useEffect(() => {
    if (datasetId) refreshAnalytics(datasetId, filters);
  }, [datasetId, filters, refreshAnalytics]);

  const refreshAll = async () => {
    await Promise.all([
      refreshDataset(datasetId),
      refreshAnalytics(datasetId, filters),
      loadDatasets(datasetId),
    ]);
  };

  const handleUpload = async () => {
    if (!selectedFile) {
      setMessage("Please select a file first.");
      return;
    }
    setBusy(true);
    try {
      const uploaded = await api.upload(selectedFile);
      const detected = uploaded.columns.filter((c) => c.role).length;
      setMessage(
        `Uploaded "${uploaded.name}": understood ${detected} of ` +
          `${uploaded.columns.length} columns. Please check the column mapping below.`
      );
      await loadDatasets(uploaded.id);
    } catch (error) {
      setMessage(error.message);
    } finally {
      setBusy(false);
    }
  };

  const handleCleanData = async () => {
    setBusy(true);
    try {
      const result = await api.post(`/datasets/${datasetId}/clean`);
      setMessage(
        `Data cleaned: ${result.changes} change${result.changes === 1 ? "" : "s"} recorded.`
      );
      await refreshAll();
    } catch (error) {
      setMessage(error.message);
    } finally {
      setBusy(false);
    }
  };

  const handleSaveRoles = async (roles) => {
    try {
      await api.put(`/datasets/${datasetId}/roles`, { roles });
      setMessage("Column mapping saved. Run cleaning again to apply it.");
      setFilters(EMPTY_FILTERS); // the filterable columns may have changed
      await refreshAll();
    } catch (error) {
      setMessage(error.message);
    }
  };

  const handleDelete = async () => {
    if (!dataset) return;
    if (!window.confirm(`Delete "${dataset.name}" and all its data?`)) return;
    try {
      await api.del(`/datasets/${datasetId}`);
      setMessage(`Deleted "${dataset.name}".`);
      await loadDatasets(); // deleted id is gone, so the newest is selected
    } catch (error) {
      setMessage(error.message);
    }
  };

  const handleDownload = () => {
    window.open(
      api.url("/download-cleaned-data", { dataset_id: datasetId }),
      "_blank"
    );
  };

  // ------------------------------------------------------------ charts

  const barData = (series, label) => ({
    labels: Object.keys(series || {}),
    datasets: [
      { label, data: Object.values(series || {}), backgroundColor: COLORS[0] },
    ],
  });

  const quantityData = {
    labels: Object.keys(charts?.quantity_by_product || {}),
    datasets: [
      {
        label: "Quantity",
        data: Object.values(charts?.quantity_by_product || {}),
        backgroundColor: Object.keys(charts?.quantity_by_product || {}).map(
          (_, i) => COLORS[i % COLORS.length]
        ),
      },
    ],
  };

  const timeData = {
    labels: Object.keys(charts?.sales_over_time || {}),
    datasets: [
      {
        label:
          charts?.sales_over_time_grain === "month"
            ? "Monthly Sales (Rs.)"
            : "Daily Sales (Rs.)",
        data: Object.values(charts?.sales_over_time || {}),
        borderColor: COLORS[0],
        backgroundColor: COLORS[0],
        tension: 0.3,
      },
    ],
  };

  const forecastData = {
    labels: (forecast?.forecast || []).map((item) => item.date),
    datasets: [
      {
        label: "Predicted Sales (Rs.)",
        data: (forecast?.forecast || []).map((item) => item.predicted_sales),
        borderColor: COLORS[1],
        backgroundColor: COLORS[1],
        tension: 0.3,
      },
    ],
  };

  const hasChart = (key) =>
    charts && charts[key] && Object.keys(charts[key]).length > 0;

  // ------------------------------------------------------------ render

  return (
    <div className="dashboard">
      <header>
        <h1>Hisaab</h1>
        <p>AI-Powered Business Intelligence Copilot</p>
      </header>

      {/* Upload + dataset switcher */}
      <div className="section upload-section">
        <h2>Upload Your Business Data</h2>

        <div className="toolbar">
          <input
            type="file"
            accept=".csv,.xlsx,.xls"
            onChange={(e) => setSelectedFile(e.target.files[0])}
          />
          <button onClick={handleUpload} disabled={busy}>
            Upload File
          </button>
        </div>

        {datasets.length > 0 && (
          <div className="toolbar">
            <label>
              Dataset:{" "}
              <select
                value={datasetId || ""}
                onChange={(e) => setDatasetId(Number(e.target.value))}
              >
                {datasets.map((d) => (
                  <option key={d.id} value={d.id}>
                    {d.name} ({d.rows} rows{d.is_cleaned ? ", cleaned" : ""})
                  </option>
                ))}
              </select>
            </label>
            <button onClick={handleCleanData} disabled={busy}>
              Clean My Data
            </button>
            <button
              onClick={handleDownload}
              disabled={!dataset?.is_cleaned}
              title={dataset?.is_cleaned ? "" : "Clean the data first"}
            >
              Download Cleaned Data
            </button>
            <button className="secondary" onClick={handleDelete}>
              Delete
            </button>
          </div>
        )}

        {message && <p className="message">{message}</p>}
      </div>

      {loaded && datasets.length === 0 && (
        <p className="muted">
          Upload a CSV or Excel file to get started. Column names can be in
          English or Roman Urdu (e.g. Tareekh, Cheez, Adad, Qeemat, Raqam).
        </p>
      )}

      {dataset && analytics && (
        <>
          {/* Business overview */}
          <h2>Business Overview</h2>

          <FilterBar
            options={filterOptions}
            value={filters}
            onChange={setFilters}
          />

          <p className="muted">
            {analytics.source === "cleaned"
              ? "Based on cleaned data."
              : "Based on the raw upload. Clean the data for accurate numbers."}
            {analytics.sales_formula && ` Sales = ${analytics.sales_formula}.`}
            {analytics.filter
              ? ` Showing ${analytics.rows} row${analytics.rows === 1 ? "" : "s"} for ${analytics.filter}.`
              : analytics.date_range &&
                ` Period: ${analytics.date_range.start} to ${analytics.date_range.end}.`}
          </p>

          {analytics.filter && analytics.rows === 0 && (
            <p className="warning">No rows match this filter. Try a wider range.</p>
          )}

          <div className="cards">
            <div className="card">
              <h3>Total Sales</h3>
              <h2>{money(analytics.total_sales)}</h2>
            </div>
            <div className="card">
              <h3>Total Quantity</h3>
              <h2>{number(analytics.total_quantity)}</h2>
            </div>
            <div className="card">
              <h3>Average Price</h3>
              <h2>{money(analytics.average_price)}</h2>
            </div>
            <div className="card">
              <h3>
                Best Selling Product
                {analytics.best_selling_by === "revenue" ? " (by sales)" : ""}
              </h3>
              <h2>{analytics.best_selling_product || "—"}</h2>
            </div>
          </div>

          {/* Charts (follow the filter bar) */}
          <h2>Sales Analytics</h2>
          <div className="charts">
            {hasChart("sales_by_product") && (
              <div className="chart-card">
                <h3>Sales by Product</h3>
                <Bar data={barData(charts.sales_by_product, "Sales (Rs.)")} />
              </div>
            )}
            {hasChart("quantity_by_product") && (
              <div className="chart-card">
                <h3>Quantity by Product</h3>
                <Doughnut data={quantityData} />
              </div>
            )}
            {hasChart("sales_over_time") && (
              <div className="chart-card">
                <h3>Sales Over Time</h3>
                <Line data={timeData} />
              </div>
            )}
            {hasChart("sales_by_category") && (
              <div className="chart-card">
                <h3>Sales by Category</h3>
                <Bar data={barData(charts.sales_by_category, "Sales (Rs.)")} />
              </div>
            )}
          </div>
          {charts &&
            analytics.rows > 0 &&
            !hasChart("sales_by_product") &&
            !hasChart("quantity_by_product") &&
            !hasChart("sales_over_time") && (
              <p className="muted">
                No charts yet: Hisaab needs at least a product or date column
                plus a quantity, price or amount column. Check the column
                mapping below.
              </p>
            )}

          {/* Forecast */}
          <div className="section">
            <h2>Sales Forecast</h2>
            {forecast?.forecast ? (
              <div className="chart-card">
                <h3>Predicted Sales</h3>
                <Line data={forecastData} />
              </div>
            ) : (
              <p className="muted">Forecasting is coming in the next update.</p>
            )}
          </div>

          <ColumnMapping
            dataset={dataset}
            roleOptions={roleOptions}
            onSave={handleSaveRoles}
          />

          {/* Data quality */}
          {dataQuality && (
            <div className="section">
              <h2>Data Quality Report</h2>
              <div className="cards">
                <div className="card">
                  <h3>Total Rows</h3>
                  <p>{dataQuality.total_rows}</p>
                </div>
                <div className="card">
                  <h3>Total Columns</h3>
                  <p>{dataQuality.total_columns}</p>
                </div>
                <div className="card">
                  <h3>Missing Values</h3>
                  <p>{dataQuality.missing_values}</p>
                </div>
                <div className="card">
                  <h3>Duplicate Rows</h3>
                  <p>{dataQuality.duplicate_rows}</p>
                </div>
              </div>
            </div>
          )}

          <CleaningLog summary={dataset.cleaning_summary} log={cleaningLog} />

          {/* Preview */}
          {preview && (
            <div className="section">
              <h2>
                Data Preview{" "}
                <span className="muted small">
                  ({preview.source === "cleaned" ? "cleaned" : "as uploaded"},
                  first {preview.rows.length} rows)
                </span>
              </h2>
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      {preview.columns.map((column) => (
                        <th key={column}>{column}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {preview.rows.map((row, index) => (
                      <tr key={index}>
                        {preview.columns.map((column) => (
                          <td key={column}>{String(row[column])}</td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          <ChatWidget
            datasetId={datasetId}
            datasetName={dataset.name}
            filterParams={toParams(filters)}
            filterText={analytics.filter}
          />
        </>
      )}
    </div>
  );
}

export default App;
