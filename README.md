# FraudShield

A local fraud-detection and investigation workspace for banking and fintech transaction
streams. It ingests transaction workbooks, engineers behavioural features per customer,
scores each transaction with a versioned gradient-boosted model, explains the score with
SHAP, opens investigation cases for analysts, watches for distribution drift, and answers
free-form questions about the ledger through a read-only AI assistant.

Built as Project 02 (FraudShield) for the Banking & FinTech track.

---

## What it does

| Screen | Purpose |
| --- | --- |
| **Overview** | Portfolio KPIs, transaction trends, merchant mix, alert counts |
| **Transactions** | Paged ledger with filters by transaction/customer ID, status and amount |
| **Import transactions** | Upload an `.xlsx` workbook, preview it, then confirm or cancel the import |
| **Fraud detection** | Score one transaction, or run a backfill batch over customers |
| **Customers** | Per-customer profile, history and prior scores |
| **Analytics** | Fraud rate by merchant category, transaction type and status |
| **Investigations** | Open / investigating / closed case board with analyst notes |
| **AI assistant** | Chat over the database plus plain-language explanations of flagged transactions |
| **System monitoring** | Feature drift (PSI), feature-quality audit, automatic monitoring state |
| **Model management** | Compare model versions, activate one with an explicit reason, read the audit trail |
| **Model comparisons** | Score a transaction with all four models side by side, including SHAP contributions |

The frontend keeps itself current through a Server-Sent Events stream
(`/api/v1/events`) fed by SQLite's `PRAGMA data_version` and the model-state file, so a
score or import in another tab shows up without a refresh.

---

## Architecture

```
┌──────────────────────────────┐        ┌───────────────────────────────────────┐
│  React 18 + Vite (port 5173) │  HTTP  │  FastAPI 2.0.0 (port 8000)            │
│  Recharts · lucide-react     │◄──────►│  13 routers, 49 routes, 1 SSE stream  │
└──────────────────────────────┘        └───────────────┬───────────────────────┘
                                                        │
                        ┌───────────────────────────────┼──────────────────────────┐
                        │                               │                          │
              ┌─────────▼─────────┐          ┌──────────▼─────────┐      ┌─────────▼──────────┐
              │ services/         │          │ data/fraudshield.db│      │ models/*.pkl       │
              │ feature builder,  │◄────────►│ SQLite (WAL, FKs)  │      │ 4 joblib bundles   │
              │ scoring, drift,   │          │ 14 tables          │      │ + active_model.json│
              │ imports, SHAP, AI │          └──────────┬─────────┘      └────────────────────┘
              └─────────┬─────────┘                     │
                        │                    ┌──────────▼──────────────┐
                        └───────────────────►│ data/FraudShield_Master │
                                             │ .csv — 45-col mirror    │
                                             └─────────────────────────┘
```

Background workers started with the app: automatic scoring of unprocessed transactions,
model-evaluation runs, and the drift monitor (enabled by environment flag).

---

## Requirements

- **Python 3.14** (the pinned set in `requirements.txt` was resolved on 3.14.3)
- **Node.js 18+** with npm
- Windows is the supported path (two `.bat` launchers ship with the project); the manual
  commands below work on macOS and Linux too.

Python dependencies are pinned: FastAPI, Uvicorn, Pydantic, pandas, NumPy, SciPy,
openpyxl, scikit-learn, XGBoost, joblib, SHAP, LangChain Core + LangChain Groq,
matplotlib, tzdata.

---

## Quick start

### Windows (one click)

```
START FRAUDSHIELD.bat
```

It enables automatic drift monitoring for that session, starts the API and the Vite dev
server in separate consoles, waits 8 seconds, then opens <http://127.0.0.1:5173>.

### Manual

```bash
# 1. Backend dependencies
python -m venv .venv
.venv/Scripts/activate          # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt

# 2. Frontend dependencies
cd frontend
npm install
cd ..

# 3. Configuration
cp .env.example .env            # optional: add GROQ_API_KEY for the chat assistant
cp frontend/.env.example frontend/.env

# 4. Run the API (creates/upgrades data/fraudshield.db on startup)
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000

# 5. Run the UI in a second terminal
cd frontend && npm run dev
```

Open <http://127.0.0.1:5173>. Interactive API docs are at
<http://127.0.0.1:8000/docs>; a liveness probe is at `/health`.

On first boot the backend creates every table, seeds the customer/transaction tables from
`data/fraudshield.db` if it already exists, rebuilds `data/FraudShield_Master.csv` from
SQLite if it is missing, and resumes any scoring or evaluation job that was interrupted.

> **Fresh clone note:** `.gitignore` excludes `data/` and `models/`, so a clone has no
> ledger and no model artifacts. Supply `data/FraudShield_Master.csv` (or an import
> workbook) and the `.pkl` bundles before starting, otherwise scoring endpoints return
> `503` and the model registry shows no versions.

---

## Configuration

Backend reads `.env` at the project root (`[TEMPLATE]` in the example file is a comment
marker, not a value). Everything is optional — the app runs without any of it.

| Variable | Default | Effect |
| --- | --- | --- |
| `GROQ_API_KEY` | — | Enables the AI assistant's free-form chat and case summaries |
| `GROQ_API_BASE` | `https://api.groq.com/openai/v1` | OpenAI-compatible endpoint |
| `FRAUDSHIELD_AI_MODEL` | `openai/gpt-oss-20b` | Chat model id |
| `FRAUDSHIELD_AI_API_KEY` / `FRAUDSHIELD_AI_BASE_URL` | — | Override the key/base for any provider |
| `FRAUDSHIELD_DB_PATH` | `data/fraudshield.db` | SQLite location |
| `FRAUDSHIELD_MASTER_PATH` | `data/FraudShield_Master.csv` | Master projection location |
| `FRAUDSHIELD_SOURCE_TIMEZONE` | `Asia/Kolkata` | Timezone used for hour-of-day features |
| `FRAUDSHIELD_AUTO_SCORE` | `1` | `0` disables background scoring of new rows |
| `FRAUDSHIELD_IMPORT_MAX_MB` | `0` (no cap) | Upload size limit for workbooks |
| `FRAUDSHIELD_IMPORT_BATCH_SIZE` | `5000` | Rows per import commit (100–20000) |
| `FRAUDSHIELD_AUTO_DRIFT` | `0` | `1` starts the automatic drift worker |
| `FRAUDSHIELD_DRIFT_INTERVAL_SECONDS` | `1800` | Drift poll interval (minimum 60) |
| `FRAUDSHIELD_DRIFT_MIN_REFERENCE_ROWS` | `500` | Minimum rows before a reference is trusted |
| `FRAUDSHIELD_DRIFT_BASELINE_SAMPLE` | `50000` | Rows sampled for the reference baseline |
| `FRAUDSHIELD_ROLLING_REFERENCE_ROWS` | `50000` | Cap on the rolling reference window |
| `FRAUDSHIELD_DRIFT_REFERENCE_PATH` | — | Import a fixed reference dataset for PSI |
| `VITE_API_BASE_URL` (frontend) | `http://127.0.0.1:8000` | API origin used by the browser |

CORS is deliberately narrow: only ports 5173 and 3000 on `localhost` and `127.0.0.1`.

---

## How scoring works

1. **Context** — the transaction, its customer profile and that customer's strictly
   earlier transactions (same timestamp and future rows are excluded, so there is no
   leakage).
2. **Features** — 30 values built in `backend/services/prediction_service.py`: amount and
   amount-vs-history ratios, velocity (1h / 24h / 7d / 30d counts), failed attempts,
   device change, new merchant, new payee, hours since last transaction, distance from the
   registered home coordinates (haversine), account age, local hour/weekday/weekend,
   distinct recipients in 30 days, plus categorical type/subtype/merchant category.
3. **Score** — `predict_proba` from the active bundle; **alert** when
   `probability ≥ threshold`. Every response carries the sentence
   *"Model alert, not confirmed fraud"* (or its converse) so a score is never mistaken for
   a verdict.
4. **Persistence** — results land in `fs_prediction_results` with the model version,
   probability, threshold and alert flag. Stored scores are never rewritten by activating
   a different model.

### Model versions

| Version | Model | Threshold | Validation PR-AUC | Notes |
| --- | --- | --- | --- | --- |
| `hist_gradient_boosting` | Histogram Gradient Boosting | 0.0783 | 0.5384 | **currently active** |
| `original` | XGBoost | 0.4332 | 0.5279 | baseline bundle |
| `random_forest` | Random Forest | 0.5938 | 0.3847 | 21 MB artifact |
| `logistic_regression` | Logistic Regression | 0.9040 | 0.3609 | 3 KB artifact |

All four consume the same 30-feature schema. Activation requires explicit employee
approval, a reason of 8–500 characters, an identical feature schema, and is written to
`models/model_management_audit.jsonl`. Prediction thresholds were chosen against a **2%
alert budget** on a chronological 75/25 split of the historical data.

The training/experiment code is not part of this repository; it produced the `.pkl`
bundles that the application consumes. Artifacts are treated as immutable.

---

## Data

`data/fraudshield.db` — SQLite, WAL mode, foreign keys on. Fourteen tables:

- `transactions` (1,010,112 rows), `customers` (55,852 rows), `investigation_cases`
- `fs_prediction_results`, `fs_prediction_batches`, `fs_auto_predictions`,
  `fs_scoring_jobs`, `fs_assistant_memory`
- `fs_imports`, `fs_import_rows`, `fs_model_evaluations`, `fs_model_evaluation_inputs`,
  `fs_model_evaluation_results`, `fs_adaptive_drift`

`data/FraudShield_Master.csv` — a 45-column atomic projection of the ledger (16 transaction
fields, 3 customer fields, 24 engineered features, plus `Class` and `fraud_type`), rewritten
atomically from SQLite after imports. It is the input for drift analysis and for the
standalone intelligence report.

### Importing

Only `.xlsx` workbooks are accepted. A workbook must contain a **Customers** sheet
(`customer_id`, `account_creation_date`, registration coordinates) and a **Transactions**
sheet (the 16 core fields plus optional `class` and `fraud_type`). Imports are staged:
upload → preview with per-sheet validation → explicit confirm or cancel. Duplicate
transaction IDs are preserved as first-write-wins, and a cancelled import writes nothing.

---

## API

All application routes are mounted under `/api/v1` (plus `/health` and the SSE stream).
Full schemas are in `/docs`.

| Prefix | Routes |
| --- | --- |
| `/transactions` | `GET ""`, `GET /{id}`, `POST /analyze` (all four models), `POST /import`, `GET /import/history`, `GET /import/active`, `GET /import/{job_id}`, `POST /import/{job_id}/confirm`, `POST /import/{job_id}/cancel` |
| `/predictions` | `POST ""`, `GET /customer-summary`, `GET /model`, `GET /history/transaction/{id}`, `GET /history/customer/{id}`, `POST /batch/start`, `POST /batch/stop`, `GET /batch/status`, `GET /batch/models`, `GET /customers`, `GET /auto/status`, `POST /auto/resume`, `GET /alerts` |
| `/customers` | `GET /{id}`, `GET /{id}/transactions` |
| `/analytics` | `GET /overview`, `/merchant-categories`, `/transaction-trends`, `/status-distribution` |
| `/cases` | `POST ""`, `GET ""`, `GET /{id}`, `PATCH /{id}` |
| `/explanations` | `GET /{transaction_id}` (SHAP contributions) |
| `/assistant` | `GET /status`, `GET /flagged`, `GET /explain/{transaction_id}`, `POST /chat`, `DELETE /memory/{session_id}` |
| `/monitoring` | `GET /status`, `GET /history` |
| `/models` | `GET ""`, `POST /{version}/activate` |
| `/model-evaluations` | `POST ""`, `GET ""`, `GET /dataset-size`, `GET /{run_id}`, `POST /{run_id}/cancel` |
| `/events` | SSE change stream for the UI |

---

## AI assistant

Optional. With no key the assistant still explains individual transactions locally from
the model's SHAP output and stored evidence; free-form questions about the database need a
provider.

- Two tools: `query_database` (read-only SQL) and `explain_transaction`.
- Connections are opened against a `mode=ro` URI with `PRAGMA query_only = ON`; statements
  containing writes, DDL, `PRAGMA`, transaction control or `load_extension` are rejected
  before execution.
- Hard limits: 200 rows per query, 8-second query deadline, 5 tool rounds, 20 remembered
  turns per session (kept in `fs_assistant_memory`).
- Prompts instruct the assistant to use only returned evidence, to mark uncertainty, and
  never to present a model score as confirmed fraud.

---

## Evaluation and monitoring

**Model evaluation** (`/api/v1/model-evaluations`) scores a sample with several versions
and reports alert rates, probability distributions, risk bands, inference latency and the
transactions where models disagree. It deliberately reports **no precision, recall, F1 or
ROI**: the master ledger has no populated `Class` column, so there is no ground truth to
score against. Import a labelled workbook with `class`/`fraud_type` filled in to make those
metrics meaningful.

**Drift monitoring** compares a reference period with newly imported transactions using
Population Stability Index over seven features (amount, distance from home, amount
deviation, device change, unusual time, new merchant, new payee). PSI < 0.10 is *Low*,
< 0.25 *Moderate*, above that *High*. The reference only advances when at least 500 rows
are present and every monitored feature stays low-drift. Reports are written to
`reports/fraud_intelligence/` and `reports/fraud_intelligence/automatic/`.

A separate offline pipeline, `python -m modules.fraud_intelligence`, produces
fraud-rate-by-indicator charts, a fraud-type breakdown and a synthetic-data leakage audit
into `reports/fraud_intelligence/`. It needs a labelled `Class` column and will reject an
unlabelled ledger.

---

## Project layout

```
Fraud Shield/
├─ backend/
│  ├─ main.py                 FastAPI app, CORS, routers, SSE change stream, lifespan workers
│  ├─ database.py             connection factory + idempotent base schema
│  ├─ routers/                13 routers (transactions, predictions, analytics, cases, …)
│  ├─ services/               feature builder, scoring, imports, SHAP, drift, AI, registry
│  └─ schemas/                Pydantic request/response models
├─ frontend/
│  ├─ src/App.jsx             all eleven screens
│  ├─ src/Assistant.jsx       chat panel
│  ├─ src/api.js              fetch wrapper + SSE change notification
│  └─ src/style.css, motion.css
├─ modules/
│  ├─ fraud_intelligence.py   offline EDA, PSI, chronological split, leakage audit
│  └─ report_paths.py
├─ models/
│  ├─ fraud_model.pkl         original XGBoost bundle
│  ├─ versions/*.pkl          hist_gradient_boosting, random_forest, logistic_regression
│  ├─ active_model.json       pointer to the activated version
│  └─ model_management_audit.jsonl
├─ data/
│  ├─ fraudshield.db          SQLite ledger
│  └─ FraudShield_Master.csv  45-column projection
├─ reports/                   generated drift and intelligence reports
├─ START FRAUDSHIELD.bat      launch API + UI, open the browser
├─ RESET FRAUDSHIELD.bat      guarded wipe back to empty schema
├─ requirements.txt
├─ FraudShield_Architecture.html         interactive architecture map
└─ FraudShield_Project_Presentation.pptx 13-slide project deck
```

---

## Reset

`RESET FRAUDSHIELD.bat` refuses to run unless the folder is this project and ports 8000
and 5173 are free, then asks you to type `RESET`. It empties every known table inside one
exclusive transaction, keeps the Master CSV header row, deletes generated reports, runs
`VACUUM` and verifies integrity afterwards.

Known issue: the script's table allow-list predates `fs_assistant_memory`, so the run
aborts with `Unexpected schema: {'fs_assistant_memory'}`. Deleting assistant memory first
(or adding that name to the allow-list) clears it.

---

## Honest limitations

- **No ground-truth labels.** `Class` is 0 across the ledger and `fraud_type` is empty, so
  detection quality can be described but not proven. Treat every alert as a hypothesis.
- **Single-node, local only.** SQLite plus an in-process thread pool; no auth, no
  multi-tenant isolation, no horizontal scaling.
- **Models are pre-trained artifacts.** There is no retraining pipeline in the repo, and
  threshold selection is frozen in each bundle.
- **Synthetic data.** Patterns in this ledger are generated, so a strong PR-AUC here does
  not transfer to production traffic.
- **Advisory output.** FraudShield supports an analyst; it does not decide, block or
  report on its own.
