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
ChartJS.defaults.color = "#647487";
ChartJS.defaults.plugins.tooltip.backgroundColor = "#193d5c";
ChartJS.defaults.plugins.tooltip.padding = 10;
ChartJS.defaults.plugins.tooltip.cornerRadius = 8;
ChartJS.defaults.maintainAspectRatio = false;

export const PALETTE = [
  "#234E70", "#4C7898", "#D99735", "#2B796C", "#7895AA",
  "#B86E3B", "#44617D", "#9EAFB9", "#6F8A83", "#C0A16B",
];

const grid = { color: "#edf1f5", drawTicks: false };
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
