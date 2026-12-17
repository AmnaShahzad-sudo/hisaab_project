"""
Hisaab API.

Run from the repository root:
    uvicorn backend.main:app --reload
(or from inside backend/:  uvicorn main:app --reload)

Every uploaded file becomes a dataset with an id. All data endpoints take an
optional `dataset_id` query parameter; without it they use the most recently
uploaded dataset, so older frontend code keeps working.
"""

import io
import os
import re
import sys
import threading
from contextlib import asynccontextmanager
from pathlib import Path

# allow "import db" etc. whether started as backend.main or main
sys.path.insert(0, str(Path(__file__).resolve().parent))

from datetime import date
from typing import Dict, Literal, Optional

import pandas as pd
from fastapi import Body, Depends, FastAPI, File, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response

import analytics
import copilot
import db
import forecasting
import llm
from cleaning import RULE_LABELS, clean_dataset
from ingest import IngestError, read_upload
from parsing import is_blank
from schema_detect import ROLE_LABELS, ROLES, detect_roles



@asynccontextmanager
async def lifespan(_app):
    # load slow parts in the background (HISAAB_WARMUP=0 skips this)
    if os.getenv("HISAAB_WARMUP", "1") != "0":
        for job in (forecasting.warm_up, llm.warm_up):
            threading.Thread(target=job, daemon=True).start()
    yield


app = FastAPI(title="Hisaab API", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

db.init()

MAX_UPLOAD_BYTES = 20 * 1024 * 1024


@app.get("/")
def home():
    return {"message": "Hisaab backend is running!"}


# ---------------------------------------------------------------- helpers


def resolve_dataset(dataset_id: Optional[int]):
    if dataset_id is None:
        dataset = db.latest_dataset()
        if dataset is None:
            raise HTTPException(404, "No data has been uploaded yet.")
        return dataset
    dataset = db.get_dataset(dataset_id)
    if dataset is None:
        raise HTTPException(404, f"Dataset {dataset_id} not found.")
    return dataset


def current_frame(dataset):
    """Cleaned rows if cleaning has been run, otherwise the raw upload."""
    if dataset["is_cleaned"]:
        df = db.load_frame(db.clean_table(dataset["id"]))
        if df is not None:
            return df, "cleaned"
    return db.load_frame(db.raw_table(dataset["id"])), "raw"


def dataset_info(dataset):
    return {
        "id": dataset["id"],
        "name": dataset["name"],
        "original_filename": dataset["original_filename"],
        "rows": dataset["row_count"],
        "columns": dataset["columns"],
        "roles_confirmed": dataset["roles_confirmed"],
        "is_cleaned": dataset["is_cleaned"],
        "cleaning_summary": dataset["cleaning_summary"],
        "ingest_info": dataset["ingest_info"],
        "created_at": dataset["created_at"].isoformat()
        if dataset["created_at"] else None,
    }


def json_safe_rows(df, limit):
    head = df.head(limit).astype(object)
    return head.where(~head.map(is_blank), "").to_dict(orient="records")


# ---------------------------------------------------------------- datasets


@app.post("/upload")
async def upload_file(file: UploadFile = File(...)):
    contents = await file.read()
    if len(contents) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, "File is larger than 20 MB.")

    filename = Path(file.filename or "upload.csv").name
    try:
        df, ingest_info = read_upload(contents, filename)
    except IngestError as error:
        raise HTTPException(400, str(error))

    columns = detect_roles(df)

    dataset_id = db.create_dataset(
        name=Path(filename).stem,
        original_filename=filename,
        file_path="",  # set below once we know the id
        row_count=len(df),
        columns=columns,
        ingest_info=ingest_info,
    )

    safe_name = re.sub(r"[^A-Za-z0-9._-]+", "_", filename)
    save_path = db.UPLOAD_DIR / f"{dataset_id}_{safe_name}"
    save_path.write_bytes(contents)
    db.update_dataset(dataset_id, file_path=str(save_path))
    db.save_frame(df, db.raw_table(dataset_id))

    return dataset_info(db.get_dataset(dataset_id))


@app.get("/datasets")
def list_datasets():
    return [
        {
            "id": d["id"],
            "name": d["name"],
            "original_filename": d["original_filename"],
            "rows": d["row_count"],
            "roles_confirmed": d["roles_confirmed"],
            "is_cleaned": d["is_cleaned"],
            "created_at": d["created_at"].isoformat() if d["created_at"] else None,
        }
        for d in db.list_datasets()
    ]


@app.get("/datasets/{dataset_id}")
def get_dataset(dataset_id: int):
    return dataset_info(resolve_dataset(dataset_id))


@app.delete("/datasets/{dataset_id}")
def delete_dataset(dataset_id: int):
    if not db.delete_dataset(dataset_id):
        raise HTTPException(404, f"Dataset {dataset_id} not found.")
    return {"deleted": dataset_id}


@app.get("/roles")
def list_roles():
    """Roles the mapping screen can offer, with friendly labels."""
    return [{"role": r, "label": ROLE_LABELS[r]} for r in ROLES]


@app.put("/datasets/{dataset_id}/roles")
def update_roles(
    dataset_id: int,
    roles: Dict[str, Optional[str]] = Body(
        ..., embed=True,
        examples=[{"Tareekh": "date", "Cheez": "product", "Notes": None}],
    ),
):
    """User confirms or corrects the detected column roles."""
    dataset = resolve_dataset(dataset_id)
    names = {c["name"] for c in dataset["columns"]}

    unknown_cols = set(roles) - names
    if unknown_cols:
        raise HTTPException(400, f"Unknown columns: {sorted(unknown_cols)}")
    bad_roles = {r for r in roles.values() if r is not None and r not in ROLES}
    if bad_roles:
        raise HTTPException(400, f"Unknown roles: {sorted(bad_roles)}")

    columns = []
    for c in dataset["columns"]:
        c = dict(c)
        if c["name"] in roles:
            new_role = roles[c["name"]]
            if new_role != c["role"]:
                c["role"] = new_role
                c["confidence"] = 1.0 if new_role else 0.0
                c["reason"] = "set by user"
            elif "confirmed by user" not in (c["reason"] or ""):
                c["reason"] = f"{c['reason']} (confirmed by user)"
        columns.append(c)

    used = [c["role"] for c in columns if c["role"]]
    duplicates = {r for r in used if used.count(r) > 1}
    if duplicates:
        raise HTTPException(
            400, f"Each role can be used once. Repeated: {sorted(duplicates)}"
        )

    # roles changed, so the old cleaned table may be wrong: clean again
    db.update_dataset(
        dataset_id, columns=columns, roles_confirmed=True,
        is_cleaned=False, cleaning_summary=None,
    )
    db.drop_table(db.clean_table(dataset_id))
    db.replace_cleaning_log(dataset_id, [])
    return dataset_info(db.get_dataset(dataset_id))


# ---------------------------------------------------------------- cleaning


def _run_cleaning(dataset_id):
    dataset = resolve_dataset(dataset_id)
    raw = db.load_frame(db.raw_table(dataset["id"]))
    clean, log, summary = clean_dataset(raw, dataset["columns"])

    db.save_frame(clean, db.clean_table(dataset["id"]))
    db.replace_cleaning_log(dataset["id"], log)
    db.update_dataset(dataset["id"], is_cleaned=True, cleaning_summary=summary)

    return {
        "message": "Data cleaned successfully!",
        "dataset_id": dataset["id"],
        **summary,
        "rule_labels": RULE_LABELS,
    }


@app.post("/datasets/{dataset_id}/clean")
def clean_dataset_endpoint(dataset_id: int):
    return _run_cleaning(dataset_id)


@app.get("/clean-data")
def clean_data(dataset_id: Optional[int] = None):
    """Kept for the existing frontend button; same as POST .../clean."""
    return _run_cleaning(resolve_dataset(dataset_id)["id"])


@app.get("/datasets/{dataset_id}/cleaning-log")
def cleaning_log(
    dataset_id: int,
    limit: int = Query(100, ge=1, le=1000),
    offset: int = Query(0, ge=0),
):
    resolve_dataset(dataset_id)
    total, entries = db.get_cleaning_log(dataset_id, limit, offset)
    for e in entries:
        e["rule_label"] = RULE_LABELS.get(e["rule"], e["rule"])
    return {"total": total, "entries": entries}


XLSX_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _cleaned_workbook(df, log):
    """Excel file: the cleaned rows, plus every change cleaning made."""
    changes = pd.DataFrame(log)
    if not changes.empty:
        changes["rule"] = changes["rule"].map(lambda r: RULE_LABELS.get(r, r))
        changes = changes.drop(columns=["id", "dataset_id"], errors="ignore")
    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        df.to_excel(writer, sheet_name="Cleaned data", index=False)
        changes.to_excel(writer, sheet_name="Cleaning log", index=False)
        for sheet in writer.sheets.values():
            for row in sheet.iter_rows():
                for cell in row:
                    if cell.data_type == "f":  # user text like "=1+1" stays text
                        cell.data_type = "s"
    return buffer.getvalue()


@app.get("/download-cleaned-data")
def download_cleaned_data(
    dataset_id: Optional[int] = None, format: Literal["csv", "xlsx"] = "csv",
):
    dataset = resolve_dataset(dataset_id)
    if not dataset["is_cleaned"]:
        raise HTTPException(400, "Please clean the data first.")
    df = db.load_frame(db.clean_table(dataset["id"]))
    name = re.sub(r"[^A-Za-z0-9._-]+", "_", dataset["name"])
    if format == "xlsx":
        _, log = db.get_cleaning_log(dataset["id"], 100_000, 0)
        return Response(
            content=_cleaned_workbook(df, log),
            media_type=XLSX_TYPE,
            headers={"Content-Disposition": f'attachment; filename="cleaned_{name}.xlsx"'},
        )
    buffer = io.StringIO()
    df.to_csv(buffer, index=False)
    filename = f"cleaned_{name}.csv"
    return Response(
        content=buffer.getvalue().encode("utf-8-sig"),  # BOM: opens in Excel
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# ------------------------------------------------------------ data views


@app.get("/preview")
def preview_data(dataset_id: Optional[int] = None, limit: int = Query(10, le=200)):
    dataset = resolve_dataset(dataset_id)
    df, source = current_frame(dataset)
    return {
        "dataset_id": dataset["id"],
        "source": source,
        "columns": list(df.columns),
        "rows": json_safe_rows(df, limit),
    }


@app.get("/data-quality")
def data_quality(dataset_id: Optional[int] = None):
    dataset = resolve_dataset(dataset_id)
    df, source = current_frame(dataset)
    missing = df.map(is_blank)
    roles = {c["name"]: c["role"] for c in dataset["columns"]}
    return {
        "dataset_id": dataset["id"],
        "source": source,
        "total_rows": int(len(df)),
        "total_columns": int(len(df.columns)),
        "missing_values": int(missing.sum().sum()),
        "duplicate_rows": int(df.duplicated().sum()),
        "missing_by_column": {c: int(v) for c, v in missing.sum().items()},
        "data_types": df.dtypes.astype(str).to_dict(),
        "column_roles": roles,
    }


@app.get("/check-data")
def check_data(dataset_id: Optional[int] = None):
    return data_quality(dataset_id)


@app.get("/summary")
def dataset_summary(dataset_id: Optional[int] = None):
    dataset = resolve_dataset(dataset_id)
    df, source = current_frame(dataset)
    roles = {c["name"]: c["role"] for c in dataset["columns"]}
    return {
        "dataset_id": dataset["id"],
        "source": source,
        "rows": len(df),
        "columns": list(df.columns),
        "summary": {
            col: {
                "role": roles.get(col),
                "data_type": str(df[col].dtype),
                "missing_values": int(df[col].map(is_blank).sum()),
                "unique_values": int(df[col].nunique()),
            }
            for col in df.columns
        },
    }


def _standardized(dataset_id):
    dataset = resolve_dataset(dataset_id)
    df, source = current_frame(dataset)
    return dataset, source, analytics.standardize(df, dataset["columns"])


class Filters:
    """Optional dashboard filters shared by analytics, charts and copilot."""

    def __init__(
        self,
        start: Optional[date] = Query(None, description="First day, YYYY-MM-DD"),
        end: Optional[date] = Query(None, description="Last day (inclusive)"),
        product: Optional[str] = Query(None),
        category: Optional[str] = Query(None),
    ):
        if start and end and start > end:
            raise HTTPException(400, "Start date must be before end date.")
        self.start, self.end = start, end
        self.product, self.category = product, category

    def apply(self, s):
        return analytics.apply_filters(
            s,
            start=self.start.isoformat() if self.start else None,
            end=self.end.isoformat() if self.end else None,
            product=self.product,
            category=self.category,
        )


@app.get("/filters")
def filter_options(dataset_id: Optional[int] = None):
    """Date range, products and categories the filter bar can offer."""
    dataset, source, s = _standardized(dataset_id)
    return {"dataset_id": dataset["id"], **analytics.filter_options(s)}


@app.get("/analytics")
def analytics_endpoint(
    dataset_id: Optional[int] = None, filters: Filters = Depends()
):
    dataset, source, all_rows = _standardized(dataset_id)
    s, applied = filters.apply(all_rows)
    comparison = analytics.compare_previous(
        all_rows,
        start=filters.start.isoformat() if filters.start else None,
        end=filters.end.isoformat() if filters.end else None,
        product=filters.product,
        category=filters.category,
    )
    return {
        "dataset_id": dataset["id"],
        "source": source,
        "filter": applied,
        "comparison": comparison,
        **analytics.overview(s),
    }


@app.get("/charts")
def chart_data(dataset_id: Optional[int] = None, filters: Filters = Depends()):
    dataset, source, s = _standardized(dataset_id)
    s, applied = filters.apply(s)
    return {
        "dataset_id": dataset["id"],
        "source": source,
        "filter": applied,
        **analytics.charts(s),
    }


def _forecast_result(dataset_id, filters, grain, horizon, model):
    dataset, source, s = _standardized(dataset_id)
    filtered, applied = filters.apply(s)
    data_end = None  # last day the data covers, before any product filter
    if s.has("date") and s.frame["date"].notna().any():
        data_end = s.frame["date"].max()
        if filters.end:
            data_end = min(data_end, pd.Timestamp(filters.end))
    try:
        result = forecasting.forecast(
            filtered, dataset["id"], source, grain, horizon, model, applied,
            data_end=data_end,
        )
    except ValueError as error:
        raise HTTPException(400, str(error))
    return dataset, result


@app.get("/forecast")
def forecast_endpoint(
    dataset_id: Optional[int] = None,
    grain: str = Query("day"),
    horizon: int = Query(7, ge=1, le=30),
    model: str = Query("best"),
    filters: Filters = Depends(),
):
    _, result = _forecast_result(dataset_id, filters, grain, horizon, model)
    return result


@app.get("/forecast/export")
def export_forecast(
    dataset_id: Optional[int] = None,
    grain: str = Query("day"),
    horizon: int = Query(7, ge=1, le=30),
    model: str = Query("best"),
    filters: Filters = Depends(),
):
    dataset, result = _forecast_result(dataset_id, filters, grain, horizon, model)
    name = re.sub(r"[^A-Za-z0-9._-]+", "_", dataset["name"])
    filename = f"forecast_{name}_{grain}.xlsx"
    return Response(
        content=forecasting.export_xlsx(result),
        media_type=XLSX_TYPE,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.post("/copilot")
def copilot_endpoint(
    question: str,
    dataset_id: Optional[int] = None,
    filters: Filters = Depends(),
):
    dataset, source, s = _standardized(dataset_id)
    s, applied = filters.apply(s)
    result = copilot.answer(question, s, applied)
    result["dataset_id"] = dataset["id"]
    result["data_source"] = source
    result["filter"] = applied
    return result
