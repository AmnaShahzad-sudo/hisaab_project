"""
Helpers that turn messy text into numbers and dates.

Examples handled:
  "Rs. 1,200"  -> 1200.0       "PKR 3,500/-" -> 3500.0
  "(500)"      -> -500.0       "۱۲۰۰"        -> 1200.0   (Urdu digits)
  "02/12/26"   -> 2026-12-02   (day first, the Pakistani convention)
  "2026-01-05" -> 2026-01-05   (ISO dates are never flipped)
"""

import re
import warnings

import pandas as pd

# Urdu/Persian (۰-۹) and Arabic (٠-٩) digits -> 0-9
_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")

_CURRENCY = re.compile(r"(?i)(rs\.?|pkr|₨|rupees?|/-)")
_DATE_LIKE = re.compile(
    r"(\d{1,4}[-/.]\d{1,2}[-/.]\d{1,4})"
    r"|(?i:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)"
)


def is_blank(value):
    if value is None:
        return True
    try:
        if pd.isna(value):
            return True
    except (TypeError, ValueError):
        return False
    return isinstance(value, str) and value.strip() == ""


def to_number(series):
    """Convert a Series of messy values to floats (NaN where impossible)."""
    if pd.api.types.is_numeric_dtype(series) and not pd.api.types.is_bool_dtype(series):
        return series.astype(float)

    def clean(value):
        if is_blank(value):
            return None
        if isinstance(value, (int, float)):
            return value
        s = str(value).translate(_DIGITS).strip()
        negative = s.startswith("(") and s.endswith(")")
        s = _CURRENCY.sub("", s)
        s = s.replace(",", "").replace(" ", "").strip("()")
        if s.startswith("-"):
            negative, s = True, s[1:]
        if s.endswith(".") or s.endswith("-"):
            s = s[:-1]
        try:
            number = float(s)
        except ValueError:
            return None
        return -number if negative else number

    return pd.to_numeric(series.map(clean), errors="coerce").astype(float)


def to_date(series):
    """Convert a Series of messy dates to datetimes (NaT where impossible)."""
    if pd.api.types.is_datetime64_any_dtype(series):
        return series

    text = series.map(lambda v: None if is_blank(v) else str(v).translate(_DIGITS).strip())

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        # 1) ISO dates first ("2026-01-05", "2026-01-05 00:00:00")
        parsed = pd.to_datetime(text, format="ISO8601", errors="coerce")
        # 2) everything else: day first ("02/12/26" = 2 Dec 2026)
        rest = parsed.isna() & text.notna()
        if rest.any():
            parsed.loc[rest] = pd.to_datetime(
                text[rest], format="mixed", dayfirst=True, errors="coerce"
            )
    return parsed


def date_like_ratio(series):
    """Share of non-blank values that look like and parse as dates."""
    values = series[~series.map(is_blank)]
    if values.empty:
        return 0.0
    if pd.api.types.is_datetime64_any_dtype(values):
        return 1.0
    looks = values.map(
        lambda v: hasattr(v, "year") or bool(_DATE_LIKE.search(str(v)))
    )
    parsed = to_date(values).notna()
    return float((looks & parsed).mean())


def number_ratio(series):
    """Share of non-blank values that parse as numbers."""
    values = series[~series.map(is_blank)]
    if values.empty:
        return 0.0
    return float(to_number(values).notna().mean())
