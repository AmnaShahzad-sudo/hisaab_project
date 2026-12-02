"""
Work out what each column in an uploaded file means ("column roles"), so the
rest of Hisaab never depends on exact names like "Date" or "Price".

Roles:
  date, product, category, quantity, unit_price, amount, customer, cost

Detection uses two kinds of evidence:
  1. the column NAME, matched against English and Roman-Urdu synonyms
     ("qty", "adad", "qeemat", "raqam", "tareekh", ...)
  2. the column VALUES (do they parse as dates? numbers? whole numbers?
     how many distinct values? does amount = quantity x price?)

Each column gets a role (or None), a confidence between 0 and 1 and a
human-readable reason, which the mapping screen shows so the user can
confirm or correct it.
"""

import re

import pandas as pd

from parsing import date_like_ratio, is_blank, number_ratio, to_number

ROLES = [
    "date",
    "product",
    "category",
    "quantity",
    "unit_price",
    "amount",
    "customer",
    "cost",
]

ROLE_LABELS = {
    "date": "Date",
    "product": "Product / item",
    "category": "Category",
    "quantity": "Quantity",
    "unit_price": "Unit price",
    "amount": "Amount / total",
    "customer": "Customer / party",
    "cost": "Cost price",
}

NUMERIC_ROLES = {"quantity", "unit_price", "amount", "cost"}
TEXT_ROLES = {"product", "category", "customer"}

# Strong synonyms: almost certainly this role.
STRONG = {
    "date": [
        "date", "order date", "invoice date", "sale date", "transaction date",
        "bill date", "tareekh", "tarikh", "taareekh", "tareek", "dated",
    ],
    "product": [
        "product", "product name", "item", "item name", "items", "sku",
        "sku name", "article", "goods", "particulars", "cheez", "cheez ka naam",
        "saman", "samaan", "maal", "product description", "item description",
    ],
    "category": [
        "category", "product category", "item category", "department",
        "kism", "qisam", "qism",
    ],
    "quantity": [
        "quantity", "qty", "units", "units sold", "quantity sold", "pcs",
        "pieces", "nos", "no of items", "adad", "tadaad", "tadad", "miqdar",
    ],
    "unit_price": [
        "unit price", "price", "rate", "price per unit", "rate per unit",
        "selling price", "sale price", "mrp", "qeemat", "qimat", "keemat",
        "unit rate", "fi adad",
    ],
    "amount": [
        "amount", "total amount", "net amount", "bill amount", "sales amount",
        "line total", "total price", "revenue", "raqam", "rakam", "kul raqam",
        "invoice amount", "grand total", "subtotal", "sub total",
    ],
    "customer": [
        "customer", "customer name", "client", "client name", "party",
        "party name", "buyer", "gahak", "gaahak", "grahak", "khareedar",
    ],
    "cost": [
        "cost", "cost price", "purchase price", "unit cost", "buying price",
        "khareed", "khareed qeemat", "lagat",
    ],
}

# Weak synonyms: hint only, values must agree.
WEAK = {
    "date": ["day", "din", "time", "month"],
    "product": ["description", "name", "naam", "detail", "details"],
    "category": ["type", "group", "class", "section"],
    "quantity": ["count", "number", "no", "qnty", "quantity"],
    "unit_price": ["per unit", "each"],
    "amount": ["total", "sales", "sale", "value", "bill", "kul", "jama"],
    "customer": ["name", "naam", "account"],
    "cost": ["purchase"],
}


def normalize_name(name):
    text = str(name).lower()
    text = re.sub(r"\(.*?\)", " ", text)          # drop "(PKR)", "(Rs)"
    text = re.sub(r"[^a-z0-9؀-ۿ]+", " ", text)
    text = re.sub(r"\b(rs|pkr|in|the|of)\b", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _contains(name, phrase):
    return re.search(rf"(^|\s){re.escape(phrase)}(\s|$)", name) is not None


def name_scores(column_name):
    """Return {role: (score, matched_phrase)} from the column name alone."""
    name = normalize_name(column_name)
    scores = {}
    for role in ROLES:
        best = (0.0, None)
        for phrase in STRONG[role]:
            if name == phrase:
                candidate = (0.95, phrase)
            elif _contains(name, phrase):
                candidate = (0.8 + min(len(phrase), 15) / 1000, phrase)
            else:
                continue
            if candidate[0] > best[0]:
                best = candidate
        if best[0] == 0:
            for phrase in WEAK[role]:
                if name == phrase or _contains(name, phrase):
                    best = max(best, (0.5, phrase))
        if best[0] > 0:
            scores[role] = best
    return scores


def header_keyword_score(cells):
    """How many cells in a row look like known column names (used by ingest)."""
    return sum(
        1 for cell in cells
        if isinstance(cell, str) and any(
            score >= 0.8 for score, _ in name_scores(cell).values()
        )
    )


def profile(series):
    values = series[~series.map(is_blank)]
    info = {
        "filled": int(len(values)),
        "date_ratio": date_like_ratio(values) if len(values) else 0.0,
        "number_ratio": number_ratio(values) if len(values) else 0.0,
        "unique": int(values.astype(str).str.strip().str.lower().nunique()),
    }
    info["unique_ratio"] = info["unique"] / max(info["filled"], 1)
    numbers = to_number(values).dropna()
    info["all_integers"] = bool(len(numbers)) and bool((numbers % 1 == 0).all())
    info["median"] = float(numbers.median()) if len(numbers) else None
    return info


def _values_fit(role, p):
    if p["filled"] == 0:
        return True  # nothing to contradict the name
    if role == "date":
        return p["date_ratio"] >= 0.6
    if role in NUMERIC_ROLES:
        return p["number_ratio"] >= 0.6 and p["date_ratio"] < 0.5
    if role in TEXT_ROLES:
        return p["number_ratio"] < 0.5 and p["date_ratio"] < 0.5
    return True


def _value_guess(p):
    """Best guess from values only, used when the name gives no usable hint."""
    if p["filled"] == 0:
        return []
    if p["date_ratio"] >= 0.8:
        return [("date", 0.6, "values look like dates")]
    if p["number_ratio"] >= 0.8:
        guesses = []
        if p["all_integers"] and (p["median"] or 0) <= 1000:
            guesses.append(("quantity", 0.4, "small whole numbers"))
        guesses.append(("amount", 0.35, "numeric values"))
        guesses.append(("unit_price", 0.3, "numeric values"))
        return guesses
    if p["number_ratio"] < 0.3:
        if p["unique_ratio"] <= 0.6:
            return [
                ("product", 0.4, "repeated text values"),
                ("category", 0.3, "repeated text values"),
            ]
        return [("product", 0.3, "text values")]
    return []


def detect_roles(df):
    """
    Return a list (one item per column, in order):
      {name, role, confidence, reason, samples}
    """
    profiles = {c: profile(df[c]) for c in df.columns}
    candidates = []  # (confidence, column, role, reason)

    for column in df.columns:
        p = profiles[column]
        from_name = name_scores(column)
        named_any = False

        for role, (score, phrase) in from_name.items():
            if _values_fit(role, p):
                named_any = True
                candidates.append(
                    (score, column, role, f'name matches "{phrase}"')
                )
            elif score >= 0.8:
                candidates.append(
                    (0.2, column, role,
                     f'name matches "{phrase}" but values do not fit')
                )

        for role, score, reason in _value_guess(p):
            if named_any:
                score -= 0.2  # name evidence wins over value-only guesses
            candidates.append((score, column, role, reason))

    # Greedy assignment: highest confidence first, each role used once.
    candidates.sort(key=lambda c: c[0], reverse=True)
    assigned = {}  # column -> (role, confidence, reason)
    used_roles = set()
    for score, column, role, reason in candidates:
        if score < 0.25 or column in assigned or role in used_roles:
            continue
        assigned[column] = (role, score, reason)
        used_roles.add(role)

    _check_amount_formula(df, assigned)

    result = []
    for column in df.columns:
        role, confidence, reason = assigned.get(
            column, (None, 0.0, "no matching name or value pattern")
        )
        samples = [
            str(v) for v in df[column].dropna().astype(str).head(3).tolist()
        ]
        result.append({
            "name": column,
            "role": role,
            "confidence": round(min(confidence, 0.99), 2),
            "reason": reason,
            "samples": samples,
        })
    return result


def _check_amount_formula(df, assigned):
    """
    If amount = quantity x unit_price for most rows, that confirms all three.
    If only quantity and price are known, look for an unassigned numeric
    column that equals their product and mark it as the amount.
    """
    by_role = {role: col for col, (role, _, _) in assigned.items()}
    qty_col, price_col = by_role.get("quantity"), by_role.get("unit_price")
    if not (qty_col and price_col):
        return

    expected = to_number(df[qty_col]) * to_number(df[price_col])

    def match_ratio(col):
        actual = to_number(df[col])
        both = expected.notna() & actual.notna()
        if both.sum() == 0:
            return 0.0
        close = (expected[both] - actual[both]).abs() <= (
            0.01 * actual[both].abs() + 0.5
        )
        return float(close.mean())

    amount_col = by_role.get("amount")
    if amount_col:
        ratio = match_ratio(amount_col)
        if ratio >= 0.8:
            for col in (qty_col, price_col, amount_col):
                role, conf, reason = assigned[col]
                assigned[col] = (
                    role,
                    max(conf, 0.75) + 0.1,
                    f"{reason}; amount = quantity x price in {ratio:.0%} of rows",
                )
        return

    for col in df.columns:
        if col in assigned:
            continue
        ratio = match_ratio(col)
        if ratio >= 0.8:
            assigned[col] = (
                "amount", 0.8,
                f"equals quantity x price in {ratio:.0%} of rows",
            )
            return


def roles_by_name(columns):
    """{role: column_name} from the stored column list."""
    return {c["role"]: c["name"] for c in columns if c.get("role")}
