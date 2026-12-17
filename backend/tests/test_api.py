def upload(client, sample, name):
    response = client.post("/upload", files={"file": (name, sample(name))})
    assert response.status_code == 200, response.text
    return response.json()


def test_khata_flow_upload_clean_analytics(client, sample):
    ds = upload(client, sample, "khata_messy.csv")
    dataset_id = ds["id"]
    assert ds["rows"] == 10
    assert {c["name"]: c["role"] for c in ds["columns"]}["Raqam"] == "amount"

    # dashboard works on the raw upload already (total row still included)
    raw = client.get("/analytics", params={"dataset_id": dataset_id}).json()
    assert raw["source"] == "raw"

    cleaned = client.post(f"/datasets/{dataset_id}/clean").json()
    assert cleaned["rows_after_cleaning"] == 8

    a = client.get("/analytics", params={"dataset_id": dataset_id}).json()
    assert a["source"] == "cleaned"
    assert a["sales_formula"] == "Raqam"
    # 14400 + 5250 + 1750 + 2760 + 6000 + 6000 + 3900 (+ Tea row: 300 x blank)
    assert a["total_sales"] == 40060
    assert a["total_quantity"] == 100
    assert a["best_selling_product"] == "Sugar"
    assert a["date_range"] == {"start": "2026-12-02", "end": "2026-12-13"}

    charts = client.get("/charts", params={"dataset_id": dataset_id}).json()
    assert charts["sales_by_product"]["Rice 5kg"] == 20400
    assert charts["sales_over_time_grain"] == "day"

    log = client.get(f"/datasets/{dataset_id}/cleaning-log").json()
    assert log["total"] == cleaned["changes"]
    assert log["entries"][0]["rule_label"]

    csv = client.get("/download-cleaned-data", params={"dataset_id": dataset_id})
    assert csv.status_code == 200
    assert "Rice 5kg" in csv.content.decode("utf-8-sig")


def test_copilot_uses_detected_columns(client, sample):
    ds = upload(client, sample, "khata_messy.csv")
    client.post(f"/datasets/{ds['id']}/clean")

    r = client.post("/copilot", params={
        "question": "What percentage of total sales came from Tea?",
        "dataset_id": ds["id"],
    }).json()
    assert r["source"] == "rule"
    assert "14.98%" in r["answer"]          # 6000 / 40060
    assert "Raqam" in r["calculation"]

    r = client.post("/copilot", params={
        "question": "How many units of sugar did I sell?",
        "dataset_id": ds["id"],
    }).json()
    assert r["answer"] == "You sold 40 units of Sugar."
    assert "Adad" in r["calculation"] and "Cheez" in r["calculation"]


def test_amount_only_file_has_sales_but_no_quantity(client, sample):
    ds = upload(client, sample, "amount_only.csv")
    a = client.get("/analytics", params={"dataset_id": ds["id"]}).json()
    assert a["total_sales"] == 6000
    assert a["total_quantity"] is None
    assert a["average_price"] is None
    assert a["best_selling_product"] == "Burger"
    assert a["best_selling_by"] == "revenue"

    r = client.post("/copilot", params={
        "question": "total quantity", "dataset_id": ds["id"],
    }).json()
    assert "no quantity" in r["answer"]


def test_long_date_range_charts_by_month(client, sample):
    ds = upload(client, sample, "online_store_orders.xlsx")
    charts = client.get("/charts", params={"dataset_id": ds["id"]}).json()
    assert charts["sales_over_time_grain"] == "month"
    assert set(charts["sales_by_category"]) == {"Clothing", "Electronics", "Beauty"}


def test_user_can_correct_roles(client, sample):
    ds = upload(client, sample, "online_store_orders.xlsx")
    client.post(f"/datasets/{ds['id']}/clean")

    r = client.put(f"/datasets/{ds['id']}/roles",
                   json={"roles": {"Payment": "category", "Category": None}})
    assert r.status_code == 200, r.text
    updated = r.json()
    roles = {c["name"]: c["role"] for c in updated["columns"]}
    assert roles["Payment"] == "category" and roles["Category"] is None
    assert updated["roles_confirmed"] is True
    assert updated["is_cleaned"] is False   # must re-clean after a change

    charts = client.get("/charts", params={"dataset_id": ds["id"]}).json()
    assert set(charts["sales_by_category"]) <= {"COD", "Card", "JazzCash"}


def test_roles_validation(client, sample):
    ds = upload(client, sample, "test_sales.csv")
    bad_role = client.put(f"/datasets/{ds['id']}/roles",
                          json={"roles": {"Date": "banana"}})
    assert bad_role.status_code == 400
    repeated = client.put(f"/datasets/{ds['id']}/roles",
                          json={"roles": {"Quantity": "unit_price"}})
    assert repeated.status_code == 400


def test_datasets_are_separate_and_deletable(client, sample):
    a = upload(client, sample, "test_sales.csv")
    b = upload(client, sample, "amount_only.csv")

    ids = [d["id"] for d in client.get("/datasets").json()]
    assert a["id"] in ids and b["id"] in ids

    # no dataset_id -> latest upload
    assert client.get("/analytics").json()["dataset_id"] == b["id"]
    assert client.get("/analytics", params={"dataset_id": a["id"]}).json()[
        "total_sales"] == 28500

    assert client.delete(f"/datasets/{b['id']}").status_code == 200
    assert client.get(f"/datasets/{b['id']}").status_code == 404


def test_errors_use_http_status(client, sample):
    assert client.get("/analytics", params={"dataset_id": 9999}).status_code == 404
    bad = client.post("/upload", files={"file": ("x.txt", b"hello")})
    assert bad.status_code == 400
    ds = upload(client, sample, "test_sales.csv")
    assert client.get("/download-cleaned-data",
                      params={"dataset_id": ds["id"]}).status_code == 400


def test_download_cleaned_data_as_excel_with_log(client):
    import io

    from openpyxl import load_workbook

    body = b"Date,Item,Amount\n2026-01-01, tea ,100\n2026-01-02,=1+1,200\n"
    dataset_id = client.post(
        "/upload", files={"file": ("my sales.csv", body)}
    ).json()["id"]
    params = {"dataset_id": dataset_id, "format": "xlsx"}
    assert client.get("/download-cleaned-data", params=params).status_code == 400
    client.post(f"/datasets/{dataset_id}/clean")

    response = client.get("/download-cleaned-data", params=params)
    assert response.status_code == 200
    assert "cleaned_my_sales.xlsx" in response.headers["content-disposition"]
    book = load_workbook(io.BytesIO(response.content))
    assert book.sheetnames == ["Cleaned data", "Cleaning log"]
    assert book["Cleaned data"].max_row == 3
    assert book["Cleaned data"]["B3"].data_type == "s"  # never a live formula
    assert book["Cleaning log"].max_row > 1
