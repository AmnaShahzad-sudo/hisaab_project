"""
Business numbers computed from column ROLES, never from fixed column names.

`standardize()` turns any dataset into one standard table with columns:
    date, product, category, customer, quantity, unit_price, cost, revenue
(only those the file actually has), plus a description of how revenue was
calculated, which is shown to the user as part of every answer.

It works on raw tables too (values are converted on the fly), so the
dashboard is meaningful straight after upload, before cleaning.
"""

import pandas as pd

from parsing import is_blank, to_date, to_number
from schema_detect import roles_by_name


class Standardized:
    def __init__(self, frame, labels, revenue_formula):
        self.frame = frame              # standard columns
        self.labels = labels            # role -> original column name
        self.revenue_formula = revenue_formula  # e.g. "Adad x Qeemat"

    def has(self, *roles):
        return all(r in self.frame.columns for r in roles)


def standardize(df, columns):
    labels = roles_by_name(columns)
    out = pd.DataFrame(index=df.index)

    if "date" in labels:
        out["date"] = to_date(df[labels["date"]])

    for role in ("product", "category", "customer"):
        if role in labels:
            out[role] = df[labels[role]].map(
                lambda v: None if is_blank(v) else str(v).strip()
            )

    for role in ("quantity", "unit_price", "cost", "amount"):
        if role in labels:
            out[role] = to_number(df[labels[role]])

    revenue_formula = None
    if "amount" in out.columns:
        out["revenue"] = out["amount"]
        revenue_formula = labels["amount"]
        # fill gaps in amount from quantity x price when both are known
        if "quantity" in out.columns and "unit_price" in out.columns:
            out["revenue"] = out["revenue"].fillna(
                out["quantity"] * out["unit_price"]
            )
    elif "quantity" in out.columns and "unit_price" in out.columns:
        out["revenue"] = out["quantity"] * out["unit_price"]
        revenue_formula = f"{labels['quantity']} x {labels['unit_price']}"

    return Standardized(out, labels, revenue_formula)


def filter_options(s):
    """Values the filter bar can offer for this dataset."""
    f = s.frame
    options = {"date_range": None, "products": [], "categories": []}
    if s.has("date") and f["date"].notna().any():
        options["date_range"] = {
            "start": f["date"].min().strftime("%Y-%m-%d"),
            "end": f["date"].max().strftime("%Y-%m-%d"),
        }
    if s.has("product"):
        options["products"] = sorted(f["product"].dropna().unique().tolist())
    if s.has("category"):
        options["categories"] = sorted(f["category"].dropna().unique().tolist())
    return options


def apply_filters(s, start=None, end=None, product=None, category=None):
    """
    Keep only rows inside the date range / matching product or category.
    Returns (filtered Standardized, human-readable description or None).
    Filters on a column the file does not have are ignored.
    """
    f = s.frame
    keep = pd.Series(True, index=f.index)
    parts = []

    if s.has("date") and (start or end):
        if start:
            keep &= f["date"] >= pd.Timestamp(start)
        if end:
            # inclusive end date: everything before the next midnight
            keep &= f["date"] < pd.Timestamp(end) + pd.Timedelta(days=1)
        parts.append(f"{start or 'start'} to {end or 'end'}")

    if s.has("product") and product:
        keep &= f["product"].str.casefold() == str(product).casefold()
        parts.append(f"{s.labels['product']} = {product}")

    if s.has("category") and category:
        keep &= f["category"].str.casefold() == str(category).casefold()
        parts.append(f"{s.labels['category']} = {category}")

    filtered = Standardized(f[keep.fillna(False)], s.labels, s.revenue_formula)
    return filtered, (", ".join(parts) if parts else None)


def _num(value, digits=2):
    if value is None or pd.isna(value):
        return None
    value = float(value)
    return int(value) if value.is_integer() else round(value, digits)


def overview(s):
    f = s.frame
    total_quantity = _num(f["quantity"].sum()) if s.has("quantity") else None
    total_sales = _num(f["revenue"].sum()) if s.has("revenue") else None
    average_price = (
        _num(f["unit_price"].mean()) if s.has("unit_price") else None
    )

    best_product = None
    best_by = None
    if s.has("product", "quantity"):
        by_qty = f.groupby("product")["quantity"].sum()
        if not by_qty.empty:
            best_product, best_by = by_qty.idxmax(), "quantity"
    elif s.has("product", "revenue"):
        by_rev = f.groupby("product")["revenue"].sum()
        if not by_rev.empty:
            best_product, best_by = by_rev.idxmax(), "revenue"

    date_range = None
    if s.has("date") and f["date"].notna().any():
        date_range = {
            "start": f["date"].min().strftime("%Y-%m-%d"),
            "end": f["date"].max().strftime("%Y-%m-%d"),
        }

    return {
        "total_quantity": total_quantity,
        "total_sales": total_sales,
        "average_price": average_price,
        "best_selling_product": best_product,
        "best_selling_by": best_by,
        "sales_formula": s.revenue_formula,
        "date_range": date_range,
        "rows": int(len(f)),
        "roles": s.labels,
    }


def charts(s, top=15):
    f = s.frame
    result = {}

    if s.has("product", "revenue"):
        sales = f.groupby("product")["revenue"].sum().sort_values(ascending=False)
        result["sales_by_product"] = {k: _num(v) for k, v in sales.head(top).items()}

    if s.has("product", "quantity"):
        qty = f.groupby("product")["quantity"].sum().sort_values(ascending=False)
        result["quantity_by_product"] = {k: _num(v) for k, v in qty.head(top).items()}

    if s.has("category", "revenue"):
        cat = f.groupby("category")["revenue"].sum().sort_values(ascending=False)
        result["sales_by_category"] = {k: _num(v) for k, v in cat.head(top).items()}

    if s.has("date", "revenue"):
        dated = f.dropna(subset=["date"])
        if not dated.empty:
            span_days = (dated["date"].max() - dated["date"].min()).days
            if span_days > 92:
                grain = "month"
                keys = dated["date"].dt.strftime("%Y-%m")
            else:
                grain = "day"
                keys = dated["date"].dt.strftime("%Y-%m-%d")
            over_time = dated.groupby(keys)["revenue"].sum().sort_index()
            result["sales_over_time"] = {k: _num(v) for k, v in over_time.items()}
            result["sales_over_time_grain"] = grain

    result["sales_formula"] = s.revenue_formula
    return result
