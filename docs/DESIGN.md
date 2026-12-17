# Hisaab design (as built, 17 Dec 2026)

Dashed boxes are planned and not built yet.

## Architecture

```mermaid
flowchart TB
  UI["Web app: React + Chart.js<br/>Dashboard, Data, Forecast, Ask Hisaab"] --> API["FastAPI (main.py)"]
  PHOTO["Register photo, OCR and review screen"]:::planned -.-> INGEST
  API --> INGEST["Read file and guess column roles<br/>ingest.py, schema_detect.py"]
  INGEST --> CLEAN["Clean and log every change<br/>cleaning.py"]
  CLEAN --> DB[("SQLite<br/>data/hisaab.db")]
  DB --> STD["Standard columns<br/>analytics.standardize"]
  STD --> DASH["Dashboard numbers<br/>analytics.py"]
  STD --> FC["Forecasts<br/>forecasting.py"]
  STD --> COP["Copilot<br/>copilot.py"]
  classDef planned stroke-dasharray: 5 5
```

Everything after `standardize` uses roles (date, product, quantity, ...), never
the names in the file. That is why English and Roman-Urdu files both work.

## How a question is answered

```mermaid
flowchart TB
  Q[Question] --> F{About the future?}
  F -- yes --> FC["Forecast for the named product, category or total"]
  F -- no --> R{Simple total or top item,<br/>with no extra condition?}
  R -- yes --> RULE[Exact rule]
  R -- no --> SQL[Model writes one SQL query]
  SQL --> V{"Check: one SELECT, only the sales table"}
  V -- fails --> SQL2[Model corrects it once] --> V
  V -- passes --> RUN["Run on a private read-only copy, 3 s limit"]
  RULE --> A[Answer and how it was calculated]
  FC --> A
  RUN --> A
```

If no valid query comes out, the model answers from a summary and the app marks
that answer as not checked.

## Database

```mermaid
erDiagram
  datasets ||--o{ cleaning_log : has
  datasets {
    int id PK
    string name
    string original_filename
    string file_path
    int row_count
    json columns "name, role, confidence, reason"
    bool roles_confirmed
    bool is_cleaned
    json cleaning_summary
    json ingest_info
    datetime created_at
  }
  cleaning_log {
    int id PK
    int dataset_id FK
    int row_number
    string column_name
    text old_value
    text new_value
    string rule
  }
```

Each dataset also has its own tables: `raw_<id>` (as uploaded, all text) and
`clean_<id>` (after cleaning). The raw table is never changed.

## Forecasting

Sales are added up per day, week or month. Periods without sales count as zero,
and an unfinished last week or month is forecast, not used as history. Five
models (naive, seasonal naive, moving average, linear trend, exponential
smoothing) predict recent periods they have not seen, one step ahead. The model
with the lowest average error is used; with too little history the naive baseline
is used and the app says so.

Limits: the same recent periods pick the model and report its error, so that
error is slightly optimistic. ARIMA and a test on larger public sales data are
still open.

## Differences from the proposal

| Proposal | Now | Why |
|---|---|---|
| Plotly charts | Chart.js | Already in the first prototype and covers the current charts |
| PostgreSQL | SQLite | The proposal allows SQLite for the prototype |
| Cloud LLM API | Groq, then OpenRouter, then a local Ollama model | The proposal's risk table asks for an open-source fallback |
