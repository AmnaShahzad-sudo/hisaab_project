import React, { useState } from "react";

import { api } from "../api";
import CleaningLog from "../components/CleaningLog";
import ColumnMapping from "../components/ColumnMapping";
import PageHeader from "../components/PageHeader";
import UploadDropzone from "../components/UploadDropzone";
import { longDate, number } from "../format";

const TABS = [
  { id: "columns", label: "Columns", icon: "ti-columns-3" },
  { id: "cleaning", label: "Cleaning", icon: "ti-wash" },
  { id: "preview", label: "Preview", icon: "ti-table" },
];

function DataPage({
  datasets, datasetId, onSelectDataset, dataset, preview, dataQuality,
  cleaningLog, roleOptions, busy, onUpload, onClean, onSaveRoles, onDelete,
}) {
  const [tab, setTab] = useState("columns");

  const detected = dataset ? dataset.columns.filter((c) => c.role).length : 0;

  return (
    <>
      <PageHeader
        title="Data"
        subtitle="Upload files, check what each column means, and clean them"
        datasets={[]}
      />

      <section className="card">
        <UploadDropzone onUpload={onUpload} busy={busy === "upload"} compact={datasets.length > 0} />
      </section>

      {datasets.length > 0 && (
        <section className="card">
          <div className="card-head">
            <h2>Your datasets</h2>
            <span className="card-sub">{datasets.length} file{datasets.length === 1 ? "" : "s"}</span>
          </div>
          <div className="table-wrap flush">
            <table className="datasets">
              <thead>
                <tr>
                  <th>Name</th>
                  <th>Rows</th>
                  <th>Status</th>
                  <th>Uploaded</th>
                  <th aria-label="Actions" />
                </tr>
              </thead>
              <tbody>
                {datasets.map((d) => (
                  <tr
                    key={d.id}
                    className={d.id === datasetId ? "selected" : ""}
                    onClick={() => onSelectDataset(d.id)}
                  >
                    <td>
                      <div className="file-cell">
                        <i className="ti ti-file-spreadsheet" aria-hidden="true" />
                        <div>
                          <div className="strong">{d.name}</div>
                          <div className="muted small">{d.original_filename}</div>
                        </div>
                      </div>
                    </td>
                    <td>{number(d.rows)}</td>
                    <td>
                      <span className={`pill ${d.is_cleaned ? "good" : "neutral"}`}>
                        {d.is_cleaned ? "Cleaned" : "Raw"}
                      </span>{" "}
                      {d.roles_confirmed && <span className="pill neutral">Columns confirmed</span>}
                    </td>
                    <td className="muted">{longDate(d.created_at)}</td>
                    <td className="row-actions">
                      {d.id === datasetId ? (
                        <span className="muted small">Selected</span>
                      ) : (
                        <button className="btn sm ghost">Open</button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {dataset && (
        <section className="card">
          <div className="card-head wrap">
            <div>
              <h2>{dataset.name}</h2>
              <span className="card-sub">
                {number(dataset.rows)} rows · understood {detected} of {dataset.columns.length} columns
                {dataset.ingest_info && dataset.ingest_info.skipped_rows_above_header > 0 &&
                  ` · skipped ${dataset.ingest_info.skipped_rows_above_header} title row(s) above the header`}
              </span>
            </div>
            <div className="btn-row">
              <button className="btn primary" onClick={onClean} disabled={busy === "clean"}>
                <i className={`ti ${busy === "clean" ? "ti-loader-2 spin" : "ti-wand"}`} aria-hidden="true" />
                {dataset.is_cleaned ? "Clean again" : "Clean data"}
              </button>
              {[["xlsx", "Excel"], ["csv", "CSV"]].map(([format, label]) => (
                <a
                  key={format}
                  className={`btn ${dataset.is_cleaned ? "" : "disabled"}`}
                  href={dataset.is_cleaned
                    ? api.url("/download-cleaned-data", { dataset_id: dataset.id, format })
                    : undefined}
                  aria-disabled={!dataset.is_cleaned}
                  title={dataset.is_cleaned ? `Download the cleaned data as ${label}` : "Clean the data first"}
                >
                  <i className="ti ti-download" aria-hidden="true" /> {label}
                </a>
              ))}
              <button className="btn danger-ghost" onClick={onDelete} aria-label="Delete dataset" title="Delete dataset">
                <i className="ti ti-trash" aria-hidden="true" />
              </button>
            </div>
          </div>

          <div className="tabs" role="tablist">
            {TABS.map((t) => (
              <button
                key={t.id}
                role="tab"
                aria-selected={tab === t.id}
                className={`tab ${tab === t.id ? "active" : ""}`}
                onClick={() => setTab(t.id)}
              >
                <i className={`ti ${t.icon}`} aria-hidden="true" />
                {t.label}
                {t.id === "cleaning" && cleaningLog && (
                  <span className="tab-count">{cleaningLog.total}</span>
                )}
              </button>
            ))}
          </div>

          <div className="tab-body">
            {tab === "columns" && (
              <ColumnMapping dataset={dataset} roleOptions={roleOptions} onSave={onSaveRoles} />
            )}

            {tab === "cleaning" && (
              <CleaningLog summary={dataset.cleaning_summary} log={cleaningLog} />
            )}

            {tab === "preview" && preview && (
              <>
                {dataQuality && (
                  <div className="stat-grid">
                    <div className="stat">
                      <div className="stat-label">Rows</div>
                      <div className="stat-value">{number(dataQuality.total_rows)}</div>
                    </div>
                    <div className="stat">
                      <div className="stat-label">Columns</div>
                      <div className="stat-value">{dataQuality.total_columns}</div>
                    </div>
                    <div className="stat">
                      <div className="stat-label">Empty cells</div>
                      <div className="stat-value">{dataQuality.missing_values}</div>
                    </div>
                    <div className="stat">
                      <div className="stat-label">Duplicate rows</div>
                      <div className="stat-value">{dataQuality.duplicate_rows}</div>
                    </div>
                  </div>
                )}
                <p className="muted small">
                  {preview.source === "cleaned" ? "Cleaned data" : "As uploaded"}, first{" "}
                  {preview.rows.length} rows
                </p>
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
              </>
            )}
          </div>
        </section>
      )}
    </>
  );
}

export default DataPage;
