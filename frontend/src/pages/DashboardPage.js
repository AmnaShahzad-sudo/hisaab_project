import React from "react";
import { Bar, Doughnut, Line } from "react-chartjs-2";

import { barOptions, doughnutOptions, lineOptions, PALETTE } from "../charts";
import FilterBar from "../components/FilterBar";
import KpiCards from "../components/KpiCards";
import PageHeader from "../components/PageHeader";
import { longDate, money, shortDate } from "../format";

function EmptyState({ onNavigate }) {
  return (
    <div className="card empty-state">
      <div className="empty-icon">
        <i className="ti ti-chart-bar" aria-hidden="true" />
      </div>
      <h2>Upload your first sales file</h2>
      <p>
        Hisaab reads CSV or Excel files, works out what each column means, and
        builds this dashboard for you.
      </p>
      <button className="btn primary" onClick={() => onNavigate("data")}>
        <i className="ti ti-upload" aria-hidden="true" /> Upload data
      </button>
    </div>
  );
}

function TopProducts({ series }) {
  const entries = Object.entries(series || {}).slice(0, 6);
  const max = Math.max(...entries.map(([, v]) => v), 1);
  return (
    <ul className="bar-list">
      {entries.map(([name, value], i) => (
        <li key={name}>
          <div className="bar-list-row">
            <span className="bar-list-name" title={name}>{name}</span>
            <span className="bar-list-value">{money(value)}</span>
          </div>
          <div className="bar-track">
            <div
              className="bar-fill"
              style={{
                width: `${Math.max((value / max) * 100, 2)}%`,
                opacity: 1 - i * 0.11,
              }}
            />
          </div>
        </li>
      ))}
    </ul>
  );
}

function ChartCard({ title, subtitle, children, className = "" }) {
  return (
    <section className={`card chart-card ${className}`}>
      <div className="card-head">
        <h2>{title}</h2>
        {subtitle && <span className="card-sub">{subtitle}</span>}
      </div>
      {children}
    </section>
  );
}

function DashboardPage({
  datasets, datasetId, onSelectDataset, dataset, analytics, charts,
  filterOptions, filters, onFiltersChange, onNavigate, loaded,
}) {
  const has = (key) => charts && charts[key] && Object.keys(charts[key]).length > 0;

  const subtitle = dataset
    ? [
        dataset.is_cleaned ? "Cleaned data" : "Raw upload",
        analytics && analytics.date_range &&
          `${longDate(analytics.date_range.start)} – ${longDate(analytics.date_range.end)}`,
      ].filter(Boolean).join(" · ")
    : "Your sales at a glance";

  const header = (
    <PageHeader
      title="Dashboard"
      subtitle={subtitle}
      datasets={datasets}
      datasetId={datasetId}
      onSelectDataset={onSelectDataset}
    />
  );

  if (loaded && datasets.length === 0) {
    return (
      <>
        {header}
        <EmptyState onNavigate={onNavigate} />
      </>
    );
  }

  if (!dataset || !analytics) {
    return (
      <>
        {header}
        <div className="loading">Loading…</div>
      </>
    );
  }

  // "2026-12-02" -> "2 Dec", "2026-09" -> "Sep 2026"
  const timeLabel = (key) =>
    key.length === 7
      ? new Date(key + "-01T00:00:00").toLocaleDateString(undefined, { month: "short", year: "numeric" })
      : shortDate(key);

  const timeData = {
    labels: Object.keys(charts?.sales_over_time || {}).map(timeLabel),
    datasets: [
      {
        data: Object.values(charts?.sales_over_time || {}),
        borderColor: PALETTE[0],
        backgroundColor: "rgba(83, 74, 183, 0.08)",
        fill: true,
        tension: 0.35,
        pointRadius: 3,
        pointBackgroundColor: PALETTE[0],
        borderWidth: 2.5,
      },
    ],
  };

  const unitsData = {
    labels: Object.keys(charts?.quantity_by_product || {}),
    datasets: [
      {
        data: Object.values(charts?.quantity_by_product || {}),
        backgroundColor: PALETTE,
        borderWidth: 0,
      },
    ],
  };

  const categoryData = {
    labels: Object.keys(charts?.sales_by_category || {}),
    datasets: [
      {
        data: Object.values(charts?.sales_by_category || {}),
        backgroundColor: PALETTE[1],
        borderRadius: 6,
        maxBarThickness: 42,
      },
    ],
  };

  const noRows = analytics.rows === 0;

  return (
    <>
      {header}

      {!dataset.is_cleaned && (
        <div className="notice">
          <i className="ti ti-info-circle" aria-hidden="true" />
          <span>
            You're seeing the raw upload. Clean the data for accurate numbers
            (removes total rows, duplicates and fixes values).
          </span>
          <button className="btn sm" onClick={() => onNavigate("data")}>
            Go to Data
          </button>
        </div>
      )}

      <FilterBar options={filterOptions} value={filters} onChange={onFiltersChange} />

      {noRows ? (
        <div className="card empty-state small">
          <p>No rows match this filter. Try a wider date range.</p>
        </div>
      ) : (
        <>
          <KpiCards analytics={analytics} />

          <div className="chart-grid">
            {has("sales_over_time") && (
              <ChartCard
                title="Sales over time"
                subtitle={charts.sales_over_time_grain === "month" ? "Monthly" : "Daily"}
                className="wide"
              >
                <div className="chart-box">
                  <Line data={timeData} options={lineOptions} />
                </div>
              </ChartCard>
            )}

            {has("sales_by_product") && (
              <ChartCard title="Top products" subtitle="By sales">
                <TopProducts series={charts.sales_by_product} />
              </ChartCard>
            )}

            {has("quantity_by_product") && (
              <ChartCard title="Units by product">
                <div className="chart-box">
                  <Doughnut data={unitsData} options={doughnutOptions} />
                </div>
              </ChartCard>
            )}

            {has("sales_by_category") && (
              <ChartCard title="Sales by category">
                <div className="chart-box">
                  <Bar data={categoryData} options={barOptions} />
                </div>
              </ChartCard>
            )}

            <ChartCard title="Forecast" subtitle="Coming soon">
              <div className="placeholder">
                <i className="ti ti-trending-up" aria-hidden="true" />
                <p>Next weeks' sales, compared against simple baselines.</p>
              </div>
            </ChartCard>
          </div>

          {!has("sales_over_time") && !has("sales_by_product") && !has("quantity_by_product") && (
            <div className="notice">
              <i className="ti ti-info-circle" aria-hidden="true" />
              <span>
                No charts yet: Hisaab needs a product or date column plus a
                quantity, price or amount column.
              </span>
              <button className="btn sm" onClick={() => onNavigate("data")}>
                Check columns
              </button>
            </div>
          )}
        </>
      )}
    </>
  );
}

export default DashboardPage;
