// Small display helpers shared by the pages.

export const money = (value) =>
  value === null || value === undefined
    ? "—"
    : "Rs. " +
      Number(value).toLocaleString(undefined, { maximumFractionDigits: 0 });

export const number = (value) =>
  value === null || value === undefined ? "—" : Number(value).toLocaleString();

export const shortDate = (iso) => {
  if (!iso) return "";
  const d = new Date(iso.slice(0, 10) + "T00:00:00");
  return d.toLocaleDateString(undefined, { day: "numeric", month: "short" });
};

export const longDate = (iso) => {
  if (!iso) return "";
  const d = new Date(iso.slice(0, 10) + "T00:00:00");
  return d.toLocaleDateString(undefined, {
    day: "numeric",
    month: "short",
    year: "numeric",
  });
};

// only send filters that are set
export const toParams = (filters) => {
  const params = {};
  Object.entries(filters).forEach(([key, value]) => {
    if (value) params[key] = value;
  });
  return params;
};
