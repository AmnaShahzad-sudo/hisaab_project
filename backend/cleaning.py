"""
Clean a dataset using its column roles, recording every change.

Rules (in order):
  trimmed_whitespace   " sugar " -> "sugar"
  removed_total_row    rows like "Total ... 42,820" at the bottom of a register
  standardized_date    "02/12/26" -> "2026-12-02"
  invalid_date         value that is not a date -> left empty and flagged
  parsed_number        "Rs. 1,200" -> 1200
  invalid_number       value that is not a number -> left empty and flagged
  unified_spelling     "rice 5KG" -> "Rice 5kg" (most common spelling wins)
  removed_duplicate    exact repeated row

Missing values are NOT filled with 0 any more: a blank quantity is unknown,
not zero, and filling it would silently change totals and averages.
"""

import re

import pandas as pd

from parsing import is_blank, to_date, to_number
from schema_detect import NUMERIC_ROLES, TEXT_ROLES

TOTAL_WORDS = re.compile(
    r"^(grand\s*total|sub\s*-?\s*total|total(\s+\w+)?|kul(\s+raqam)?|jama)$",
    re.IGNORECASE,
)

RULE_LABELS = {
    "trimmed_whitespace": "Removed extra spaces",
    "removed_total_row": "Removed a total/summary row",
    "standardized_date": "Standardized date",
    "invalid_date": "Not a valid date (left empty)",
    "parsed_number": "Converted to a number",
    "invalid_number": "Not a valid number (left empty)",
    "unified_spelling": "Unified spelling",
    "removed_duplicate": "Removed duplicate row",
}


def clean_dataset(raw, columns):
    df = raw.copy()
    df.insert(0, "_row", range(1, len(df) + 1))  # original row number
    log = []
    roles = {c["name"]: c.get("role") for c in columns}
    original_rows = len(df)

    # 1. trim whitespace in every text cell
    for col in df.columns[1:]:
        for idx, value in df[col].items():
            if isinstance(value, str) and value != value.strip():
                new = re.sub(r"\s+", " ", value).strip() or None
                log.append(_entry(df, idx, col, value, new, "trimmed_whitespace"))
                df.at[idx, col] = new

    # 2. remove total / summary rows
    total_rows = []
    for idx, row in df.iterrows():
        cells = [v for v in row.iloc[1:] if not is_blank(v)]
        texts = [v for v in cells if isinstance(v, str) and TOTAL_WORDS.match(v.strip())]
        if texts and len(cells) <= max(2, len(row) // 2):
            total_rows.append(idx)
            log.append(_entry(
                df, idx, None, " | ".join(str(v) for v in cells), None,
                "removed_total_row",
            ))
    df = df.drop(index=total_rows)

    # 3. convert by role
    invalid_dates = invalid_numbers = 0
    for col, role in roles.items():
        if role is None or col not in df.columns:
            continue

        if role == "date":
            parsed = to_date(df[col])
            for idx, old in df[col].items():
                if is_blank(old):
                    continue
                new = parsed[idx]
                if pd.isna(new):
                    invalid_dates += 1
                    log.append(_entry(df, idx, col, old, None, "invalid_date"))
                else:
                    iso = new.strftime("%Y-%m-%d")
                    if str(old) != iso:
                        log.append(_entry(df, idx, col, old, iso, "standardized_date"))
            df[col] = parsed.dt.strftime("%Y-%m-%d").where(parsed.notna(), None)

        elif role in NUMERIC_ROLES:
            parsed = to_number(df[col])
            for idx, old in df[col].items():
                if is_blank(old):
                    continue
                new = parsed[idx]
                if pd.isna(new):
                    invalid_numbers += 1
                    log.append(_entry(df, idx, col, old, None, "invalid_number"))
                elif str(old) != _format_number(new):
                    log.append(_entry(df, idx, col, old, _format_number(new),
                                      "parsed_number"))
            df[col] = parsed

        elif role in TEXT_ROLES:
            canonical = _canonical_spellings(df[col])
            for idx, old in df[col].items():
                if is_blank(old):
                    continue
                new = canonical.get(str(old).casefold(), old)
                if new != old:
                    log.append(_entry(df, idx, col, old, new, "unified_spelling"))
                    df.at[idx, col] = new

    # 4. remove exact duplicate rows (after values are normalized)
    data_cols = [c for c in df.columns if c != "_row"]
    duplicated = df.duplicated(subset=data_cols, keep="first")
    for idx in df.index[duplicated]:
        log.append(_entry(df, idx, None, None, None, "removed_duplicate"))
    df = df[~duplicated]

    # 5. report what is still missing (but do not invent values)
    clean = df.drop(columns="_row").reset_index(drop=True)
    missing_by_column = {
        col: int(clean[col].map(is_blank).sum()) for col in clean.columns
    }

    changes_by_rule = {}
    for e in log:
        changes_by_rule[e["rule"]] = changes_by_rule.get(e["rule"], 0) + 1

    summary = {
        "original_rows": original_rows,
        "rows_after_cleaning": len(clean),
        "duplicates_removed": int(duplicated.sum()),
        "total_rows_removed": len(total_rows),
        "invalid_dates": invalid_dates,
        "invalid_numbers": invalid_numbers,
        "missing_values_remaining": int(sum(missing_by_column.values())),
        "missing_by_column": missing_by_column,
        "changes": len(log),
        "changes_by_rule": changes_by_rule,
    }
    return clean, log, summary


def _entry(df, idx, column, old, new, rule):
    return {
        "row_number": int(df.at[idx, "_row"]),
        "column": column,
        "old_value": old,
        "new_value": new,
        "rule": rule,
    }


def _format_number(value):
    return str(int(value)) if float(value).is_integer() else str(value)


def _canonical_spellings(series):
    """
    Map each case-insensitive spelling to its most common form.
    "Sugar" x3, "sugar" x1 -> both become "Sugar".
    On a tie, prefer the version that starts with a capital letter.
    """
    values = series[~series.map(is_blank)].astype(str)
    mapping = {}
    for key, group in values.groupby(values.str.casefold()):
        counts = group.value_counts()
        best = sorted(
            counts.index,
            key=lambda v: (-counts[v], not v[:1].isupper(), v),
        )[0]
        mapping[key] = best
    return mapping
