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

  const confidenceClass = (value) =>
    value >= 0.8 ? "pill good" : value >= 0.5 ? "pill ok" : "pill low";

  return (
    <div className="section">
      <h2>Column Mapping</h2>

      <p className="muted">
        {dataset.roles_confirmed
          ? "Confirmed. Hisaab uses these meanings for the dashboard and the Copilot."
          : "Hisaab guessed what each column means. Please check and confirm."}
      </p>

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
                <td><strong>{column.name}</strong></td>
                <td className="muted">{column.samples.join(", ")}</td>
                <td>
                  <select
                    value={edits[column.name] || ""}
                    onChange={(e) =>
                      setEdits({ ...edits, [column.name]: e.target.value })
                    }
                  >
                    <option value="">(not used)</option>
                    {roleOptions.map((option) => (
                      <option key={option.role} value={option.role}>
                        {option.label}
                      </option>
                    ))}
                  </select>
                </td>
                <td>
                  {column.role && (
                    <span className={confidenceClass(column.confidence)}>
                      {Math.round(column.confidence * 100)}%
                    </span>
                  )}
                </td>
                <td className="muted">{column.reason}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {repeated.length > 0 && (
        <p className="warning">
          Each meaning can be used for one column only. Repeated:{" "}
          {[...new Set(repeated)].join(", ")}
        </p>
      )}

      <button
        onClick={save}
        disabled={saving || repeated.length > 0}
      >
        {saving
          ? "Saving..."
          : changed
          ? "Save mapping"
          : dataset.roles_confirmed
          ? "Mapping confirmed"
          : "Confirm mapping"}
      </button>
    </div>
  );
}

export default ColumnMapping;
