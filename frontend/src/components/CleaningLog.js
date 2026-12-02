import React from "react";

const RULE_ICONS = {
  trimmed_whitespace: "ti-space",
  removed_total_row: "ti-sum",
  standardized_date: "ti-calendar",
  invalid_date: "ti-calendar-x",
  parsed_number: "ti-number",
  invalid_number: "ti-alert-triangle",
  unified_spelling: "ti-abc",
  removed_duplicate: "ti-copy-off",
};

// Summary of what cleaning did, then every change with before/after.
function CleaningLog({ summary, log }) {
  if (!summary) {
    return (
      <p className="muted">
        Not cleaned yet. Cleaning fixes numbers like "Rs. 1,200", standardizes
        dates, unifies spellings, and removes total rows and duplicates. Every
        change is listed here.
      </p>
    );
  }

  const stats = [
    { label: "Rows before → after", value: `${summary.original_rows} → ${summary.rows_after_cleaning}` },
    { label: "Duplicates removed", value: summary.duplicates_removed },
    { label: "Total rows removed", value: summary.total_rows_removed },
    { label: "Still missing (left empty)", value: summary.missing_values_remaining },
  ];

  return (
    <div>
      <div className="stat-grid">
        {stats.map((s) => (
          <div className="stat" key={s.label}>
            <div className="stat-label">{s.label}</div>
            <div className="stat-value">{s.value}</div>
          </div>
        ))}
      </div>

      {log && log.total > 0 && (
        <>
          <h3 className="subheading">
            Change log
            <span className="muted small">
              {" "}
              · {log.total} change{log.total === 1 ? "" : "s"}
              {log.total > log.entries.length ? `, first ${log.entries.length} shown` : ""}
            </span>
          </h3>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Row</th>
                  <th>Column</th>
                  <th>Before</th>
                  <th>After</th>
                  <th>What happened</th>
                </tr>
              </thead>
              <tbody>
                {log.entries.map((entry, index) => (
                  <tr key={index}>
                    <td className="muted">{entry.row_number}</td>
                    <td>{entry.column || <span className="muted">whole row</span>}</td>
                    <td className="mono before">{entry.old_value ?? ""}</td>
                    <td className="mono after">{entry.new_value ?? ""}</td>
                    <td>
                      <span className="rule">
                        <i className={`ti ${RULE_ICONS[entry.rule] || "ti-pencil"}`} aria-hidden="true" />
                        {entry.rule_label}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </div>
  );
}

export default CleaningLog;
