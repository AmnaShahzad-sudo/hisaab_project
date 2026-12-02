def upload_and_clean(client, sample, name):
    ds = client.post("/upload", files={"file": (name, sample(name))}).json()
    client.post(f"/datasets/{ds['id']}/clean")
    return ds["id"]


def test_filter_options(client, sample):
    dataset_id = upload_and_clean(client, sample, "khata_messy.csv")
    options = client.get("/filters", params={"dataset_id": dataset_id}).json()
    assert options["date_range"] == {"start": "2026-12-02", "end": "2026-12-13"}
    assert options["products"] == ["Daal", "Oil 1L", "Rice 5kg", "Sugar", "Tea"]
    assert options["categories"] == []


def test_date_filter_is_inclusive(client, sample):
    dataset_id = upload_and_clean(client, sample, "khata_messy.csv")
    params = {"dataset_id": dataset_id, "start": "2026-12-02", "end": "2026-12-03"}

    a = client.get("/analytics", params=params).json()
    # 2 Dec: 14400 + 5250, 3 Dec: 1750 + 2760
    assert a["total_sales"] == 24160
    assert a["filter"] == "2026-12-02 to 2026-12-03"
    assert a["date_range"] == {"start": "2026-12-02", "end": "2026-12-03"}

    charts = client.get("/charts", params=params).json()
    assert list(charts["sales_over_time"]) == ["2026-12-02", "2026-12-03"]


def test_comparison_with_previous_period(client, sample):
    dataset_id = upload_and_clean(client, sample, "khata_messy.csv")

    # 4-5 Dec (6000 + 6000) vs the 2 days before: 2-3 Dec (24160)
    a = client.get("/analytics", params={
        "dataset_id": dataset_id, "start": "2026-12-04", "end": "2026-12-05",
    }).json()
    c = a["comparison"]
    assert c["previous_range"] == {"start": "2026-12-02", "end": "2026-12-03"}
    assert c["total_sales"] == {"previous": 24160, "change_pct": -50.3}
    assert c["total_quantity"]["previous"] == 60

    # no date filter, or nothing before the range -> no comparison
    assert client.get("/analytics", params={"dataset_id": dataset_id}).json()[
        "comparison"] is None
    assert client.get("/analytics", params={
        "dataset_id": dataset_id, "start": "2026-12-02", "end": "2026-12-03",
    }).json()["comparison"] is None


def test_product_filter_is_case_insensitive(client, sample):
    dataset_id = upload_and_clean(client, sample, "khata_messy.csv")
    a = client.get("/analytics", params={
        "dataset_id": dataset_id, "product": "rice 5KG",
    }).json()
    assert a["total_sales"] == 20400
    assert a["total_quantity"] == 17


def test_category_filter(client, sample):
    dataset_id = upload_and_clean(client, sample, "online_store_orders.xlsx")
    charts = client.get("/charts", params={
        "dataset_id": dataset_id, "category": "Beauty",
    }).json()
    assert list(charts["sales_by_category"]) == ["Beauty"]
    assert set(charts["sales_by_product"]) == {"Perfume"}


def test_filter_with_no_rows(client, sample):
    dataset_id = upload_and_clean(client, sample, "khata_messy.csv")
    params = {"dataset_id": dataset_id, "start": "2027-01-01"}
    a = client.get("/analytics", params=params).json()
    assert a["rows"] == 0 and a["total_sales"] == 0

    r = client.post("/copilot", params={**params, "question": "total sales"}).json()
    assert "No rows match" in r["answer"]


def test_bad_filters_are_rejected(client, sample):
    dataset_id = upload_and_clean(client, sample, "khata_messy.csv")
    wrong_order = client.get("/analytics", params={
        "dataset_id": dataset_id, "start": "2026-12-10", "end": "2026-12-01",
    })
    assert wrong_order.status_code == 400
    not_a_date = client.get("/analytics", params={
        "dataset_id": dataset_id, "start": "yesterday",
    })
    assert not_a_date.status_code == 422


def test_copilot_answers_inside_filter(client, sample):
    dataset_id = upload_and_clean(client, sample, "khata_messy.csv")
    r = client.post("/copilot", params={
        "dataset_id": dataset_id, "question": "What are my total sales?",
        "start": "2026-12-02", "end": "2026-12-03",
    }).json()
    assert r["answer"] == "Your total sales are Rs. 24,160."
    assert "Filter: 2026-12-02 to 2026-12-03" in r["calculation"]


def test_copilot_customer_questions(client, sample):
    dataset_id = upload_and_clean(client, sample, "khata_messy.csv")

    def ask(question):
        return client.post("/copilot", params={
            "dataset_id": dataset_id, "question": question,
        }).json()

    # Ahmed 14400 + 2760 (+ Tea row with no amount) = 17160
    top = ask("Which customer bought the most?")
    assert top["source"] == "rule"
    assert top["answer"] == "Ahmed bought the most, Rs. 17,160 in total."
    assert "Party" in top["calculation"]

    assert ask("Which party bought the least?")["answer"].startswith("Kamran")
    assert "Bilal (Rs. 11,250)" in ask("List my top customers")["answer"]
