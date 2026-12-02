import React, { useRef, useState } from "react";

// Drag a file here or click to browse. Uploads straight away.
function UploadDropzone({ onUpload, busy, compact }) {
  const input = useRef(null);
  const [dragging, setDragging] = useState(false);

  const pick = (files) => {
    const file = files && files[0];
    if (file) onUpload(file);
  };

  return (
    <div
      className={`dropzone ${dragging ? "dragging" : ""} ${compact ? "compact" : ""}`}
      role="button"
      tabIndex={0}
      aria-label="Upload a CSV or Excel file"
      onClick={() => !busy && input.current.click()}
      onKeyDown={(e) => {
        if ((e.key === "Enter" || e.key === " ") && !busy) {
          e.preventDefault();
          input.current.click();
        }
      }}
      onDragOver={(e) => {
        e.preventDefault();
        setDragging(true);
      }}
      onDragLeave={() => setDragging(false)}
      onDrop={(e) => {
        e.preventDefault();
        setDragging(false);
        if (!busy) pick(e.dataTransfer.files);
      }}
    >
      <input
        ref={input}
        type="file"
        accept=".csv,.xlsx,.xls"
        hidden
        onChange={(e) => {
          pick(e.target.files);
          e.target.value = ""; // allow re-uploading the same file
        }}
      />
      <div className="dropzone-icon">
        <i className={`ti ${busy ? "ti-loader-2 spin" : "ti-cloud-upload"}`} aria-hidden="true" />
      </div>
      <div>
        <div className="dropzone-title">
          {busy ? "Uploading…" : "Drop a CSV or Excel file here, or click to browse"}
        </div>
        <div className="dropzone-hint">
          English or Roman-Urdu column names work, e.g. Tareekh, Cheez, Adad, Qeemat, Raqam
        </div>
      </div>
    </div>
  );
}

export default UploadDropzone;
