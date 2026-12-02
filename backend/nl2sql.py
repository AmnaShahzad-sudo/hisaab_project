"""
Natural-language question -> validated SQL -> answer with its evidence.

How it works:
  1. The (filtered) standardized data is copied into a private in-memory
     SQLite database with ONE table, `sales`, using standard column names
     (date, product, customer, quantity, unit_price, revenue, ...). The model
     never sees the real database, other datasets, or other users' data.
  2. The model gets the table description (columns, sample values, date
     range) and writes one SELECT query as JSON.
  3. The query is checked with sqlglot: it must parse, be a single SELECT,
     touch only `sales`, and contain no INSERT/UPDATE/DELETE/DROP/PRAGMA/
     ATTACH. A LIMIT is added if missing.
  4. It runs with the connection set to read-only and a time limit.
  5. If parsing or running fails, the error goes back to the model once
     (self-correction). If it still fails, the caller falls back.
  6. The answer includes the SQL, the result rows and an explanation, so
     the user can check how it was produced (proposal requirement R07).

The model call is `llm.chat_json`; tests replace it with a fake.
"""

import re
import sqlite3
import time

import pandas as pd
import sqlglot
from sqlglot import exp

import llm

TABLE = "sales"
MAX_ROWS = 200
TIME_LIMIT_SECONDS = 3
MAX_ATTEMPTS = 2

COLUMN_INFO = {
    "date": "TEXT, format YYYY-MM-DD",
    "product": "TEXT, product / item name",
    "category": "TEXT, product category",
    "customer": "TEXT, customer / party name",
    "quantity": "REAL, units sold in that row",
    "unit_price": "REAL, price of one unit in Rs.",
    "cost": "REAL, cost price of one unit in Rs.",
    "revenue": "REAL, sales amount of that row in Rs.",
}

RULES = """Rules:
- Write exactly ONE SQLite SELECT query on the table `sales`. Never change data.
- "sales", "revenue", "money", "earned", "spent", "bought for" mean SUM(revenue).
- Use SUM(...) for totals; never return single rows when a total is asked.
- When ranking (most, least, top, best), also return the number used, e.g.
  SELECT customer, SUM(revenue) AS total_sales ... ORDER BY total_sales DESC LIMIT 1
- Give every computed column a clear snake_case alias (total_sales, units, orders).
- Compare text case-insensitively: LOWER(product) = LOWER('sugar').
- Months: strftime('%Y-%m', date) = '2026-12'. Dates the user writes without a
  year are in the data's date range.
- If the question cannot be answered with these columns, use "sql": null and
  say why in "explanation".
Reply only with JSON: {"sql": "...", "explanation": "one short sentence describing what the query calculates"}"""

EXAMPLES = [
    ("Which product made the most money?",
     "SELECT product, SUM(revenue) AS total_sales FROM sales GROUP BY product "
     "ORDER BY total_sales DESC LIMIT 1",
     "Total sales per product, highest first."),
    ("How many units were sold each month?",
     "SELECT strftime('%Y-%m', date) AS month, SUM(quantity) AS units FROM sales "
     "GROUP BY month ORDER BY month",
     "Units sold per month."),
]


class UnsafeQuery(ValueError):
    pass


# ------------------------------------------------------------ data + schema


def build_database(s):
    """Copy the standardized frame into a private read-only SQLite table."""
    f = s.frame
    table = pd.DataFrame(index=f.index)
    for column in COLUMN_INFO:
        if column in f.columns:
            table[column] = f[column]
    if "date" in table.columns:
        table["date"] = table["date"].dt.strftime("%Y-%m-%d")

    # Text columns compare case-insensitively (COLLATE NOCASE), so
    # customer = 'kamran' still matches "Kamran".
    definitions = ", ".join(
        f'"{c}" {"REAL" if COLUMN_INFO[c].startswith("REAL") else "TEXT"}'
        + (" COLLATE NOCASE" if c in ("product", "category", "customer") else "")
        for c in table.columns
    )
    conn = sqlite3.connect(":memory:", check_same_thread=False)
    conn.execute(f"CREATE TABLE {TABLE} ({definitions})")
    table.to_sql(TABLE, conn, index=False, if_exists="append")
    conn.execute("PRAGMA query_only = ON")
    return conn, table


def describe_schema(s, table):
    labels = s.labels
    source = {
        "date": labels.get("date"),
        "product": labels.get("product"),
        "category": labels.get("category"),
        "customer": labels.get("customer"),
        "quantity": labels.get("quantity"),
        "unit_price": labels.get("unit_price"),
        "cost": labels.get("cost"),
        "revenue": s.revenue_formula,
    }

    lines = [f"Table `{TABLE}` ({len(table)} rows, one row per sale line). Columns:"]
    for column in table.columns:
        line = f"- {column}: {COLUMN_INFO[column]}"
        if source.get(column):
            line += f' (from the user\'s column "{source[column]}")'
        if column == "date" and table["date"].notna().any():
            line += f"; data covers {table['date'].min()} to {table['date'].max()}"
        if column in ("product", "category", "customer"):
            values = sorted(table[column].dropna().unique().tolist())
            shown = ", ".join(map(str, values[:30]))
            more = f" and {len(values) - 30} more" if len(values) > 30 else ""
            line += f"; values: {shown}{more}"
        lines.append(line)

    sample = table.head(3).to_dict(orient="records")
    lines.append(f"Example rows: {sample}")
    return "\n".join(lines)


def system_prompt(schema):
    examples = "\n".join(
        f'Q: {q}\nA: {{"sql": "{sql}", "explanation": "{why}"}}'
        for q, sql, why in EXAMPLES
    )
    return f"You turn business questions into SQL.\n\n{schema}\n\n{RULES}\n\nExamples:\n{examples}"


# ------------------------------------------------------------ safety checks


FORBIDDEN = (
    exp.Insert, exp.Update, exp.Delete, exp.Drop, exp.Create, exp.Alter,
    exp.Command, exp.Pragma, exp.Attach, exp.Detach, exp.Transaction,
)


def validate_sql(sql):
    """Return a safe version of `sql` or raise UnsafeQuery / ParseError."""
    statements = [s for s in sqlglot.parse(sql, read="sqlite") if s is not None]
    if len(statements) != 1:
        raise UnsafeQuery("Exactly one SQL statement is allowed.")
    tree = statements[0]

    if not isinstance(tree, exp.Query):
        raise UnsafeQuery("Only SELECT queries are allowed.")
    for node in tree.walk():
        if isinstance(node, FORBIDDEN):
            raise UnsafeQuery(f"{type(node).__name__} is not allowed.")

    cte_names = {cte.alias_or_name.lower() for cte in tree.find_all(exp.CTE)}
    for table in tree.find_all(exp.Table):
        name = table.name.lower()
        if name not in cte_names and name != TABLE:
            raise UnsafeQuery(f"Only the `{TABLE}` table can be used (found `{name}`).")

    if isinstance(tree, exp.Select) and not tree.args.get("limit"):
        tree = tree.limit(MAX_ROWS)
    return tree.sql(dialect="sqlite")


def run_query(conn, sql):
    deadline = time.monotonic() + TIME_LIMIT_SECONDS
    conn.set_progress_handler(lambda: int(time.monotonic() > deadline), 10_000)
    try:
        return pd.read_sql_query(sql, conn)
    except Exception as error:
        if time.monotonic() > deadline:
            raise TimeoutError("The query took too long.") from error
        raise
    finally:
        conn.set_progress_handler(None, 0)


# ------------------------------------------------------------ answers


MONEY_WORDS = re.compile(r"revenue|sales|amount|price|spent|spend|cost|earn|income|money")
COUNT_WORDS = re.compile(r"quantity|units|unit_count|count|qty|orders|number|days")


def is_money(column):
    name = str(column).lower()
    return bool(MONEY_WORDS.search(name)) and not COUNT_WORDS.search(name)


def format_value(value, column):
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return "—"
    if isinstance(value, (int, float)):
        if is_money(column):
            return f"Rs. {value:,.0f}"
        return f"{int(value):,}" if float(value).is_integer() else f"{value:,.2f}"
    return str(value)


def pretty(column):
    text = re.sub(r"[_\s]+", " ", str(column)).strip()
    return text[:1].upper() + text[1:]


def summarize(df):
    if df.empty:
        return "No matching rows found in your data."

    numeric = [c for c in df.columns if pd.api.types.is_numeric_dtype(df[c])]

    def describe_row(row):
        parts = []
        for column in df.columns:
            value = format_value(row[column], column)
            parts.append(f"{pretty(column)}: {value}" if column in numeric else value)
        return " · ".join(parts)

    if len(df) == 1:
        if len(df.columns) == 1:
            column = df.columns[0]
            return f"{pretty(column)}: {format_value(df.iloc[0, 0], column)}"
        return describe_row(df.iloc[0])

    lines = [f"Found {len(df)} rows."]
    for _, row in df.head(5).iterrows():
        lines.append(f"• {describe_row(row)}")
    if len(df) > 5:
        lines.append("See the table for the rest.")
    return "\n".join(lines)


def json_rows(df, limit=50):
    head = df.head(limit).astype(object)
    return head.where(head.notna(), None).values.tolist()


def answer_with_sql(question, s, filter_text=None):
    """
    Returns an answer dict, or None if no valid query could be produced
    (the caller then falls back). Raises llm.ModelUnavailable.
    """
    conn, table = build_database(s)
    try:
        schema = describe_schema(s, table)
        system = system_prompt(schema)
        user = question
        last_error = None

        for attempt in range(1, MAX_ATTEMPTS + 1):
            try:
                reply = llm.chat_json(system, user)
            except ValueError as error:  # not JSON
                last_error = f"Your reply was not valid JSON ({error})."
                user = f"{question}\n\n{last_error} Reply only with the JSON object."
                continue

            sql = reply.get("sql")
            explanation = str(reply.get("explanation") or "").strip()

            if not sql:
                return {
                    "question": question,
                    "answer": "I can't answer that from your data. "
                              + (explanation or "The needed columns are missing."),
                    "calculation": f"No query was run.{_scope(filter_text)}",
                    "source": "sql",
                    "sql": None,
                }

            try:
                safe_sql = validate_sql(sql)
                result = run_query(conn, safe_sql)
            except (sqlglot.errors.ParseError, UnsafeQuery, sqlite3.Error,
                    TimeoutError, pd.errors.DatabaseError) as error:
                last_error = str(error).splitlines()[0][:300]
                user = (
                    f"{question}\n\nYour previous query was:\n{sql}\n"
                    f"It failed with: {last_error}\nWrite a corrected query."
                )
                continue

            return {
                "question": question,
                "answer": summarize(result),
                "calculation": (
                    (explanation + " " if explanation else "")
                    + f"Ran a SQL query on {len(table)} rows of your data"
                    + (f" (attempt {attempt})" if attempt > 1 else "")
                    + f".{_scope(filter_text)}"
                ),
                "source": "sql",
                "sql": safe_sql,
                "columns": [str(c) for c in result.columns],
                "rows": json_rows(result),
                "row_count": int(len(result)),
            }

        return None  # gave up after MAX_ATTEMPTS
    finally:
        conn.close()


def _scope(filter_text):
    return f" Filter: {filter_text}." if filter_text else ""
