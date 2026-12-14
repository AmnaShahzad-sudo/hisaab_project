# Hisaab: AI-Powered Business Intelligence Copilot

Upload a messy CSV/Excel sales file (English or Roman-Urdu column names), let
Hisaab work out what each column means, clean it with a full change log, and
see a dashboard and ask questions about it.

FYP, KSBL BS Computer Science 2026–27: Dawar Shariq, Amna Shahzad, Areesha Idrees.
Plan and next steps: [docs/ROADMAP.md](docs/ROADMAP.md).

## Run it

**Backend** (Python 3.11+), from the repository root:

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r backend/requirements.txt
uvicorn backend.main:app --reload
```

API docs: http://127.0.0.1:8000/docs

**Frontend**, in a second terminal:

```powershell
cd frontend
npm install
npm start
```

Opens http://localhost:5173.

**Copilot AI (for questions beyond the built-in rules):** Hisaab uses
[OpenRouter](https://openrouter.ai/) for hosted model requests. Copy
`.env.example` to `.env`, then add your key from
<https://openrouter.ai/settings/keys> to `OPENROUTER_API_KEY`:

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
notepad .env
```

Restart the backend after saving the key. The default model is
`openai/gpt-4o-mini`; change `HISAAB_LLM_MODEL` in `.env` to select another
model available through OpenRouter.

The API key is read by the backend only; never put it in frontend code or
commit `.env`. Requests that need a language model send the question and
relevant dataset context to OpenRouter. Review OpenRouter's privacy terms and
current model pricing, and configure an account spending limit. Built-in
analytics and forecast questions work without a model API key.

**NL-to-SQL accuracy (RQ2)**, needs a valid OpenRouter key, from the repository root:

```powershell
python backend/eval/eval_nl2sql.py
```

Questions and gold SQL live in `backend/eval/gold_questions.json`.

**Tests:**

```powershell
cd backend
python -m pytest
```

## Try it

Upload a file from `data/samples/`:

| File | What it shows |
|---|---|
| `khata_messy.csv` | Title row above the header, Roman-Urdu headers (Tareekh, Cheez, Adad, Qeemat, Raqam), "Rs. 1,200" amounts, day-first dates, a duplicate row, a "Total" row |
| `online_store_orders.xlsx` | Excel, English headers, category and customer columns, 4 months of data (monthly chart) |
| `amount_only.csv` | Semicolon-separated, only a total amount (no quantity/price) |
| `test_sales.csv` | The original simple sample |

## How it works

```
upload ─▶ ingest.py         find the header row, drop blank rows/cols (all values kept as text)
       ─▶ schema_detect.py  guess each column's role from its name + values  ─▶ mapping screen (user confirms)
       ─▶ db.py             datasets table + raw_<id> table in data/hisaab.db (SQLite)
clean  ─▶ cleaning.py       numbers, dates, spelling, totals, duplicates; every change logged ─▶ clean_<id>
use    ─▶ analytics.py      dashboard numbers from roles (never fixed column names)
       ─▶ copilot.py        1) rules: instant, exact answers with "how it was calculated"
       ─▶ nl2sql.py         2) other questions: model writes SQL → sqlglot check (SELECT only,
                               one table) → read-only run → answer + SQL + result rows
```

Roles: `date, product, category, quantity, unit_price, amount, customer, cost`.
Sales = the amount column if there is one, otherwise quantity × unit price.

## Main API endpoints

| Method | Path | Purpose |
|---|---|---|
| POST | `/upload` | Upload a file, returns the dataset with detected roles |
| GET | `/datasets` · `/datasets/{id}` | List / detail |
| PUT | `/datasets/{id}/roles` | Confirm or correct roles: `{"roles": {"Qeemat": "unit_price"}}` |
| POST | `/datasets/{id}/clean` | Clean and log changes |
| GET | `/datasets/{id}/cleaning-log` | Every change cleaning made |
| GET | `/analytics` · `/charts` · `/preview` · `/data-quality` | Dashboard data (`?dataset_id=`, default latest) |
| GET | `/forecast` · `/forecast/export` | Forecast revenue and export the result as Excel |
| POST | `/copilot?question=...&dataset_id=` | Ask a question |
| GET | `/download-cleaned-data?dataset_id=` | Cleaned CSV |
| DELETE | `/datasets/{id}` | Delete a dataset |

Your uploads and the database live in `data/uploads/` and `data/hisaab.db`;
both are git-ignored.
