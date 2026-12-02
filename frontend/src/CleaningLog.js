import React from "react";

// Every change cleaning made, so the user can see and trust it.
function CleaningLog({ summary, log }) {
  if (!summary) return null;

  return (
    <div className="section">
      <h2>Cleaning Result</h2>

      <div className="cards">
        <div className="card">
          <h3>Rows before / after</h3>
          <p>
            {summary.original_rows} → {summary.rows_after_cleaning}
          </p>
        </div>
        <div className="card">
          <h3>Duplicates removed</h3>
          <p>{summary.duplicates_removed}</p>
        </div>
        <div className="card">
          <h3>Total rows removed</h3>
          <p>{summary.total_rows_removed}</p>
        </div>
        <div className="card">
          <h3>Still missing (left empty)</h3>
          <p>{summary.missing_values_remaining}</p>
        </div>
      </div>

      {log && log.total > 0 && (
        <>
          <h3 className="subheading">
            Change log ({log.total} change{log.total === 1 ? "" : "s"}
            {log.total > log.entries.length
              ? `, showing first ${log.entries.length}`
              : ""}
            )
          </h3>

          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Data row</th>
                  <th>Column</th>
                  <th>Before</th>
                  <th>After</th>
                  <th>What happened</th>
                </tr>
              </thead>
              <tbody>
                {log.entries.map((entry, index) => (
                  <tr key={index}>
                    <td>{entry.row_number}</td>
                    <td>{entry.column || "(whole row)"}</td>
                    <td>{entry.old_value ?? ""}</td>
                    <td>{entry.new_value ?? ""}</td>
                    <td>{entry.rule_label}</td>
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
