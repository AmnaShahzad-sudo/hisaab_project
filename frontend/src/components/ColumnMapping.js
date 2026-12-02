import React, { useEffect, useState } from "react";

// Shows what Hisaab thinks each column means and lets the user correct it.
function ColumnMapping({ dataset, roleOptions, onSave }) {
  const [edits, setEdits] = useState({});
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    const initial = {};
    dataset.columns.forEach((column) => {
      initial[column.name] = column.role || "";
    });
    setEdits(initial);
  }, [dataset]);

  const used = Object.values(edits).filter(Boolean);
  const repeated = used.filter((role, i) => used.indexOf(role) !== i);
  const changed = dataset.columns.some(
    (column) => (column.role || "") !== (edits[column.name] || "")
  );

  const save = async () => {
    const roles = {};
    Object.entries(edits).forEach(([name, role]) => {
      roles[name] = role || null;
    });
    setSaving(true);
    try {
      await onSave(roles);
    } finally {
      setSaving(false);
    }
  };

  const tone = (value) => (value >= 0.8 ? "good" : value >= 0.5 ? "ok" : "low");

  return (
    <div>
      <div className="section-head">
        <p className="muted">
          {dataset.roles_confirmed
            ? "Confirmed. The dashboard and Ask Hisaab use these meanings."
            : "Hisaab guessed what each column means. Check them and confirm."}
        </p>
        <button
          className={`btn ${changed || !dataset.roles_confirmed ? "primary" : ""}`}
          onClick={save}
          disabled={saving || repeated.length > 0 || (!changed && dataset.roles_confirmed)}
        >
          <i className="ti ti-check" aria-hidden="true" />
          {saving ? "Saving…" : changed ? "Save mapping" : dataset.roles_confirmed ? "Confirmed" : "Confirm mapping"}
        </button>
      </div>

      {repeated.length > 0 && (
        <p className="error-text">
          Each meaning can be used for one column only. Repeated:{" "}
          {[...new Set(repeated)].join(", ")}
        </p>
      )}

      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Column in your file</th>
              <th>Sample values</th>
              <th>Means</th>
              <th>Confidence</th>
              <th>Why</th>
            </tr>
          </thead>
          <tbody>
            {dataset.columns.map((column) => (
              <tr key={column.name}>
                <td className="strong">{column.name}</td>
                <td className="muted truncate" title={column.samples.join(", ")}>
                  {column.samples.join(", ")}
                </td>
                <td>
                  <select
                    aria-label={`Meaning of ${column.name}`}
                    value={edits[column.name] || ""}
                    onChange={(e) =>
                      setEdits({ ...edits, [column.name]: e.target.value })
                    }
                  >
                    <option value="">Not used</option>
                    {roleOptions.map((option) => (
                      <option key={option.role} value={option.role}>
                        {option.label}
                      </option>
                    ))}
                  </select>
                </td>
                <td>
                  {column.role && (
                    <span className={`pill ${tone(column.confidence)}`}>
                      {Math.round(column.confidence * 100)}%
                    </span>
                  )}
                </td>
                <td className="muted small">{column.reason}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

export default ColumnMapping;
