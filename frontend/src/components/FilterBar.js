import React from "react";

export const EMPTY_FILTERS = { start: "", end: "", product: "", category: "" };

// "2026-12-13" + n days -> "YYYY-MM-DD" (UTC, so no timezone surprises)
function addDays(iso, days) {
  const d = new Date(iso + "T00:00:00Z");
  d.setUTCDate(d.getUTCDate() + days);
  return d.toISOString().slice(0, 10);
}

function addMonths(iso, months) {
  const d = new Date(iso + "T00:00:00Z");
  d.setUTCMonth(d.getUTCMonth() + months);
  return d.toISOString().slice(0, 10);
}

// Quick ranges are relative to the LAST date in the data, not today,
// so old files still show something useful.
function presets(range) {
  if (!range) return [];
  const last = range.end;
  const clamp = (start) => (start < range.start ? range.start : start);
  return [
    { label: "All", start: "", end: "" },
    { label: "Last 7 days", start: clamp(addDays(last, -6)), end: last },
    { label: "Last 30 days", start: clamp(addDays(last, -29)), end: last },
    { label: "Latest month", start: clamp(last.slice(0, 8) + "01"), end: last },
    { label: "Last 3 months", start: clamp(addMonths(last, -3)), end: last },
  ];
}

function FilterBar({ options, value, onChange }) {
  if (!options) return null;

  const range = options.date_range;
  const quick = presets(range);
  const set = (changes) => onChange({ ...value, ...changes });
  const active = value.start || value.end || value.product || value.category;

  const isPreset = (p) => p.start === value.start && p.end === value.end;
  // two presets can cover the same dates on short data; highlight only one
  const activePreset = quick.find(isPreset);

  return (
    <div className="filter-bar">
      {range && (
        <>
          <div className="segmented" role="group" aria-label="Quick date ranges">
            {quick.map((p) => (
              <button
                key={p.label}
                className={activePreset === p ? "active" : ""}
                aria-pressed={activePreset === p}
                aria-label={p.label}
                onClick={() => set({ start: p.start, end: p.end })}
                title={
                  p.label === "All"
                    ? "All dates"
                    : `${p.start} to ${p.end} (relative to the last date in your data)`
                }
              >
                {p.label}
              </button>
            ))}
          </div>

          <label className="filter-field">
            <span>From</span>
            <input
              type="date"
              value={value.start}
              min={range.start}
              max={value.end || range.end}
              onChange={(e) => set({ start: e.target.value })}
            />
          </label>
          <span className="dash">–</span>
          <label className="filter-field">
            <span>To</span>
            <input
              type="date"
              value={value.end}
              min={value.start || range.start}
              max={range.end}
              onChange={(e) => set({ end: e.target.value })}
            />
          </label>
        </>
      )}

      {options.products.length > 0 && (
        <label className="filter-field">
          <span>Product</span>
          <select
            value={value.product}
            onChange={(e) => set({ product: e.target.value })}
          >
            <option value="">All products</option>
            {options.products.map((p) => (
              <option key={p} value={p}>{p}</option>
            ))}
          </select>
        </label>
      )}

      {options.categories.length > 0 && (
        <label className="filter-field">
          <span>Category</span>
          <select
            value={value.category}
            onChange={(e) => set({ category: e.target.value })}
          >
            <option value="">All categories</option>
            {options.categories.map((c) => (
              <option key={c} value={c}>{c}</option>
            ))}
          </select>
        </label>
      )}

      {active && (
        <button className="btn ghost sm" onClick={() => onChange(EMPTY_FILTERS)}>
          <i className="ti ti-x" aria-hidden="true" /> Clear filters
        </button>
      )}

      {!range && options.products.length === 0 && (
        <span className="muted small">
          No date or product column detected, so there is nothing to filter by.
        </span>
      )}
    </div>
  );
}

export default FilterBar;
