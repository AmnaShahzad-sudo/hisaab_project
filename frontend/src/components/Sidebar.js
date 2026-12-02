import React from "react";

export const PAGES = [
  { id: "dashboard", label: "Dashboard", icon: "ti-layout-dashboard" },
  { id: "data", label: "Data", icon: "ti-database" },
  { id: "chat", label: "Ask Hisaab", icon: "ti-message-circle" },
];

// Part 2 features, shown so the jury sees where the product is heading
const COMING_SOON = [
  { label: "Forecast", icon: "ti-trending-up" },
  { label: "Scan register", icon: "ti-scan" },
];

function Sidebar({ page, onNavigate }) {
  return (
    <aside className="sidebar">
      <div className="brand">
        <div className="brand-mark">H</div>
        <div>
          <div className="brand-name">Hisaab</div>
          <div className="brand-tag">BI Copilot</div>
        </div>
      </div>

      <nav className="nav">
        {PAGES.map((p) => (
          <a
            key={p.id}
            href={`#/${p.id}`}
            className={`nav-item ${page === p.id ? "active" : ""}`}
            aria-current={page === p.id ? "page" : undefined}
            onClick={(e) => {
              e.preventDefault();
              onNavigate(p.id);
            }}
          >
            <i className={`ti ${p.icon}`} aria-hidden="true" />
            <span>{p.label}</span>
          </a>
        ))}

        <div className="nav-section">Coming soon</div>
        {COMING_SOON.map((p) => (
          <div key={p.label} className="nav-item disabled" title="Coming in Part 2">
            <i className={`ti ${p.icon}`} aria-hidden="true" />
            <span>{p.label}</span>
          </div>
        ))}
      </nav>

      <div className="sidebar-foot">KSBL FYP 2026–27</div>
    </aside>
  );
}

export default Sidebar;
