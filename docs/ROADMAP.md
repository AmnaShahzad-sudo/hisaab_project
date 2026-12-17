# Hisaab — Engineering Roadmap (Dec 2026 → Jun 2027)

How to take the prototype to the system described in the proposal:
register photo / messy CSV → cleaned data → dynamic dashboards + forecasts → a Copilot whose answers carry their own evidence.

---

## 0. Progress — updated 5 Dec 2026

**Part 1 (due 20 Dec): about two-thirds done.** The data pipeline, dashboard, Copilot and forecasts are built. Still open: the OCR prototype, survey charts and the demo rehearsal. Status on 17 Dec, **3 days left.**

### Proposal requirements

| ID | Requirement | Status | Where |
|---|---|---|---|
| R01 | Upload CSV/Excel with automatic schema detection | ✅ Done | `ingest.py`, `schema_detect.py`, Data page |
| R02 | Register photo → editable grid | ⏳ Not started (Part 1 prototype due) | Amna |
| R03 | OCR review screen, low-confidence cells flagged | ⏳ Not started (simple version in Part 1) | Amna |
| R04 | Cleaning + change log | ✅ Done | `cleaning.py`, Data → Cleaning tab |
| R05 | Automatic dashboards | ✅ Done (anomaly flags still open) | Dashboard page |
| R06 | Plain-language questions via a validated query | ✅ Done (no "recommendation" or chart in answers yet) | `copilot.py`, `nl2sql.py` |
| R07 | Trace: data slice, time range, calculation, confidence | 🟡 Partly: calculation, SQL, rows, filter shown; **confidence score missing** | Chat "How was this calculated?" |
| R08 | Forecasts vs naïve baseline | ✅ Done for Part 1: daily/weekly/monthly, per product or category, five models tested against naïve, chat answers, Excel export; ARIMA and a larger benchmark still open | `backend/forecasting.py`, Forecast page |
| R09 | Export cleaned data | ✅ Done: Excel (with the cleaning log) and CSV | Data page |
| R10 | Answers in ~10 s | 🟡 Rules instant; SQL answers 10–20 s on a laptop CPU (see §7) | `llm.py` |
| R11 | Auth + per-user isolation | ⏳ Part 2 | — |
| R12 | Usable without training (SUS ≥ 70) | ⏳ Part 2 pilot | — |
| R13 | SQL database connector | Could — only if time permits | — |

### Evaluation targets

| Target | Now |
|---|---|
| NL-to-SQL execution accuracy ≥ 80% on 100+ questions | **30/30** with Groq (gpt-oss-120b, SQL step) and **29/30 (97%)** with local llama3.1 (SQL step alone and whole Copilot) on 30 questions over 3 sample files, see `docs/eval/`; 100 questions in Part 2 |
| OCR cell accuracy ≥ 90% | not measured yet |
| Forecast beats naïve / seasonal-naïve | Daily sales in `online_store_orders.xlsx`, 14 test days: average error Rs. 3,353 (exponential smoothing) vs Rs. 4,421 naïve and Rs. 4,164 seasonal-naïve. On the two small sample files naïve is not beaten. Larger data needed |
| Response time < 10 s | rules instant; median 15.7 s over the 30 questions with llama3.1 on a laptop CPU, so this target is not met locally |
| SUS ≥ 70 with 10+ users | Part 2 |

### Done so far (merged into `main`)

| PR | What |
|---|---|
| #1 | Copilot rule fixes (wrong % answers, crashes on missing columns), answers show their calculation |
| #2 | Datasets in SQLite, column-role detection (English + Roman Urdu), mapping screen, messy-file reading, cleaning with change log, README, samples, tests |
| #3 | Date/product/category filters, floating chat window, customer questions |
| #4 | Redesign: sidebar app (Dashboard, Data, Ask Hisaab), KPI cards with change vs previous period, drag-and-drop upload |
| #5 | Copilot → validated SQL (sqlglot, read-only, private table, self-correction), results table + SQL in chat, gold question set + accuracy script |

79 automated tests, all passing (`cd backend; python -m pytest`).

### Next: 5 → 20 Dec

| When | Dawar | Amna | Areesha |
|---|---|---|---|
| **5–10 Dec** | ✅ `/forecast`: daily/weekly/monthly revenue, naïve + moving-average/linear models, rolling validation | Collect 15–30 register photos (with consent); hand-type 5 of them into CSV as ground truth; try Tesseract + a local vision model (e.g. `ollama pull llama3.2-vision`) | Grow gold set to 30 questions over 2–3 sample files; README screenshots; start design doc (architecture diagram, DB schema) |
| **11–15 Dec** | ✅ Forecast page, history + forecast chart, chat forecast answers, honest baseline comparison, Excel export; benchmark and seasonal models remain open | `POST /ocr` → grid `{rows: [[{text, confidence}]]}`; "Scan register" page showing the grid with low-confidence cells coloured; "Save as dataset" sends it through upload → mapping → cleaning | Survey analysis charts (Q4, Q8, Q11–Q13) for the report; optional: confidence score = agreement of 3 generated queries |
| **16–17 Dec** | Feature freeze, bug fixes, merge everything | OCR accuracy on the 5 labelled photos (cell exact match, CER) | Run eval on 30 questions; numbers into the report |
| **18–19 Dec** | **All:** slides, demo script, rehearsal on one laptop with Ollama warmed up, backup screen recording | | |
| **20 Dec** | **Evaluation** | | |

**Dec 20 checklist**
- [x] Upload 5+ different messy files and the dashboard still makes sense (no hard-coded columns)
- [x] Column-mapping screen and cleaning change log visible in the UI
- [x] Copilot: rule answers correct and traced; NL2SQL answers extra questions with SQL shown
- [x] README so anyone can run it
- [x] Initial forecast working, with error vs naïve shown (benchmark target still open)
- [ ] OCR prototype: photo → table on sample registers, with first accuracy numbers
- [x] Gold question set at 30, accuracy reported
- [x] Design doc (`docs/DESIGN.md`) and interim slides (`docs/presentation/`)
- [ ] Survey analysis charts, demo script

**Demo tips:** start the backend 2–3 minutes early (it warms up the AI model); keep Ollama running; free port 8000; have the sample files from `data/samples/` ready; record a backup video of the full flow in case the laptop is slow on the day.

---

## 1. Starting point (2 Dec 2026, before PRs #1–#5)

For the report's "before/after": the first prototype hard-coded `Date/Product/Quantity/Price`, kept one global "current file" on disk, filled missing values with 0 and had no change log, returned errors as HTTP 200, had a keyword chatbot with wrong percentage answers and crashes on missing columns, a `/forecast` call with no backend endpoint, and no README, requirements or tests. All of these are fixed.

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

### Step 1 · Persistence + datasets — ✅ done (PR #2)
- Add SQLAlchemy + SQLite (`hisaab.db`). Tables: `users`, `datasets(id, user_id, name, original_filename, table_name, row_count, created_at, status)`.
- On upload: read with pandas → write rows with `df.to_sql(f"ds_{id}", engine)` → store raw file under `storage/<user_id>/<dataset_id>/`.
- Every endpoint takes a `dataset_id`: `GET /datasets/{id}/preview`, `/datasets/{id}/dashboard`, etc.
- Frontend: a dataset list/switcher instead of "latest file".

### Step 2 · Column-role detection — ✅ done (PR #2; LLM fallback for unknown columns not needed so far)
Define business **roles**: `date`, `item/product`, `category`, `quantity`, `unit_price`, `amount/total`, `customer/party`, `payment_type`, `cost`.

`schema_detect.py` assigns roles in 3 passes:
1. **Name match** with a synonym list (English + Roman Urdu common in khata): `date|tareekh|day`, `item|product|cheez|maal`, `qty|quantity|pcs|units|adad`, `price|rate|qeemat|unit price`, `amount|total|raqam|bill`, `customer|party|naam`…
2. **Value profiling**: parse-as-date success rate, numeric ratio, cardinality (low-cardinality text → category/product), integers vs decimals, `amount ≈ qty × price` check.
3. **LLM fallback** only for columns still unknown: send column names + 5 sample values (no full data), ask for a role with a confidence.

Then a **mapping screen** in the UI: "We think `rate` = Unit price (92%). Correct?" User confirms → save to `column_mappings`. This doubles as part of your traceability story.

Derived metrics: if `amount` missing but `qty` + `unit_price` exist → `revenue = qty × unit_price`; if only `amount` exists, use it directly.

### Step 3 · Cleaning with a change log (R04) — ✅ done (PR #2; per-rule undo not built)
- Normalize headers, trim whitespace, unify case of product names ("Shirt " / "shirt" → "Shirt").
- Parse dates with `dayfirst=True` (Pakistani format `02/12/2026`), numbers with commas/“Rs.” stripped.
- Duplicates removed; **missing numbers left as NULL and flagged**, not set to 0 (or imputed only where the user chooses).
- Every change written to `cleaning_log(dataset_id, row, column, old_value, new_value, rule)`. Show it in the UI and allow undo per rule.

### Step 4 · Dynamic dashboard (R05) — ✅ done (PRs #2–#4; anomaly flags open)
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

### Step 5 · NLP Copilot with traceability (R06, R07) — Areesha — ✅ steps 1–5 done (PR #5); confidence, query log and "why" breakdown open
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

### Step 6 · Forecasting (R08) — initial prototype delivered; benchmark and advanced models open
- Revenue is aggregated per day, week, or month from the standardized semantic layer; filters are shared with the dashboard.
- Implemented: naive, seasonal-naive, moving-average, linear-trend and exponential-smoothing (Holt-Winters) forecasts; rolling one-step evaluation reports MAE, MAPE, and MASE against the naive baseline; insufficient history falls back to naive and is called out in the UI.
- Forecast page includes history + forecast, model selection, and Excel export. Forecast-related chat questions are answered from this calculation without requiring Ollama.
- Remaining: ARIMA (`statsmodels`) and a benchmark showing whether a model beats the baseline across suitable datasets.

### Step 7 · Register OCR + review screen (R02, R03) — Amna — ⏳ next
- `ocr.py`: OpenCV deskew → contrast → ruled-line detection → cell crops.
- Run baselines on the same images: Tesseract, PaddleOCR, and a vision-language model (send the photo, ask for a JSON table with per-cell confidence).
- Output a grid `{rows:[[{text, confidence, bbox}]]}`; cells below threshold highlighted in a React review grid (editable). On save → goes through Steps 2–3 like any CSV.
- Build the labelled test set early (photo + ground-truth CSV, split by shop).

### Step 8 · Auth, security, deployment (R11) — Part 2
- JWT auth (`fastapi-users` or simple `passlib` + `python-jose`), every query filtered by `user_id`.
- Secrets in `.env` (never committed), `.env.example` in repo.
- Docker Compose (backend, frontend, postgres) on a small VM with HTTPS.

---

## 4. Plan — Part 1 (by 20 Dec 2026) and Part 2 (next semester)

Part 1 status and the plan to 20 Dec are in **§0** at the top.

### Part 2 · FYP-II — next semester (2-week sprints; align dates to the calendar)

| Sprint | Dawar | Amna | Areesha |
|---|---|---|---|
| S1 | Auth (JWT) + per-user isolation | PaddleOCR baseline, ruled-line/cell detection, per-cell confidence | Query log; confidence score (agreement of 3 generated queries), decline when low |
| S2 | Forecasting: naive, seasonal-naive, ETS, ARIMA, rolling-origin eval | Editable review grid → saved as a dataset (goes through mapping + cleaning) | "Why did sales drop?" driver breakdown (volume / price / mix); short recommendation + chart in answers |
| S3 | Forecast UI + fallback for short history; anomaly flags | Label test set, split by shop | Gold set → 100 (some written by pilot shop owners); faster model decision (§7) |
| S4 | Excel export; Docker Compose + PostgreSQL; deploy with HTTPS | OCR eval: cell accuracy, CER, accuracy vs. review rate | NL2SQL eval: execution accuracy by difficulty, ablation without validation, BIRD subset |
| S5–S6 | Pilot with ≥10 users: SUS, with/without-trace study, calibration (ECE, AUROC), response time (median/p95 < 10 s), fixes | | |
| Final weeks | Final report, user manual, demo | | |

Rule of thumb: **every sprint ends with something demo-able to the supervisor and one measured number.**

---

## 5. Repo hygiene — ✅ done (2 Dec)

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
- **LLM provider (affects R10, < 10 s answers)**: the local `llama3.1` on a laptop CPU gives correct SQL (12/12) but takes 10–20 s. Options: (a) a cloud API, ~1–3 s, fits the PKR 55k budget if prompts stay small; (b) a smaller local coder model (e.g. `qwen2.5-coder:3b`), faster but re-measure accuracy; (c) a GPU machine for the demo. `backend/llm.py` is the only file to change. Keep Ollama as the offline fallback either way.
- **Charts**: proposal says Plotly, code uses Chart.js — either is fine; pick one and update the proposal or code.
- **Bundler**: current webpack setup works; Vite is simpler if you want to switch early (it's already on port 5173).
