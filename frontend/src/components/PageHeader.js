import React from "react";

// Title row at the top of each page, with the dataset picker on the right.
function PageHeader({ title, subtitle, datasets, datasetId, onSelectDataset, children }) {
  return (
    <header className="page-header">
      <div>
        <h1>{title}</h1>
        {subtitle && <p className="page-subtitle">{subtitle}</p>}
      </div>

      <div className="page-actions">
        {children}
        {datasets.length > 0 && (
          <label className="dataset-picker">
            <i className="ti ti-file-spreadsheet" aria-hidden="true" />
            <span className="sr-only">Dataset</span>
            <select
              value={datasetId || ""}
              onChange={(e) => onSelectDataset(Number(e.target.value))}
            >
              {datasets.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.name}
                </option>
              ))}
            </select>
          </label>
        )}
      </div>
    </header>
  );
}

export default PageHeader;
