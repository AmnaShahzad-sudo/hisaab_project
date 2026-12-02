import pandas as pd
import pytest

from cleaning import clean_dataset
from ingest import IngestError, read_upload
from parsing import to_date, to_number
from schema_detect import detect_roles, roles_by_name


def roles_for(sample, name):
    df, _ = read_upload(sample(name), name)
    return roles_by_name(detect_roles(df))


def test_to_number_handles_rupees_commas_and_urdu_digits():
    values = pd.Series(["Rs. 1,200", "PKR 3,500/-", "(500)", "۱۲۰۰", "abc", None])
    assert to_number(values).tolist()[:4] == [1200.0, 3500.0, -500.0, 1200.0]
    assert to_number(values).isna().tolist()[4:] == [True, True]


def test_to_date_is_day_first_but_keeps_iso():
    parsed = to_date(pd.Series(["02/12/26", "2026-01-05", "13/12/2026"]))
    assert [d.strftime("%Y-%m-%d") for d in parsed] == [
        "2026-12-02", "2026-01-05", "2026-12-13"
    ]


def test_khata_roman_urdu_headers_and_title_row(sample):
    df, info = read_upload(sample("khata_messy.csv"), "khata_messy.csv")
    assert info["skipped_rows_above_header"] == 1
    assert roles_by_name(detect_roles(df)) == {
        "date": "Tareekh",
        "product": "Cheez",
        "quantity": "Adad",
        "unit_price": "Qeemat",
        "amount": "Raqam",
        "customer": "Party",
    }


def test_excel_english_headers(sample):
    roles = roles_for(sample, "online_store_orders.xlsx")
    assert roles["date"] == "Order Date"
    assert roles["product"] == "SKU Name"
    assert roles["category"] == "Category"
    assert roles["quantity"] == "Qty"
    assert roles["unit_price"] == "Unit Price (PKR)"
    assert roles["customer"] == "Customer"
    assert "Payment" not in roles.values()


def test_amount_only_semicolon_file(sample):
    assert roles_for(sample, "amount_only.csv") == {
        "date": "date", "product": "item", "amount": "total amount",
    }


def test_original_sample_still_works(sample):
    assert roles_for(sample, "test_sales.csv") == {
        "date": "Date", "product": "Product",
        "quantity": "Quantity", "unit_price": "Price",
    }


def test_unknown_names_fall_back_to_values():
    df = pd.DataFrame({
        "A": ["2026-01-01", "2026-01-02", "2026-01-03"],
        "B": ["Pen", "Pencil", "Pen"],
        "C": ["2", "5", "1"],
    })
    roles = roles_by_name(detect_roles(df))
    assert roles["date"] == "A"
    assert roles["product"] == "B"
    assert roles["quantity"] == "C"


def test_name_ignored_when_values_disagree():
    df = pd.DataFrame({"Price": ["cheap", "expensive", "cheap"]})
    assert detect_roles(df)[0]["role"] != "unit_price"


def test_rejects_unsupported_file():
    with pytest.raises(IngestError):
        read_upload(b"hello", "notes.txt")


def test_cleaning_khata(sample):
    df, _ = read_upload(sample("khata_messy.csv"), "khata_messy.csv")
    clean, log, summary = clean_dataset(df, detect_roles(df))

    assert summary["total_rows_removed"] == 1
    assert summary["duplicates_removed"] == 1
    assert summary["rows_after_cleaning"] == 8
    # blanks stay blank instead of becoming 0
    assert summary["missing_by_column"]["Adad"] == 1
    assert clean["Adad"].isna().sum() == 1

    assert set(clean["Cheez"]) == {"Rice 5kg", "Sugar", "Oil 1L", "Tea", "Daal"}
    assert clean["Tareekh"].iloc[0] == "2026-12-02"
    assert clean["Qeemat"].iloc[0] == 1200.0

    rules = {e["rule"] for e in log}
    assert {"removed_total_row", "removed_duplicate", "unified_spelling",
            "parsed_number", "standardized_date", "trimmed_whitespace"} <= rules
    rupee = [e for e in log if e["old_value"] == "Rs. 1,200"][0]
    assert rupee == {"row_number": 1, "column": "Qeemat",
                     "old_value": "Rs. 1,200", "new_value": "1200",
                     "rule": "parsed_number"}
