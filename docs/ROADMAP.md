# Hisaab — Engineering Roadmap (Dec 2026 → Jun 2027)

How to take the current prototype to the system described in the proposal:
register photo / messy CSV → cleaned data → dynamic dashboards + forecasts → a Copilot whose answers carry their own evidence.

> **Status (2 Dec 2026):** branch `feat/datasets-schema` covers Steps 1–3 (datasets in SQLite, column-role detection with mapping screen, cleaning with change log), part of Step 4 (dashboard driven by roles, monthly/daily grain, category chart) and moves the Copilot onto detected roles. Section 1 below describes the code *before* that change.

---

## 1. Where the code is today

**What works**
- FastAPI backend (`backend/main.py`) with upload, clean, download, summary, analytics, charts, preview, data-quality endpoints.
- React + Chart.js dashboard (`frontend/src/app.js`) that uploads, cleans, shows KPI cards, a data-quality report, a preview table and 3 charts.
- Frontend builds (`npm install && npm start`).
- **New (commit 982017f):** `POST /copilot` — 11 keyword rules (totals, best/worst product, % share, monthly sales, average price) and a fallback to a local LLM (`qwen2.5:0.5b` via Ollama) that sees a summary dict. Frontend now has a Copilot box and a forecast section.

**Issues in the new Copilot commit**
- Frontend calls `GET /forecast`, but **the backend has no `/forecast` endpoint** (only an unused `LinearRegression` import) → forecast section always errors. Probably not committed yet.
- "What percentage of total sales came from Shirt?" hits rule 1 (any "percentage") and returns the **quantity** share — wrong answer. Rule 2 is reachable only with the word "percent".
- "Quantity sold of Shirt" hits rule 4 and returns the overall total, not Shirt's.
- Rules read `data_summary["total_quantity"]` etc. directly → crash (500) when the file has no `Quantity`/`Price` columns.
- Same hard-coded `Date/Product/Quantity/Price` columns as the rest; answers have no trace (which rows, which calculation).
- A 0.5B model will invent numbers; it only sees totals, so filtered questions ("sales of Shirt in January") can't be answered correctly.
- New setup requirements not documented anywhere: `pip install ollama scikit-learn`, install the Ollama app, `ollama pull qwen2.5:0.5b`.

**Why it is not "dynamic" yet** — these are the things to fix first:

| Problem | Where | Effect |
|---|---|---|
| Column names are hard-coded: `Date`, `Product`, `Quantity`, `Price` | `/analytics`, `/charts`, `/clean-data` | Any real file (e.g. `item, qty, rate, amount, tareekh`) shows zeros / empty charts |
| One global `current_file` variable + "latest file in folder" | `get_current_file()` | No users, no history, two people uploading overwrite each other |
| Data lives in CSV files on disk, re-read on every request | all endpoints | Can't run SQL for the Copilot, slow on bigger files, no isolation |
| `/check-data` always reads `data/raw/test_sales.csv` | `main.py` | Ignores uploaded data |
| Cleaning fills missing numbers with `0` | `/clean-data` | Silently distorts totals/averages; no change log (proposal R04 requires one) |
| Errors are returned as HTTP 200 `{"error": ...}` | all | Frontend can't tell success from failure reliably |
| Paths are relative (`data/raw`) | backend | Only works if uvicorn is started from the repo root |
| API URL `http://127.0.0.1:8000` repeated in code; page reloads after upload | `app.js` | Breaks on deployment; clunky UX |
| `import "./App.css"` but file is `app.css` | `app.js` | Works on Windows, **fails on Linux/Docker/cloud** |
| No README, `requirements.txt`, `.env.example`, tests | repo | Teammates can't set up the same environment |

---

## 2. Target architecture

```
frontend (React)                      backend (FastAPI)
 ├─ /login                             ├─ routers/
 ├─ /datasets (upload, list)           │   auth, datasets, dashboard,
 ├─ /datasets/:id/map  (column roles)  │   copilot, forecast, ocr
 ├─ /datasets/:id/clean (change log)   ├─ services/
 ├─ /datasets/:id/dashboard            │   ingest.py        read csv/xlsx, detect header row
 ├─ /copilot  (chat + trace panel)     │   schema_detect.py column-role detection
 └─ /ocr     (photo → review grid)     │   cleaning.py      rules + change log
                                       │   analytics.py     KPIs/charts driven by roles
                                       │   forecasting.py   naive / s-naive / ETS / ARIMA
                                       │   nl2sql.py        prompt → validate → execute → trace
                                       │   ocr.py           preprocess → OCR/VLM → cell confidence
                                       ├─ db.py / models.py (SQLAlchemy)
                                       └─ tests/  +  eval/ (OCR, NL2SQL, forecast benchmarks)

Database (SQLite now → PostgreSQL later)
  users, datasets, column_mappings, cleaning_log, query_log, ocr_jobs
  + one data table per dataset:  ds_<id>   (the actual rows)
```

The single most important idea: **every uploaded dataset becomes a real SQL table plus a "semantic layer" (what each column means).** Dashboards, forecasts and the Copilot all read from that, so none of them ever hard-code column names again.

---

## 3. Making it dynamic — step by step

### Step 1 · Persistence + datasets (replace `current_file`)
- Add SQLAlchemy + SQLite (`hisaab.db`). Tables: `users`, `datasets(id, user_id, name, original_filename, table_name, row_count, created_at, status)`.
- On upload: read with pandas → write rows with `df.to_sql(f"ds_{id}", engine)` → store raw file under `storage/<user_id>/<dataset_id>/`.
- Every endpoint takes a `dataset_id`: `GET /datasets/{id}/preview`, `/datasets/{id}/dashboard`, etc.
- Frontend: a dataset list/switcher instead of "latest file".

### Step 2 · Column-role detection (the core of "dynamic")
Define business **roles**: `date`, `item/product`, `category`, `quantity`, `unit_price`, `amount/total`, `customer/party`, `payment_type`, `cost`.

`schema_detect.py` assigns roles in 3 passes:
1. **Name match** with a synonym list (English + Roman Urdu common in khata): `date|tareekh|day`, `item|product|cheez|maal`, `qty|quantity|pcs|units|adad`, `price|rate|qeemat|unit price`, `amount|total|raqam|bill`, `customer|party|naam`…
2. **Value profiling**: parse-as-date success rate, numeric ratio, cardinality (low-cardinality text → category/product), integers vs decimals, `amount ≈ qty × price` check.
3. **LLM fallback** only for columns still unknown: send column names + 5 sample values (no full data), ask for a role with a confidence.

Then a **mapping screen** in the UI: "We think `rate` = Unit price (92%). Correct?" User confirms → save to `column_mappings`. This doubles as part of your traceability story.

Derived metrics: if `amount` missing but `qty` + `unit_price` exist → `revenue = qty × unit_price`; if only `amount` exists, use it directly.

### Step 3 · Cleaning with a change log (R04)
- Normalize headers, trim whitespace, unify case of product names ("Shirt " / "shirt" → "Shirt").
- Parse dates with `dayfirst=True` (Pakistani format `02/12/2026`), numbers with commas/“Rs.” stripped.
- Duplicates removed; **missing numbers left as NULL and flagged**, not set to 0 (or imputed only where the user chooses).
- Every change written to `cleaning_log(dataset_id, row, column, old_value, new_value, rule)`. Show it in the UI and allow undo per rule.

### Step 4 · Dynamic dashboard (R05)
- Backend returns a list of **chart specs** chosen from available roles, e.g.
  `{type:"line", title:"Revenue over time", x:"date", y:"revenue", agg:"sum", grain:"day|week|month", data:[...]}`.
  - date + revenue → revenue trend (auto grain by span)
  - product + revenue → top 10 / bottom 10 products
  - category → share by category
  - customer → top customers / outstanding balances
  - always: anomaly flags (z-score or IQR on daily revenue)
- Frontend renders specs generically (one `<ChartFromSpec>` component). Add filters (date range, product, category) passed as query params.
- KPI cards also come from the backend list, so a file without `Price` simply shows different cards instead of `0`.
- This directly answers survey Q9 (daily/weekly/monthly sales, best/least sellers, period comparisons).

### Step 5 · NLP Copilot with traceability (R06, R07) — Areesha
Pipeline in `nl2sql.py`:
1. **Context**: table name, columns + roles + 3 sample values each, date range of the data, a few few-shot examples.
2. **Generate SQL** with the LLM (ask for JSON: `{sql, tables, columns, time_range, explanation}`).
3. **Validate** with `sqlglot`: must parse; only a single `SELECT`; only the user's own `ds_<id>` tables; add `LIMIT`; reject `PRAGMA/ATTACH/INSERT/…`.
4. **Execute** on a read-only connection (`sqlite:///file:hisaab.db?mode=ro&uri=true`, later a read-only Postgres role) with a timeout.
5. **Self-correct**: on error, send the error back once or twice.
6. **Confidence**: generate 3 candidate SQLs; agreement of their *results* = confidence (consistency method from Maleki et al. [24]). Below threshold → say "not sure" and show the alternatives.
7. **Answer**: plain-language answer + chart spec + **trace** `{sql, data_slice, time_range, calculation, rows_used, confidence}`; log to `query_log`.
8. **"Why" questions**: a fixed driver decomposition (revenue Δ = volume Δ + price Δ + mix Δ, by period) computed in Python, not by the LLM; the LLM only words the result.

Start the **100-question gold set now** (question, gold SQL, difficulty, type) — it is both your test suite and your RQ2 evidence.

### Step 6 · Forecasting (R08) — Dawar
- Aggregate revenue/quantity per day or week from the semantic layer.
- Models: naive, seasonal-naive, Holt-Winters (ETS), ARIMA (`statsmodels`). Rolling-origin evaluation; report MAPE + MASE vs. baselines; pick the best per series.
- Fewer than 2 seasonal cycles → documented fallback (e.g. naive/mean) and say so in the UI.

### Step 7 · Register OCR + review screen (R02, R03) — Amna
- `ocr.py`: OpenCV deskew → contrast → ruled-line detection → cell crops.
- Run baselines on the same images: Tesseract, PaddleOCR, and a vision-language model (send the photo, ask for a JSON table with per-cell confidence).
- Output a grid `{rows:[[{text, confidence, bbox}]]}`; cells below threshold highlighted in a React review grid (editable). On save → goes through Steps 2–3 like any CSV.
- Build the labelled test set early (photo + ground-truth CSV, split by shop).

### Step 8 · Auth, security, deployment (R11)
- JWT auth (`fastapi-users` or simple `passlib` + `python-jose`), every query filtered by `user_id`.
- Secrets in `.env` (never committed), `.env.example` in repo.
- Docker Compose (backend, frontend, postgres) on a small VM with HTTPS.

---

## 4. Plan — Part 1 (by 20 Dec 2026) and Part 2 (next semester)

### Part 1 · FYP-I — due 20 Dec 2026 (~2.5 weeks)

Goal for the Dec 20 evaluation: **any messy CSV/Excel goes in → columns understood → cleaned with a change log → a dashboard that adapts to the file**, plus working *prototypes* of the two AI parts (OCR and Copilot) on a few examples, and the survey results. That is "half" of the proposal and a solid demo.

| Week | Dawar (data pipeline, dashboard) | Amna (OCR) | Areesha (Copilot, UI) |
|---|---|---|---|
| **2–7 Dec** | Repo hygiene (§5); SQLAlchemy + SQLite; `datasets` table; upload → `ds_<id>` table; endpoints take `dataset_id` | Collect 15–30 register photos (with consent); OpenCV preprocessing notebook (deskew, contrast) | `api.js` base URL, react-router pages, dataset list/switcher; close the survey and export responses. Ask Dawar/Amna to commit the missing `/forecast` endpoint |
| **8–14 Dec** | `schema_detect.py` (synonyms + value profiling) with tests on ~10 messy files; cleaning rules + `cleaning_log` | Run Tesseract + a vision-language model on the photos → CSV; measure accuracy on 5 hand-labelled photos | Fix Copilot rule order + missing-column crashes; add a `trace` field to every rule answer (columns, filter, formula). Then NL2SQL **prototype** behind the rules: question → SQL → `sqlglot` SELECT-only check → read-only execute → answer with SQL shown (try a bigger local model, e.g. qwen2.5 7B/coder, or a cloud API) |
| **15–20 Dec** | Chart-spec dashboard (charts chosen from detected columns) + date-range filter; freeze and bug-fix | Photo-upload page that shows the extracted table (low-confidence cells coloured) | Start gold question set (30 questions + SQL); survey charts for the report; demo script and slides |

**Dec 20 checklist**
- [ ] Upload 5+ different messy files and the dashboard still makes sense (no hard-coded columns)
- [ ] Column-mapping screen and cleaning change log visible in the UI
- [ ] OCR prototype: photo → table on sample registers, with first baseline numbers
- [ ] Copilot: rule answers correct and traced; NL2SQL prototype answers ~10 extra questions with SQL shown
- [ ] Simple forecast endpoint working (linear trend is fine for Part 1; proper baselines in Part 2)
- [ ] Survey analysis (charts for Q4, Q8, Q11–Q13), design doc (architecture, DB schema), README so anyone can run it

Not in Part 1: auth, proper forecasting baselines, deployment, confidence scores, full evaluation.

### Part 2 · FYP-II — next semester (2-week sprints; align dates to the calendar)

| Sprint | Dawar | Amna | Areesha |
|---|---|---|---|
| S1 | Auth (JWT) + per-user isolation | PaddleOCR baseline, ruled-line/cell detection, per-cell confidence | Self-correction loop, query log, trace panel (slice, time range, calculation) |
| S2 | Forecasting: naive, seasonal-naive, ETS, ARIMA, rolling-origin eval | Editable review grid → saved as a dataset (goes through mapping + cleaning) | Consistency-based confidence (3 candidates); decline when low |
| S3 | Forecast UI + fallback for short history; anomaly flags | Label test set, split by shop | "Why" driver breakdown (volume / price / mix); gold set → 100 |
| S4 | Excel export; Docker Compose + PostgreSQL; deploy with HTTPS | OCR eval: cell accuracy, CER, accuracy vs. review rate | NL2SQL eval: execution accuracy by difficulty, ablation without validation, BIRD subset |
| S5–S6 | Pilot with ≥10 users: SUS, with/without-trace study, calibration (ECE, AUROC), response time (median/p95 < 10 s), fixes | | |
| Final weeks | Final report, user manual, demo | | |

Rule of thumb: **every sprint ends with something demo-able to the supervisor and one measured number.**

---

## 5. Do first (repo hygiene, 2–4 Dec)

1. `backend/requirements.txt` (fastapi, uvicorn[standard], pandas, openpyxl, python-multipart, sqlalchemy, sqlglot, python-dotenv, pytest).
2. `README.md` with setup: `python -m venv .venv`, `pip install -r backend/requirements.txt`, `uvicorn backend.main:app --reload`, `cd frontend && npm install && npm start`.
3. Rename `app.css` → `App.css` (or fix the import) so it builds on Linux.
4. Base paths from `Path(__file__).parent`, not the working directory.
5. Move sample CSVs to `data/samples/`; git-ignore `data/raw`, `data/processed`, `storage/`, `*.db`.
6. Use `HTTPException(status_code=400, ...)` for errors.
7. `frontend/src/api.js` with one `API_BASE` constant.
8. Team workflow: protect `main`, one branch per feature (`feat/schema-detect`), PRs reviewed by one teammate, GitHub Projects board with the sprint table above.
9. Make realistic messy test files now (Urdu/Roman Urdu headers, `Rs. 1,200`, `02/12/26`, blank rows, a total row at the bottom, merged header rows) — these drive Step 2/3.

---

## 6. Using the survey

The form (*Hisaab – Business Practices Survey*) maps neatly onto the RQs and priorities:

| Survey question | Use it for |
|---|---|
| Q4 record method, Q5 why handwritten | Evidence for the khata assumption in the problem statement; % using registers justifies the OCR module |
| Q7 time spent, Q8 challenges | Problem-statement numbers ("X% spend > 1 hr/day") |
| Q9 useful information | Which dashboard charts are shown first (Step 4) |
| Q11 / Q12 usefulness | Demand validation for OCR and the Copilot |
| Q13 most valuable features | MoSCoW re-prioritisation — if forecasting ranks low, keep it "Should" |
| Q15 free text | Seed questions for the Copilot gold set |

Fixes before sending more widely: Q2 has an unlabelled **"Option 6"**; add a consent checkbox at the start; consider an Urdu version; add "Would you share a sample register photo / be a pilot user? (contact optional)" to recruit pilot shops — the biggest risk in the proposal is not having enough real data.

Aim for 40–60 responses, export to CSV, and — nice touch — load the survey CSV into Hisaab itself for the demo.

---

## 7. Choices to settle with the supervisor
- **LLM provider**: one cloud API (budget PKR 55k covers it if prompts stay small and results are cached) + an open-source fallback (e.g. a local model via Ollama) for the "API unavailable" risk.
- **Charts**: proposal says Plotly, code uses Chart.js — either is fine; pick one and update the proposal or code.
- **Bundler**: current webpack setup works; Vite is simpler if you want to switch early (it's already on port 5173).
