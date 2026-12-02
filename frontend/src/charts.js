// Chart.js setup: register once, and give every chart the same calm style.
import {
  Chart as ChartJS,
  ArcElement,
  BarElement,
  CategoryScale,
  Filler,
  Legend,
  LinearScale,
  LineElement,
  PointElement,
  Tooltip,
} from "chart.js";

import { money } from "./format";

ChartJS.register(
  ArcElement,
  BarElement,
  CategoryScale,
  Filler,
  Legend,
  LinearScale,
  LineElement,
  PointElement,
  Tooltip
);

ChartJS.defaults.font.family =
  "Inter, system-ui, -apple-system, Segoe UI, Roboto, sans-serif";
ChartJS.defaults.font.size = 12;
ChartJS.defaults.color = "#6b7280";
ChartJS.defaults.plugins.tooltip.backgroundColor = "#1f2937";
ChartJS.defaults.plugins.tooltip.padding = 10;
ChartJS.defaults.plugins.tooltip.cornerRadius = 8;
ChartJS.defaults.maintainAspectRatio = false;

export const PALETTE = [
  "#534AB7", "#1D9E75", "#D85A30", "#7F77DD", "#EF9F27",
  "#378ADD", "#D4537E", "#5DCAA5", "#888780", "#AFA9EC",
];

const grid = { color: "#eef0f4", drawTicks: false };
const noGrid = { display: false };

export const moneyAxis = {
  beginAtZero: true,
  grid,
  border: { display: false },
  ticks: {
    padding: 8,
    callback: (value) =>
      Number(value) >= 1000 ? `${Math.round(value / 1000)}k` : value,
  },
};

export const lineOptions = {
  plugins: {
    legend: { display: false },
    tooltip: { callbacks: { label: (ctx) => money(ctx.parsed.y) } },
  },
  scales: {
    x: { grid: noGrid, border: { display: false }, ticks: { padding: 8 } },
    y: moneyAxis,
  },
  interaction: { intersect: false, mode: "index" },
};

export const barOptions = {
  plugins: {
    legend: { display: false },
    tooltip: { callbacks: { label: (ctx) => money(ctx.parsed.y) } },
  },
  scales: {
    x: { grid: noGrid, border: { display: false } },
    y: moneyAxis,
  },
};

export const doughnutOptions = {
  cutout: "68%",
  plugins: {
    legend: {
      position: "right",
      labels: { boxWidth: 10, boxHeight: 10, usePointStyle: true, padding: 12 },
    },
    tooltip: {
      callbacks: { label: (ctx) => `${ctx.label}: ${ctx.parsed} units` },
    },
  },
};
