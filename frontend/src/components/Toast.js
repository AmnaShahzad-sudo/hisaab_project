import React, { useEffect } from "react";

// Small notification in the corner that disappears after a few seconds.
function Toast({ toast, onClose }) {
  useEffect(() => {
    if (!toast) return undefined;
    const timer = setTimeout(onClose, toast.kind === "error" ? 8000 : 4500);
    return () => clearTimeout(timer);
  }, [toast, onClose]);

  if (!toast) return null;

  return (
    <div className={`toast ${toast.kind}`} role="status" aria-live="polite">
      <i
        className={`ti ${toast.kind === "error" ? "ti-alert-circle" : "ti-circle-check"}`}
        aria-hidden="true"
      />
      <span>{toast.text}</span>
      <button className="toast-close" onClick={onClose} aria-label="Dismiss">
        <i className="ti ti-x" aria-hidden="true" />
      </button>
    </div>
  );
}

export default Toast;
