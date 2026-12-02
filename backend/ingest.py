"""
Read an uploaded CSV/Excel file into a DataFrame, even when it is messy:
  - title rows above the real header ("Ali General Store - December")
  - blank rows / blank columns
  - different delimiters (, ; tab) and encodings
  - empty or repeated header names

All values are kept as text here. Converting them to numbers and dates is the
job of cleaning, so the raw table always shows what the user actually uploaded.
"""

import csv
import io
import re

import pandas as pd

from parsing import date_like_ratio, is_blank, number_ratio
from schema_detect import header_keyword_score

SUPPORTED = (".csv", ".xlsx", ".xls")


class IngestError(ValueError):
    pass


def read_upload(contents, filename):
    name = filename.lower()

    if name.endswith(".csv"):
        grid = _read_csv_grid(contents)
    elif name.endswith((".xlsx", ".xls")):
        try:
            grid = pd.read_excel(io.BytesIO(contents), header=None, dtype=object)
        except Exception as error:
            raise IngestError(f"Could not read the Excel file: {error}")
    else:
        raise IngestError("Only CSV and Excel (.xlsx) files are allowed.")

    return _grid_to_frame(grid)


def _read_csv_grid(contents):
    text = None
    for encoding in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            text = contents.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    if text is None or not text.strip():
        raise IngestError("The file is empty.")

    try:
        dialect = csv.Sniffer().sniff(text[:5000], delimiters=",;\t|")
        delimiter = dialect.delimiter
    except csv.Error:
        delimiter = ","

    rows = list(csv.reader(io.StringIO(text), delimiter=delimiter))
    width = max((len(r) for r in rows), default=0)
    if width == 0:
        raise IngestError("The file is empty.")

    # pad short rows (e.g. a one-cell title row) so every row has `width` cells
    rows = [r + [""] * (width - len(r)) for r in rows]
    return pd.DataFrame(rows, dtype=object)


def _grid_to_frame(grid):
    blank = grid.map(is_blank)

    # drop completely empty rows and columns
    grid = grid.loc[~blank.all(axis=1), ~blank.all(axis=0)]
    if grid.empty:
        raise IngestError("The file has no data.")
    grid = grid.reset_index(drop=True)
    grid.columns = range(grid.shape[1])

    header_row = _find_header_row(grid)
    header = [_clean_header(v, i) for i, v in enumerate(grid.iloc[header_row])]
    header = _dedupe(header)

    df = grid.iloc[header_row + 1:].copy()
    df.columns = header
    df = df.reset_index(drop=True)

    # keep everything as text (datetimes from Excel become ISO strings)
    df = df.map(_cell_to_text)

    if df.empty:
        raise IngestError("Found a header row but no data rows under it.")

    info = {
        "header_row": int(header_row) + 1,
        "skipped_rows_above_header": int(header_row),
    }
    return df, info


def _find_header_row(grid, look_at=15):
    """Pick the row that looks most like column names."""
    width = grid.shape[1]
    best_row, best_score = 0, float("-inf")

    for i in range(min(look_at, len(grid))):
        row = grid.iloc[i]
        filled = [v for v in row if not is_blank(v)]
        if len(filled) < max(2, 0.5 * width):
            continue

        cells = pd.Series(filled, dtype=object)
        text_cells = sum(
            1 for v in filled
            if isinstance(v, str)
            and number_ratio(pd.Series([v])) == 0
            and date_like_ratio(pd.Series([v])) == 0
        )
        score = (
            text_cells
            + 2 * header_keyword_score(cells)
            - 2 * (len(filled) - text_cells)
            + 0.5 * len(filled) / width
        )
        if score > best_score:
            best_row, best_score = i, score

    return best_row


def _clean_header(value, index):
    if is_blank(value):
        return f"Column {index + 1}"
    text = re.sub(r"\s+", " ", str(value)).strip()
    return text


def _dedupe(names):
    seen = {}
    result = []
    for name in names:
        if name in seen:
            seen[name] += 1
            result.append(f"{name}_{seen[name]}")
        else:
            seen[name] = 1
            result.append(name)
    return result


def _cell_to_text(value):
    if is_blank(value):
        return None
    if hasattr(value, "strftime"):
        if getattr(value, "hour", 0) or getattr(value, "minute", 0):
            return value.strftime("%Y-%m-%d %H:%M")
        return value.strftime("%Y-%m-%d")
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)
