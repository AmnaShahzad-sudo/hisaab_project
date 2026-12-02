import React from "react";

import { longDate, money, number } from "../format";

function Change({ data, suffix }) {
  if (!data || data.change_pct === null || data.change_pct === undefined) {
    return <div className="kpi-foot">{suffix}</div>;
  }
  const pct = data.change_pct;
  const up = pct > 0;
  const flat = pct === 0;
  return (
    <div className={`kpi-foot ${flat ? "" : up ? "up" : "down"}`}>
      {!flat && (
        <i
          className={`ti ${up ? "ti-arrow-up-right" : "ti-arrow-down-right"}`}
          aria-hidden="true"
        />
      )}
      {Math.abs(pct)}% vs previous period
    </div>
  );
}

function KpiCards({ analytics }) {
  const c = analytics.comparison;
  const prev = c
    ? `Previous period: ${longDate(c.previous_range.start)} – ${longDate(c.previous_range.end)}`
    : undefined;

  const cards = [
    {
      label: "Total sales",
      value: money(analytics.total_sales),
      icon: "ti-cash",
      tone: "purple",
      foot: <Change data={c && c.total_sales} suffix={analytics.sales_formula ? `Sales = ${analytics.sales_formula}` : "No amount column"} />,
    },
    {
      label: "Units sold",
      value: number(analytics.total_quantity),
      icon: "ti-package",
      tone: "teal",
      foot: <Change data={c && c.total_quantity} suffix={analytics.total_quantity === null ? "No quantity column" : `${number(analytics.rows)} rows`} />,
    },
    {
      label: "Average price",
      value: money(analytics.average_price),
      icon: "ti-tag",
      tone: "coral",
      foot: <Change data={c && c.average_price} suffix={analytics.average_price === null ? "No price column" : "per unit"} />,
    },
    {
      label: "Top product",
      value: analytics.best_selling_product || "—",
      icon: "ti-trophy",
      tone: "amber",
      foot: (
        <div className="kpi-foot">
          {analytics.best_selling_product
            ? analytics.best_selling_by === "revenue"
              ? "by sales"
              : "by units sold"
            : "No product column"}
        </div>
      ),
    },
  ];

  return (
    <div className="kpi-grid" title={prev}>
      {cards.map((card) => (
        <div className="card kpi" key={card.label}>
          <div className="kpi-top">
            <span className="kpi-label">{card.label}</span>
            <span className={`kpi-icon ${card.tone}`}>
              <i className={`ti ${card.icon}`} aria-hidden="true" />
            </span>
          </div>
          <div className="kpi-value" title={String(card.value)}>
            {card.value}
          </div>
          {card.foot}
        </div>
      ))}
    </div>
  );
}

export default KpiCards;
