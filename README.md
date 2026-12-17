# Hisaab: AI-Powered Business Intelligence Copilot

Upload a messy CSV/Excel sales file (English or Roman-Urdu column names), let
Hisaab work out what each column means, clean it with a full change log, and
see a dashboard and ask questions about it.

FYP, KSBL BS Computer Science 2026–27: Dawar Shariq, Amna Shahzad, Areesha Idrees.
Plan and next steps: [docs/ROADMAP.md](docs/ROADMAP.md) · Design: [docs/DESIGN.md](docs/DESIGN.md).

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

**Copilot AI (for questions beyond the built-in rules).** Totals, best products
and forecasts work without any AI model. Other questions are tried in this order,
skipping a hosted one without a key:

| | Set-up | Speed | Where your data goes |
|---|---|---|---|
| 1. **Groq** (hosted) | Copy `.env.example` to `.env`, add a key from <https://console.groq.com/keys> | About 1 s per answer | The question, column names, product/customer names and three example rows are sent to Groq |
| 2. **OpenRouter** (hosted) | Add a key from <https://openrouter.ai/settings/keys> to `.env` | Depends on the model | The same data is sent to OpenRouter |
| 3. **Ollama** (your computer) | Install [Ollama](https://ollama.com), then `ollama pull llama3.1` | About 17 s per answer on a laptop without a GPU | Nothing leaves the computer |

If one fails (no internet, rate limit, no credit), Hisaab moves to the next by
itself. Set `HISAAB_LLM_PROVIDER` to `groq`, `openrouter` or `ollama` to use only
that one; `ollama` keeps all data on the computer even when keys are set. Restart
the backend after changing `.env`, never commit that file, and set a spending
limit on any account that has credit.

**Copilot accuracy (RQ2)**, from the repository root:

```powershell
python backend/eval/eval_nl2sql.py               # the SQL step only
python backend/eval/eval_nl2sql.py --mode full   # the whole Copilot, rules included
python backend/eval/eval_nl2sql.py --pause 15    # for hosted models with a rate limit
```

The script scores only the first provider in use; set `HISAAB_LLM_PROVIDER` to
choose one. SQL step, 30 questions, 17 Dec 2026 for Groq:

| Model | Correct | Median time |
|---|---|---|
| Groq `openai/gpt-oss-120b` | 30/30 | 0.8 s |
| Ollama `llama3.1` | 29/30 | 16.6 s |

Results so far are in `docs/eval/`. Questions and gold SQL live in `backend/eval/gold_questions.json`.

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
       ─▶ forecasting.py    five models tested against the naive baseline; the best one is used
                            (forecast_chat.py answers "sugar sales next week?" with it)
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
| GET | `/download-cleaned-data?dataset_id=&format=csv\|xlsx` | Cleaned data; the Excel file also has the cleaning log |
| DELETE | `/datasets/{id}` | Delete a dataset |

Your uploads and the database live in `data/uploads/` and `data/hisaab.db`;
both are git-ignored.
