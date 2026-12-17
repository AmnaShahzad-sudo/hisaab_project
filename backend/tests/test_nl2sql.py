"""
NL-to-SQL tests. The language model is replaced by a fake that returns
prepared replies, so these tests are fast and do not need Ollama.
"""

import pytest

import llm
import nl2sql


@pytest.fixture
def khata(client, sample):
    ds = client.post("/upload", files={"file": ("khata_messy.csv", sample("khata_messy.csv"))}).json()
    client.post(f"/datasets/{ds['id']}/clean")
    return ds["id"]


def fake_model(monkeypatch, *replies):
    """Model that returns `replies` in order and records what it was asked."""
    calls = []

    def chat_json(system, user):
        calls.append({"system": system, "user": user})
        reply = replies[min(len(calls), len(replies)) - 1]
        if isinstance(reply, Exception):
            raise reply
        return reply

    monkeypatch.setattr(llm, "chat_json", chat_json)
    return calls


def ask(client, dataset_id, question, **filters):
    return client.post("/copilot", params={
        "dataset_id": dataset_id, "question": question, **filters,
    }).json()


# ------------------------------------------------------------ validator


@pytest.mark.parametrize("sql", [
    "DROP TABLE sales",
    "DELETE FROM sales",
    "INSERT INTO sales VALUES (1)",
    "UPDATE sales SET revenue = 0",
    "SELECT 1; DROP TABLE sales",
    "PRAGMA table_info(sales)",
    "ATTACH DATABASE 'x.db' AS x",
    "SELECT * FROM datasets",
    "SELECT * FROM sqlite_master",
    "SELECT (SELECT COUNT(*) FROM raw_1)",
])
def test_unsafe_queries_are_blocked(sql):
    with pytest.raises(Exception):
        nl2sql.validate_sql(sql)


def test_safe_query_gets_a_limit():
    assert nl2sql.validate_sql("SELECT product FROM sales") == \
        "SELECT product FROM sales LIMIT 200"
    with_cte = "WITH t AS (SELECT * FROM sales) SELECT COUNT(*) AS n FROM t"
    assert nl2sql.validate_sql(with_cte).startswith("WITH t AS")


def test_number_formatting():
    assert nl2sql.format_value(17160.0, "total_sales") == "Rs. 17,160"
    assert nl2sql.format_value(40.0, "total_units") == "40"
    assert nl2sql.format_value(2.5, "avg_quantity") == "2.50"
    assert nl2sql.pretty("total_sales") == "Total sales"


# ------------------------------------------------------------ pipeline


def test_sql_answer_with_evidence(client, khata, monkeypatch):
    calls = fake_model(monkeypatch, {
        "sql": "SELECT customer, SUM(revenue) AS total_sales FROM sales "
               "WHERE LOWER(product) = 'sugar' AND customer IS NOT NULL "
               "GROUP BY customer ORDER BY total_sales DESC LIMIT 1",
        "explanation": "Sugar sales per customer, highest first.",
    })

    r = ask(client, khata, "Who buys the most sugar from us?")

    assert r["source"] == "sql"
    assert r["answer"] == "Bilal · Total sales: Rs. 5,250"
    assert r["columns"] == ["customer", "total_sales"]
    assert r["rows"] == [["Bilal", 5250.0]]
    assert r["sql"].startswith("SELECT customer")
    assert "Sugar sales per customer" in r["calculation"]
    assert "8 rows" in r["calculation"]

    # the model saw standard column names, real column names and values
    system = calls[0]["system"]
    assert "revenue" in system and '"Raqam"' in system
    assert "Rice 5kg" in system and "2026-12-02 to 2026-12-13" in system


def test_multi_row_answer(client, khata, monkeypatch):
    fake_model(monkeypatch, {
        "sql": "SELECT date, SUM(revenue) AS total_sales FROM sales GROUP BY date ORDER BY date",
        "explanation": "Sales per day.",
    })
    r = ask(client, khata, "Show me sales for each day")
    assert r["row_count"] == 5
    assert r["answer"].startswith("Found 5 rows.")
    assert "2026-12-02 · Total sales: Rs. 19,650" in r["answer"]


def test_self_correction_after_error(client, khata, monkeypatch):
    calls = fake_model(
        monkeypatch,
        {"sql": "SELECT amount FROM sales", "explanation": "wrong column"},
        {"sql": "SELECT COUNT(DISTINCT product) AS products FROM sales",
         "explanation": "Number of different products."},
    )
    r = ask(client, khata, "How many different things do we sell?")
    assert r["answer"] == "Products: 5"
    assert "attempt 2" in r["calculation"]
    assert "no such column: amount" in calls[1]["user"]


def test_unsafe_query_is_never_run(client, khata, monkeypatch):
    fake_model(monkeypatch, {"sql": "DELETE FROM sales", "explanation": "oops"})
    monkeypatch.setattr(llm, "chat_text", lambda prompt: "summary answer")

    r = ask(client, khata, "Delete everything please")
    assert r["source"] == "llm"          # fell back after 2 blocked attempts
    assert r["answer"] == "summary answer"

    # data is untouched
    assert client.get("/analytics", params={"dataset_id": khata}).json()["rows"] == 8


def test_model_says_it_cannot_answer(client, khata, monkeypatch):
    fake_model(monkeypatch, {"sql": None, "explanation": "There is no profit or cost column."})
    r = ask(client, khata, "What is my profit margin?")
    assert r["source"] == "sql"
    assert "There is no profit or cost column." in r["answer"]


def test_filters_limit_what_sql_can_see(client, khata, monkeypatch):
    fake_model(monkeypatch, {"sql": "SELECT COUNT(*) AS rows_seen FROM sales", "explanation": "Row count."})
    r = ask(client, khata, "How many rows are there?", product="Rice 5kg")
    assert r["answer"] == "Rows seen: 2"
    assert "Filter: Cheez = Rice 5kg" in r["calculation"]


def test_text_matching_ignores_case(client, khata, monkeypatch):
    # the model wrote 'kamran' but the data says "Kamran"
    fake_model(monkeypatch, {
        "sql": "SELECT AVG(unit_price) AS avg_unit_price FROM sales WHERE customer = 'kamran'",
        "explanation": "Average unit price of Kamran's purchases.",
    })
    r = ask(client, khata, "What is the average unit price of the products Kamran bought?")
    assert r["answer"] == "Avg unit price: Rs. 280"


def test_model_not_running(client, khata, monkeypatch):
    fake_model(monkeypatch, llm.ModelUnavailable("connection refused"))
    r = ask(client, khata, "Which weekday is busiest?")
    assert r["source"] == "error"
    assert "not available" in r["answer"]


def test_rules_still_answer_first(client, khata, monkeypatch):
    calls = fake_model(monkeypatch, {"sql": "SELECT 1", "explanation": "x"})
    r = ask(client, khata, "What are my total sales?")
    assert r["source"] == "rule" and calls == []


@pytest.mark.parametrize("question", [
    "How much did each customer spend on Clothing, highest first?",
    "Which customer spent the most on Clothing?",
    "Total sales for Clothing",
    "Top customers by number of orders",
    "Clothing sales in September 2026",
])
def test_rules_never_drop_a_condition(client, sample, monkeypatch, question):
    """These need SQL: a shortcut rule would silently ignore part of them."""
    import copilot

    monkeypatch.setattr(copilot.nl2sql, "answer_with_sql",
                        lambda *_a, **_k: {"source": "sql", "answer": "checked"})
    dataset_id = client.post("/upload", files={
        "file": ("shop.xlsx", sample("online_store_orders.xlsx"))}).json()["id"]
    reply = client.post("/copilot", params={
        "dataset_id": dataset_id, "question": question}).json()
    assert reply["source"] == "sql"
