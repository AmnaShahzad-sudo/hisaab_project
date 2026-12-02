"""
Database layer for Hisaab.

Every uploaded file becomes a "dataset":
  - one row in the `datasets` table (name, file, detected column roles, ...)
  - a `raw_<id>` table with the rows exactly as uploaded (as text)
  - a `clean_<id>` table once the user runs cleaning
  - rows in `cleaning_log` describing every change cleaning made

SQLite is used for the prototype (file: data/hisaab.db). Because everything
goes through SQLAlchemy, switching to PostgreSQL later only means changing
the connection URL.
"""

import os
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
from sqlalchemy import (
    JSON,
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    create_engine,
    delete,
    func,
    insert,
    inspect,
    select,
    text,
    update,
)

BASE_DIR = Path(__file__).resolve().parent.parent

metadata = MetaData()

datasets = Table(
    "datasets",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("name", String, nullable=False),
    Column("original_filename", String, nullable=False),
    Column("file_path", String, nullable=False),
    Column("row_count", Integer, nullable=False),
    # list of {name, role, confidence, reason, samples}
    Column("columns", JSON, nullable=False),
    Column("roles_confirmed", Boolean, nullable=False, default=False),
    Column("is_cleaned", Boolean, nullable=False, default=False),
    Column("cleaning_summary", JSON),
    Column("ingest_info", JSON),
    Column("created_at", DateTime, nullable=False),
)

cleaning_log = Table(
    "cleaning_log",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("dataset_id", Integer, ForeignKey("datasets.id"), index=True),
    Column("row_number", Integer),
    Column("column_name", String),
    Column("old_value", Text),
    Column("new_value", Text),
    Column("rule", String, nullable=False),
)

_engine = None
DATA_DIR = None
UPLOAD_DIR = None


def init(data_dir=None):
    """Create folders, the SQLite database and tables (safe to call twice)."""
    global _engine, DATA_DIR, UPLOAD_DIR

    DATA_DIR = Path(
        data_dir or os.getenv("HISAAB_DATA_DIR") or BASE_DIR / "data"
    )
    UPLOAD_DIR = DATA_DIR / "uploads"
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

    _engine = create_engine(f"sqlite:///{DATA_DIR / 'hisaab.db'}")
    metadata.create_all(_engine)
    return _engine


def engine():
    if _engine is None:
        init()
    return _engine


def raw_table(dataset_id):
    return f"raw_{int(dataset_id)}"


def clean_table(dataset_id):
    return f"clean_{int(dataset_id)}"


# ---------------------------------------------------------------- datasets


def create_dataset(name, original_filename, file_path, row_count,
                   columns, ingest_info):
    with engine().begin() as conn:
        result = conn.execute(
            insert(datasets).values(
                name=name,
                original_filename=original_filename,
                file_path=str(file_path),
                row_count=row_count,
                columns=columns,
                roles_confirmed=False,
                is_cleaned=False,
                ingest_info=ingest_info,
                created_at=datetime.now(timezone.utc),
            )
        )
        return result.inserted_primary_key[0]


def update_dataset(dataset_id, **values):
    with engine().begin() as conn:
        conn.execute(
            update(datasets)
            .where(datasets.c.id == dataset_id)
            .values(**values)
        )


def get_dataset(dataset_id):
    with engine().connect() as conn:
        row = conn.execute(
            select(datasets).where(datasets.c.id == dataset_id)
        ).mappings().first()
    return dict(row) if row else None


def latest_dataset():
    with engine().connect() as conn:
        row = conn.execute(
            select(datasets).order_by(datasets.c.id.desc()).limit(1)
        ).mappings().first()
    return dict(row) if row else None


def list_datasets():
    with engine().connect() as conn:
        rows = conn.execute(
            select(datasets).order_by(datasets.c.id.desc())
        ).mappings().all()
    return [dict(r) for r in rows]


def delete_dataset(dataset_id):
    dataset = get_dataset(dataset_id)
    if dataset is None:
        return False

    with engine().begin() as conn:
        conn.execute(
            delete(cleaning_log).where(cleaning_log.c.dataset_id == dataset_id)
        )
        conn.execute(delete(datasets).where(datasets.c.id == dataset_id))
        conn.execute(text(f'DROP TABLE IF EXISTS "{raw_table(dataset_id)}"'))
        conn.execute(text(f'DROP TABLE IF EXISTS "{clean_table(dataset_id)}"'))

    path = Path(dataset["file_path"])
    if path.exists():
        path.unlink()
    return True


# ------------------------------------------------------------- data tables


def save_frame(df, table_name):
    df.to_sql(table_name, engine(), if_exists="replace", index=False)


def load_frame(table_name):
    if not inspect(engine()).has_table(table_name):
        return None
    return pd.read_sql_query(f'SELECT * FROM "{table_name}"', engine())


def drop_table(table_name):
    with engine().begin() as conn:
        conn.execute(text(f'DROP TABLE IF EXISTS "{table_name}"'))


# ------------------------------------------------------------ cleaning log


def replace_cleaning_log(dataset_id, entries):
    with engine().begin() as conn:
        conn.execute(
            delete(cleaning_log).where(cleaning_log.c.dataset_id == dataset_id)
        )
        if entries:
            conn.execute(
                insert(cleaning_log),
                [
                    {
                        "dataset_id": dataset_id,
                        "row_number": e.get("row_number"),
                        "column_name": e.get("column"),
                        "old_value": _to_text(e.get("old_value")),
                        "new_value": _to_text(e.get("new_value")),
                        "rule": e["rule"],
                    }
                    for e in entries
                ],
            )


def get_cleaning_log(dataset_id, limit=100, offset=0):
    with engine().connect() as conn:
        total = conn.execute(
            select(func.count())
            .select_from(cleaning_log)
            .where(cleaning_log.c.dataset_id == dataset_id)
        ).scalar_one()
        rows = conn.execute(
            select(cleaning_log)
            .where(cleaning_log.c.dataset_id == dataset_id)
            .order_by(cleaning_log.c.id)
            .limit(limit)
            .offset(offset)
        ).mappings().all()

    return total, [
        {
            "row_number": r["row_number"],
            "column": r["column_name"],
            "old_value": r["old_value"],
            "new_value": r["new_value"],
            "rule": r["rule"],
        }
        for r in rows
    ]


def _to_text(value):
    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    return str(value)
