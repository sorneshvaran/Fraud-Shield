"""Read-only AI assistant for FraudShield.

The assistant has exactly two capabilities and both are read-only:

* ``query_database``      - one validated SQLite SELECT/WITH statement executed on a
                            connection opened with ``mode=ro`` and ``PRAGMA query_only``.
* ``explain_transaction`` - the existing deterministic scoring pipeline (saved model
                            artifacts, past-only features, SHAP) for one transaction.

Nothing here writes business data, imports, retrains, or activates models. The one write
is conversation memory: the chat stores its turns in ``fs_assistant_memory``, keyed by a
browser session id, so a reload keeps the thread. When no LLM provider is configured the
assistant still produces a complete, evidence-based Markdown fraud explanation locally.

The LLM path is LangChain: one ``ChatPromptTemplate`` (system rules, stored memory, then
the question) piped into a tool-bound ``ChatGroq`` client, with the final answer parsed
by ``StrOutputParser`` and turns kept through a SQLite-backed message history.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import sqlite3
import threading
import time
from contextlib import contextmanager
from datetime import UTC, date, datetime
from pathlib import Path
from urllib.parse import urlparse

import numpy as np
import pandas as pd
from fastapi import HTTPException

from backend.database import database_path, get_connection
from backend.services import model_registry
from backend.services.prediction_service import get_context, make_features

try:  # Optional at import time so the rest of the API still boots without LangChain.
    from langchain_core.chat_history import BaseChatMessageHistory
    from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
    from langchain_core.output_parsers import StrOutputParser
    from langchain_core.prompts import ChatPromptTemplate
    from langchain_groq import ChatGroq
    LANGCHAIN_ERROR = None
except Exception as exc:  # pragma: no cover - depends on the environment
    BaseChatMessageHistory = AIMessage = HumanMessage = ToolMessage = None
    StrOutputParser = ChatPromptTemplate = ChatGroq = None
    LANGCHAIN_ERROR = f"{type(exc).__name__}: {exc}"

ROOT = Path(__file__).resolve().parents[2]
GROQ_BASE_URL = "https://api.groq.com/openai/v1"
GROQ_MODEL = "openai/gpt-oss-20b"
GROQ_ENV_VARS = ["GROQ_API_KEY", "GROQ_API_BASE", "FRAUDSHIELD_AI_MODEL"]
MAX_ROWS = 200
QUERY_TIMEOUT_SECONDS = 8
MODEL_VERSIONS = ("original", "hist_gradient_boosting", "random_forest", "logistic_regression")

FEATURE_LABELS = {
    "amount": "Transaction amount",
    "card_present": "Card present",
    "is_international": "International transaction",
    "transaction_hour": "Transaction hour",
    "transaction_day": "Day of week",
    "is_weekend": "Weekend transaction",
    "account_age_days": "Account age",
    "distance_from_home_km": "Distance from registered home area",
    "device_change": "Device changed",
    "transactions_last_1h": "Transactions in the past hour",
    "transactions_last_24h": "Transactions in the past 24 hours",
    "failed_attempts_24h": "Failed payments in the past 24 hours",
    "customer_prior_transaction_count": "Previous successful transactions",
    "customer_avg_amount_prior": "Previous average transaction amount",
    "customer_std_amount_prior": "Previous spending variation",
    "amount_deviation_ratio": "Amount vs. prior average spending",
    "unusual_transaction_time": "Unusual transaction time",
    "new_merchant_for_customer": "New merchant for this customer",
    "new_payee": "New payee",
    "has_time_history": "Time history available",
    "has_merchant_history": "Merchant history available",
    "has_payee_history": "Payee history available",
    "hours_since_last_transaction": "Hours since the previous transaction",
    "transactions_last_7d": "Transactions in the past 7 days",
    "transactions_last_30d": "Transactions in the past 30 days",
    "unique_payees_last_30d": "Different recipients in the past 30 days",
    "amount_vs_recent_average": "Amount vs. recent average",
    "transaction_type": "Transaction type",
    "transaction_subtype": "Transaction subtype",
    "merchant_category": "Merchant category",
}


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

def _load_env_file():
    """Read KEY=VALUE pairs from the project .env without overriding real env vars."""
    path = ROOT / ".env"
    if not path.is_file():
        return
    try:
        lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
    except OSError:
        return
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip().removeprefix("export ").strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def _config():
    _load_env_file()
    key = next((os.getenv(n, "").strip() for n in
                ("FRAUDSHIELD_AI_API_KEY", "GROQ_API_KEY", "OPENAI_API_KEY")
                if os.getenv(n, "").strip()), "")
    base = (os.getenv("FRAUDSHIELD_AI_BASE_URL") or os.getenv("GROQ_API_BASE")
            or GROQ_BASE_URL).rstrip("/")
    model = os.getenv("FRAUDSHIELD_AI_MODEL", GROQ_MODEL).strip() or GROQ_MODEL
    return key, base, model


def warmup():
    """Preload immutable model artifacts so the first explanation is fast."""
    for version in MODEL_VERSIONS:
        try:
            model_registry.load(version)
        except Exception:
            continue


def status():
    key, base, model = _config()
    return {
        "configured": bool(key),
        "model": model if key else None,
        "provider_host": urlparse(base).netloc or base,
        "read_only": True,
        "framework": "langchain" if LANGCHAIN_ERROR is None else None,
        "memory": {"store": "sqlite", "table": MEMORY_TABLE, "turns": MEMORY_TURNS},
        "tools": ["query_database", "explain_transaction"],
        "env_vars": GROQ_ENV_VARS,
        "note": ("The assistant can only run read-only SELECT queries and the existing "
                 "scoring pipeline. Transaction explanations also work without an AI key."),
    }


# ---------------------------------------------------------------------------
# Read-only database access
# ---------------------------------------------------------------------------

_FORBIDDEN = re.compile(
    r"\b(insert|update|delete|replace|drop|alter|create|attach|detach|pragma|vacuum|"
    r"reindex|trigger|begin|commit|rollback|savepoint|release|analyze|load_extension)\b",
    re.IGNORECASE,
)


def _database_uri() -> str:
    posix = database_path().as_posix()
    if re.match(r"^[A-Za-z]:/", posix):
        return f"file:///{posix}?mode=ro"
    return f"file:{posix}?mode=ro"


@contextmanager
def _ro_connection():
    conn = sqlite3.connect(_database_uri(), uri=True, timeout=5)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA query_only = ON")
        yield conn
    finally:
        conn.close()


def _validate_sql(sql: str) -> str:
    statement = (sql or "").strip().rstrip(";").strip()
    if not statement:
        raise ValueError("SQL is empty")
    if ";" in statement:
        raise ValueError("Only a single statement is allowed")
    if not re.match(r"^(select|with)\b", statement, re.IGNORECASE):
        raise ValueError("Only read-only SELECT or WITH queries are allowed")
    bad = _FORBIDDEN.search(statement)
    if bad:
        raise ValueError(f"Forbidden SQL keyword: {bad.group(0)}")
    if "--" in statement or "/*" in statement:
        raise ValueError("SQL comments are not allowed")
    return statement


def run_readonly_query(sql: str) -> dict:
    statement = _validate_sql(sql)
    deadline = time.monotonic() + QUERY_TIMEOUT_SECONDS
    try:
        with _ro_connection() as conn:
            conn.set_progress_handler(
                lambda: 1 if time.monotonic() > deadline else 0, 10000)
            cursor = conn.execute(statement)
            columns = [d[0] for d in cursor.description] if cursor.description else []
            rows = [dict(r) for r in cursor.fetchmany(MAX_ROWS + 1)]
    except sqlite3.Error as exc:
        raise ValueError(f"SQL error: {exc}") from exc
    truncated = len(rows) > MAX_ROWS
    rows = rows[:MAX_ROWS]
    return {
        "columns": columns,
        "rows": [_jsonable(r) for r in rows],
        "row_count": len(rows),
        "truncated": truncated,
        "note": (f"Read-only result. Showing the first {MAX_ROWS} rows."
                 if truncated else "Read-only result."),
    }


def _read(sql: str, params=()) -> list[dict]:
    with _ro_connection() as conn:
        return [dict(r) for r in conn.execute(sql, params).fetchall()]


# ---------------------------------------------------------------------------
# Transaction evidence (models + SHAP + context)
# ---------------------------------------------------------------------------

def _display_name(version: str) -> str:
    return {
        "original": "XGBoost",
        "hist_gradient_boosting": "Histogram Gradient Boosting",
        "random_forest": "Random Forest",
        "logistic_regression": "Logistic Regression",
    }.get(version, str(version).replace("_", " ").title())


def _jsonable(value):
    if value is None:
        return None
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating, float)):
        number = float(value)
        return number if math.isfinite(number) else None
    if isinstance(value, (np.bool_, bool)):
        return bool(value)
    if isinstance(value, (np.ndarray, list, tuple)):
        return [_jsonable(v) for v in value]
    if isinstance(value, dict):
        return {k: _jsonable(v) for k, v in value.items()}
    return value


def _probability(frame, bundle) -> float:
    names = list(bundle["features"])
    missing = set(names) - set(frame.columns)
    if missing:
        raise ValueError("Unsupported model features: " + ", ".join(sorted(missing)))
    return float(bundle["model"].predict_proba(frame[names])[0, 1])


def transaction_evidence(transaction_id: str, top_n: int = 8, include_shap: bool = True) -> dict:
    transaction_id = (transaction_id or "").strip()
    if not transaction_id:
        raise HTTPException(422, "Transaction ID is required")
    tx, customer, history = get_context(transaction_id)
    features = make_features(tx, customer, history)
    frame = pd.DataFrame([features])

    active_version = model_registry.active_version()
    models = []
    for version in MODEL_VERSIONS:
        entry = {"model_version": version, "model_name": _display_name(version)}
        try:
            bundle = model_registry.load(version)
            probability = _probability(frame, bundle)
            threshold = float(bundle["threshold"])
            if not math.isfinite(probability) or not 0 <= probability <= 1:
                raise ValueError("Model returned an invalid probability")
            entry.update(
                model_name=str(bundle.get("model_name") or _display_name(version)),
                probability=round(probability, 6),
                threshold=round(threshold, 6),
                alert=bool(probability >= threshold),
            )
        except Exception as exc:
            entry["error"] = f"{type(exc).__name__}: {exc}"
        models.append(entry)

    completed = [m for m in models if "probability" in m]
    flagged = [m for m in completed if m.get("alert")]
    if len(completed) >= 2:
        disagreement = 0 < len(flagged) < len(completed)
    else:
        disagreement = False

    # Permutation SHAP is the expensive step; explain the active model and at
    # most one alerting model. Probabilities are still reported for all four.
    explain_targets = []
    if include_shap:
        for version in [active_version] + [m["model_version"] for m in flagged]:
            if (version in MODEL_VERSIONS and version not in explain_targets
                    and any(m["model_version"] == version and "probability" in m for m in models)):
                explain_targets.append(version)
        for entry in models:
            if entry["model_version"] not in explain_targets[:2]:
                continue
            try:
                from backend.services.multi_model_analysis import explain_prediction
                explanation = explain_prediction(entry["model_version"], features, top_n=top_n)
                entry["explanation"] = {
                    "baseline_probability": _jsonable(explanation.get("baseline_probability")),
                    "model_probability": _jsonable(explanation.get("model_probability")),
                    "reference_transactions": explanation.get("reference_transactions"),
                }
                entry["drivers"] = [
                    {
                        "feature": c["feature"],
                        "label": FEATURE_LABELS.get(
                            str(c["feature"]).replace("num__", "").replace("cat__", ""),
                            str(c["feature"]).replace("_", " ").capitalize()),
                        "shap_value": round(float(c["shap_value"]), 6),
                    }
                    for c in explanation.get("contributions", [])
                ]
            except Exception as exc:  # SHAP optional; probability still valid
                entry["explanation_error"] = f"{type(exc).__name__}: {exc}"

    prior_success = [r for r in history if r.get("transaction_status") == "SUCCESS"]
    amounts = [float(r["amount"]) for r in prior_success
               if r.get("amount") is not None and math.isfinite(float(r["amount"]))]

    saved = _read(
        """SELECT model_version, model_name, fraud_probability, threshold, alert, source, scored_at
           FROM fs_prediction_results WHERE transaction_id=? ORDER BY scored_at DESC""",
        (transaction_id,))
    case = _read(
        "SELECT id, status, notes, created_at, updated_at FROM investigation_cases WHERE transaction_id=?",
        (transaction_id,))

    context_keys = (
        "device_change", "new_payee", "new_merchant_for_customer", "distance_from_home_km",
        "amount_deviation_ratio", "amount_vs_recent_average", "unusual_transaction_time",
        "transactions_last_1h", "transactions_last_24h", "transactions_last_7d",
        "transactions_last_30d", "unique_payees_last_30d", "failed_attempts_24h",
        "customer_prior_transaction_count", "customer_avg_amount_prior",
        "hours_since_last_transaction", "account_age_days", "transaction_hour", "is_weekend",
        "has_time_history", "has_merchant_history", "has_payee_history",
    )

    return {
        "active_model_version": active_version,
        "transaction": {k: _jsonable(tx.get(k)) for k in (
            "transaction_id", "customer_id", "timestamp", "amount", "currency", "merchant_id",
            "merchant_category", "transaction_type", "transaction_subtype", "payee_id",
            "device_id", "transaction_status", "card_present", "is_international",
            "transaction_latitude", "transaction_longitude")},
        "customer": {k: _jsonable(customer.get(k)) for k in (
            "customer_id", "account_creation_date", "customer_registered_latitude",
            "customer_registered_longitude")},
        "history": {
            "prior_transactions": len(history),
            "prior_successful_transactions": len(prior_success),
            "prior_failed_transactions": sum(
                1 for r in history if r.get("transaction_status") == "FAILED"),
            "prior_average_amount": round(float(np.mean(amounts)), 2) if amounts else None,
            "prior_amount_std": round(float(np.std(amounts, ddof=1)), 2) if len(amounts) >= 2 else None,
            "last_prior_transaction": _jsonable(history[-1]["timestamp"]) if history else None,
        },
        "context": {k: _jsonable(features.get(k)) for k in context_keys},
        "models": models,
        "completed_models": len(completed),
        "total_models": len(MODEL_VERSIONS),
        "alerting_models": [{"model_version": m["model_version"],
                             "model_name": m["model_name"],
                             "probability": m["probability"],
                             "threshold": m["threshold"]} for m in flagged],
        "model_disagreement": disagreement,
        "saved_predictions": [_jsonable(r) for r in saved],
        "investigation_case": _jsonable(case[0]) if case else None,
        "note": ("Model alerts are risk signals, not confirmed fraud. SHAP values are "
                 "contributions to the model score, not percentage points or causal proof."),
    }


# ---------------------------------------------------------------------------
# Flagged transactions (saved model alerts)
# ---------------------------------------------------------------------------

def flagged_transactions(limit: int = 200) -> dict:
    """Transactions with at least one saved model alert, highest risk first.

    Read-only: joins ``fs_prediction_results`` to ``transactions``. Nothing is
    scored or written, so a transaction without a saved prediction is absent.
    """
    try:
        limit = max(1, min(500, int(limit)))
    except (TypeError, ValueError):
        limit = 200
    active_version = model_registry.active_version()
    rows = _read(
        """SELECT p.transaction_id,
                  t.customer_id, t.timestamp, t.amount, t.currency, t.transaction_status,
                  t.merchant_category,
                  COUNT(DISTINCT p.model_version) AS models_alerting,
                  MAX(p.fraud_probability) AS max_probability,
                  MIN(p.threshold) AS threshold,
                  MAX(p.scored_at) AS scored_at,
                  GROUP_CONCAT(DISTINCT p.model_version) AS model_versions
             FROM fs_prediction_results p
             JOIN transactions t ON t.transaction_id = p.transaction_id
            WHERE p.alert = 1
            GROUP BY p.transaction_id
            ORDER BY max_probability DESC, p.transaction_id
            LIMIT ?""",
        (limit,))
    totals = _read(
        "SELECT COUNT(DISTINCT transaction_id) AS n FROM fs_prediction_results WHERE alert = 1")
    total = int((totals[0].get("n") if totals else 0) or 0)

    items = []
    for row in rows:
        item = dict(row)
        versions = [v for v in str(item.get("model_versions") or "").split(",") if v]
        item["model_versions"] = versions
        item["models_alerting"] = len(versions)
        item["active_model_alert"] = active_version in versions
        item["max_probability"] = _jsonable(item.get("max_probability"))
        item["threshold"] = _jsonable(item.get("threshold"))
        items.append(_jsonable(item))

    return {
        "transactions": items,
        "count": len(items),
        "total": total,
        "truncated": len(items) < total,
        "active_model_version": active_version,
        "note": ("Saved model alerts from fs_prediction_results. An alert is a review "
                 "signal, not confirmed fraud."),
    }


# ---------------------------------------------------------------------------
# Deterministic Markdown explanation (works without an AI provider)
# ---------------------------------------------------------------------------

def _money(value) -> str:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "—"
    if not math.isfinite(number):
        return "—"
    return f"₹{number:,.0f}"


def _number(value, digits=2, suffix="") -> str:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "—"
    if not math.isfinite(number):
        return "—"
    return f"{number:,.{digits}f}{suffix}"


def _percent(value) -> str:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "—"
    if not math.isfinite(number):
        return "—"
    return f"{number * 100:.2f}%"


def _yes_no(value) -> str:
    if value is None:
        return "unknown"
    return "yes" if bool(value) else "no"


def _fact_bullets(evidence: dict) -> list[str]:
    ctx = evidence["context"]
    bullets = []
    if ctx.get("device_change"):
        bullets.append("**Device change:** this device differs from the device used in the "
                       "customer's previous transaction.")
    if ctx.get("new_payee"):
        bullets.append("**New payee:** this payee has not received a payment from this "
                       "customer before.")
    if ctx.get("new_merchant_for_customer"):
        bullets.append("**New merchant:** the customer has no earlier transaction with this merchant.")
    distance = ctx.get("distance_from_home_km")
    if isinstance(distance, (int, float)) and math.isfinite(float(distance)) and float(distance) > 50:
        bullets.append(f"**Distance from home:** about **{_number(distance, 1)} km** from the "
                       "registered location.")
    ratio = ctx.get("amount_deviation_ratio")
    if isinstance(ratio, (int, float)) and math.isfinite(float(ratio)) and float(ratio) >= 2:
        bullets.append(f"**Unusual amount:** the transaction is **{_number(ratio, 2)}×** the "
                       "customer's average successful transaction.")
    if ctx.get("unusual_transaction_time"):
        bullets.append("**Unusual hour:** the transaction occurs more than four hours away from "
                       "this customer's usual transaction times.")
    velocity = ctx.get("transactions_last_1h")
    if isinstance(velocity, (int, float)) and float(velocity) >= 3:
        bullets.append(f"**Velocity:** **{int(velocity)}** transactions for this customer in the "
                       "past hour.")
    failed = ctx.get("failed_attempts_24h")
    if isinstance(failed, (int, float)) and float(failed) > 0:
        bullets.append(f"**Recent failures:** **{int(failed)}** failed payment(s) in the past 24 hours.")
    if ctx.get("is_international"):
        bullets.append("**International:** the transaction is marked as international.")
    if not bullets:
        bullets.append("No single behavioural trigger stands out; the score is the combined "
                       "effect of the transaction, customer history and merchant context.")
    return bullets


def local_explanation_markdown(evidence: dict) -> str:
    tx = evidence["transaction"]
    history = evidence["history"]
    ctx = evidence["context"]
    models = evidence["models"]
    completed = [m for m in models if "probability" in m]
    flagged = [m for m in completed if m.get("alert")]
    active = next((m for m in models
                   if m["model_version"] == evidence.get("active_model_version")), None)

    if flagged:
        verdict = (f"**Flagged by {len(flagged)} of {len(completed)} models** — the estimated "
                   f"fraud probability is at or above the saved threshold. This is a review "
                   f"signal, not confirmed fraud.")
    elif completed:
        verdict = (f"**Not flagged by any of the {len(completed)} evaluated models** — every "
                   f"estimated probability is below its saved threshold. That does not prove the "
                   f"transaction is legitimate.")
    else:
        verdict = "**No model could score this transaction.** See the model table for the error."

    lines = [
        f"# Transaction `{tx['transaction_id']}`",
        "",
        verdict,
        "",
        "## At a glance",
        "",
        "| Field | Value |",
        "|---|---|",
        f"| Customer | `{tx.get('customer_id') or '—'}` |",
        f"| Timestamp (UTC) | {tx.get('timestamp') or '—'} |",
        f"| Amount | **{_money(tx.get('amount'))}** {tx.get('currency') or ''} |",
        f"| Payment status | {tx.get('transaction_status') or '—'} |",
        f"| Merchant category | {tx.get('merchant_category') or '—'} |",
        f"| Transaction type | {tx.get('transaction_type') or '—'} / {tx.get('transaction_subtype') or '—'} |",
    ]
    if active and "probability" in active:
        lines.append(f"| Active model | {active['model_name']} ({'alert' if active.get('alert') else 'no alert'}) |")

    lines += ["", "## Model scores", "",
              "| Model | Fraud probability | Threshold | Result |",
              "|---|---|---|---|"]
    for model in models:
        if "probability" in model:
            result = "**Alert**" if model.get("alert") else "No alert"
            lines.append(
                f"| {model['model_name']} | {_percent(model['probability'])} | "
                f"{_percent(model['threshold'])} | {result} |")
        else:
            lines.append(f"| {model['model_name']} | unavailable | — | {model.get('error', 'failed')} |")
    if evidence.get("model_disagreement"):
        lines += ["", "**Model disagreement:** the models do not all reach the same alert decision, "
                      "so this transaction is worth a manual review."]

    lines += ["", "## Why the models reacted this way" if flagged
              else "## What the models reacted to", ""]
    lines += [f"- {bullet}" for bullet in _fact_bullets(evidence)]

    driver_model = flagged[0] if flagged else active
    drivers = (driver_model or {}).get("drivers") or []
    if drivers:
        lines += ["", f"### Top SHAP drivers — {driver_model['model_name']}", "",
                  "| Feature | Direction | Contribution |",
                  "|---|---|---|"]
        for driver in drivers[:8]:
            value = float(driver["shap_value"])
            direction = "Raises score" if value >= 0 else "Lowers score"
            lines.append(f"| {driver['label']} | {direction} | {value:+.4f} |")
        lines += ["", "_Drivers are computed for the active model and any model that raised an "
                      "alert; probabilities are shown for all four models._"]
    elif driver_model and driver_model.get("explanation_error"):
        lines += ["", f"_SHAP explanation unavailable: {driver_model['explanation_error']}_"]

    lines += ["", "## Transaction context", "",
              "| Signal | Value |", "|---|---|",
              f"| Device | `{tx.get('device_id') or '—'}` |",
              f"| Payee | `{tx.get('payee_id') or '—'}` |",
              f"| Merchant | `{tx.get('merchant_id') or '—'}` |",
              f"| Card present | {_yes_no(tx.get('card_present'))} |",
              f"| International | {_yes_no(tx.get('is_international'))} |",
              f"| Transaction coordinates | {tx.get('transaction_latitude') or '—'}, {tx.get('transaction_longitude') or '—'} |",
              f"| Distance from home | {_number(ctx.get('distance_from_home_km'), 1, ' km')} |",
              f"| Transactions in past hour | {ctx.get('transactions_last_1h', '—')} |",
              f"| Transactions in past 24 h | {ctx.get('transactions_last_24h', '—')} |",
              "", "## Customer history", "",
              "| Metric | Value |", "|---|---|",
              f"| Prior transactions | {history['prior_transactions']} |",
              f"| Prior successful | {history['prior_successful_transactions']} |",
              f"| Prior failed | {history['prior_failed_transactions']} |",
              f"| Prior average amount | {_money(history['prior_average_amount'])} |",
              f"| Prior spending variation (std) | {_money(history['prior_amount_std'])} |",
              f"| Last prior transaction | {history['last_prior_transaction'] or 'none'} |",
              f"| Registered from | {evidence['customer'].get('customer_registered_latitude') or '—'}, "
              f"{evidence['customer'].get('customer_registered_longitude') or '—'} |"]

    if evidence.get("investigation_case"):
        case = evidence["investigation_case"]
        lines += ["", "## Investigation", "",
                  f"Case **#{case.get('id')}** is **{case.get('status')}** (updated "
                  f"{case.get('updated_at')}).", ""]
        if case.get("notes"):
            lines.append(f"> {case['notes']}")

    lines += ["", "---", "",
              "_Model alerts and SHAP values describe model behaviour, not proven fraud or causal "
              "evidence. Always corroborate with the customer record and case notes._"]
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Conversation memory (LangChain message history persisted in SQLite)
# ---------------------------------------------------------------------------

MEMORY_TABLE = "fs_assistant_memory"
MEMORY_TURNS = 20           # exchanges kept per session
MEMORY_MAX_CHARS = 6000
SESSION_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def _session_id(value: str | None) -> str:
    session = (value or "default").strip() or "default"
    if not SESSION_PATTERN.match(session):
        raise HTTPException(422, "session_id must be 1-64 letters, digits, '_' or '-'")
    return session


class SqliteChatMessageHistory(BaseChatMessageHistory):
    """Session memory with the ``InMemoryChatMessageHistory`` API, kept in SQLite.

    Same ``messages`` / ``add_message`` / ``clear`` surface as the in-memory class,
    so the chat can save turns exactly like a script would, but the thread survives
    a reload or a backend restart.
    """

    def __init__(self, session_id: str | None = None):
        if BaseChatMessageHistory is None:
            raise HTTPException(503, f"LangChain is unavailable: {LANGCHAIN_ERROR}")
        self.session_id = _session_id(session_id)
        self._loaded: list | None = None

    @property
    def messages(self) -> list:
        if self._loaded is None:
            self._loaded = [
                HumanMessage(content=row["content"]) if row["role"] == "user"
                else AIMessage(content=row["content"])
                for row in memory_history(self.session_id)
            ]
        return self._loaded

    def add_message(self, message) -> None:
        content = str(getattr(message, "content", "") or "").strip()
        if not content:
            return
        role = "assistant" if isinstance(message, AIMessage) else "user"
        _append_turn(self.session_id, role, content)
        if self._loaded is not None:
            self._loaded.append(
                AIMessage(content=content) if role == "assistant" else HumanMessage(content=content))

    def clear(self) -> None:
        clear_memory(self.session_id)
        self._loaded = []


def _append_turn(session: str, role: str, content: str) -> None:
    stamp = datetime.now(UTC).isoformat()
    with get_connection() as conn:
        _memory_table(conn)
        conn.execute(
            f"INSERT INTO {MEMORY_TABLE} (session_id, role, content, created_at) VALUES (?,?,?,?)",
            (session, role, content[:MEMORY_MAX_CHARS], stamp),
        )
        conn.execute(
            f"DELETE FROM {MEMORY_TABLE} WHERE session_id=? AND id NOT IN "
            f"(SELECT id FROM {MEMORY_TABLE} WHERE session_id=? ORDER BY id DESC LIMIT ?)",
            (session, session, MEMORY_TURNS * 2),
        )


def _memory_table(conn):
    conn.execute(
        f"""CREATE TABLE IF NOT EXISTS {MEMORY_TABLE} (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id TEXT NOT NULL,
            role TEXT NOT NULL CHECK(role IN ('user','assistant')),
            content TEXT NOT NULL,
            created_at TEXT NOT NULL)"""
    )
    conn.execute(
        f"CREATE INDEX IF NOT EXISTS idx_fs_assistant_memory "
        f"ON {MEMORY_TABLE}(session_id, id)"
    )


def memory_history(session_id: str | None = None) -> list[dict]:
    """Stored exchanges for one session, oldest first."""
    session = _session_id(session_id)
    with get_connection() as conn:
        _memory_table(conn)
        rows = conn.execute(
            f"SELECT role, content FROM {MEMORY_TABLE} WHERE session_id=? "
            f"ORDER BY id DESC LIMIT ?",
            (session, MEMORY_TURNS * 2),
        ).fetchall()
    return [{"role": row["role"], "content": row["content"]} for row in reversed(rows)]


def memory_count(session_id: str | None = None) -> int:
    session = _session_id(session_id)
    with get_connection() as conn:
        _memory_table(conn)
        total = conn.execute(
            f"SELECT COUNT(*) FROM {MEMORY_TABLE} WHERE session_id=?", (session,)
        ).fetchone()[0]
    return int(total) // 2


def clear_memory(session_id: str | None = None) -> dict:
    session = _session_id(session_id)
    with get_connection() as conn:
        _memory_table(conn)
        removed = conn.execute(
            f"DELETE FROM {MEMORY_TABLE} WHERE session_id=?", (session,)
        ).rowcount
    return {"session_id": session, "turns_cleared": max(0, int(removed)) // 2}


# ---------------------------------------------------------------------------
# LangChain LLM (prompt template, tool-bound client)
# ---------------------------------------------------------------------------

SYSTEM_PROMPT = """You are the FraudShield assistant inside a local transaction-monitoring application.

SCOPE
- Answer questions about the transaction data stored in this installation.
- Your primary job: for a given transaction, explain why the fraud models did or did not flag it.
- If asked something unrelated to this data, refuse in one short sentence and steer back.

DATA RULES
- You have exactly two tools and both are READ-ONLY: query_database (one SQLite SELECT/WITH
  statement) and explain_transaction (model probabilities, SHAP drivers, transaction context).
- You cannot modify, import, delete, retrain, activate or export anything. Never claim you did.
- Never invent IDs, counts, amounts or rows. If a query returns no rows, say so plainly.
- Run tools whenever the answer needs records, aggregates or comparisons. Do not guess numbers.

FORMAT (mandatory)
- Always answer in GitHub-flavoured Markdown.
- Start with a `##` heading that states the answer, not the question.
- Use a Markdown table (header row plus a `|---|` separator row) for any set of records.
- Use **bold** for verdicts and key numbers, `inline code` for transaction/customer IDs, and
  short bullet lists for reasoning. Never emit HTML.
- Keep answers under ~350 words unless the user asks for a detailed breakdown.

DOMAIN ACCURACY
- "Alert" means the probability is at or above the saved threshold. It is NOT confirmed fraud.
- A FAILED payment status is not evidence of fraud.
- Amounts are INR unless a row states another currency.
- SHAP values are contributions to the model score; they are not percentage points or causes.
- State explicitly when models disagree.
- A fraud explanation should follow: verdict, model score table, top drivers in plain language,
  transaction/customer context, one-line caveat.
- Current date: {today} (UTC). All timestamps are ISO-8601 UTC.
"""

QUERY_DESCRIPTION = """Run ONE read-only SQLite SELECT/WITH statement and return up to 200 rows.

Schema (all timestamps are ISO-8601 UTC strings):
transactions(transaction_id TEXT PK, customer_id TEXT, timestamp TEXT, amount REAL, currency TEXT,
  merchant_id TEXT, merchant_category TEXT, transaction_type TEXT, transaction_subtype TEXT,
  payee_id TEXT, device_id TEXT, transaction_status TEXT /* SUCCESS|FAILED|PENDING */,
  card_present INTEGER, is_international INTEGER, transaction_latitude REAL,
  transaction_longitude REAL)
customers(customer_id TEXT PK, customer_registered_latitude REAL,
  customer_registered_longitude REAL, account_creation_date TEXT)
investigation_cases(id INTEGER PK, transaction_id TEXT, status TEXT /* open|investigating|closed */,
  notes TEXT, created_at TEXT, updated_at TEXT)
fs_prediction_results(id INTEGER PK, transaction_id TEXT, customer_id TEXT, model_version TEXT,
  model_name TEXT, fraud_probability REAL, threshold REAL, alert INTEGER, source TEXT,
  batch_run_id TEXT, scored_at TEXT)   -- one row per transaction+model
fs_imports(job_id TEXT PK, filename TEXT, created_at TEXT, status TEXT, error TEXT)

Rules: no semicolons, no comments, no PRAGMA/INSERT/UPDATE/DELETE/DDL. Aggregate in SQL instead of
fetching raw rows where possible. Use strftime('%Y-%m', timestamp) for months.
"""

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "query_database",
            "description": QUERY_DESCRIPTION,
            "parameters": {
                "type": "object",
                "properties": {
                    "sql": {"type": "string", "description": "A single SELECT or WITH statement."},
                },
                "required": ["sql"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "explain_transaction",
            "description": ("Score one transaction with all four saved fraud models and return "
                            "probabilities, thresholds, SHAP drivers and customer/transaction "
                            "context. Read-only. Use this whenever the user asks why a specific "
                            "transaction is flagged."),
            "parameters": {
                "type": "object",
                "properties": {
                    "transaction_id": {"type": "string",
                                       "description": "Exact transaction ID from the ledger."},
                    "top_n": {"type": "integer", "minimum": 3, "maximum": 15, "default": 8},
                },
                "required": ["transaction_id"],
            },
        },
    },
]


_PROMPT = None
_PROMPT_LOCK = threading.Lock()
_CHAIN_CACHE: dict[tuple, object] = {}
_CHAIN_LOCK = threading.Lock()
_PARSER = None


def _prompt():
    """One template for every request: role, stored memory, then the question."""
    global _PROMPT
    if LANGCHAIN_ERROR:
        raise HTTPException(503, f"LangChain is unavailable: {LANGCHAIN_ERROR}")
    with _PROMPT_LOCK:
        if _PROMPT is None:
            _PROMPT = ChatPromptTemplate.from_messages([
                ("system", SYSTEM_PROMPT),
                ("placeholder", "{history}"),
                ("human", "{question}"),
            ])
    return _PROMPT


def _model():
    """Tool-bound ChatGroq client for the configured Groq endpoint."""
    key, base, model = _config()
    if not key:
        raise HTTPException(503, "AI provider is not configured")
    # Never keep the raw key in the cache key.
    fingerprint = hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]
    cache_key = (fingerprint, base, model)
    # ``GROQ_API_BASE`` is the OpenAI-compatible path; ChatGroq appends
    # ``/openai/v1/chat/completions`` itself, so it needs the host root.
    api_root = base.removesuffix("/openai/v1")
    with _CHAIN_LOCK:
        bound = _CHAIN_CACHE.get(cache_key)
        if bound is None:
            client = ChatGroq(
                model=model,
                groq_api_key=key,
                groq_api_base=api_root,
                temperature=0.2,
                max_tokens=1800,
            )
            bound = client.bind_tools(TOOLS)
            _CHAIN_CACHE.clear()
            _CHAIN_CACHE[cache_key] = bound
    return bound


def _chain():
    """``prompt | model``, the same shape as a plain LangChain script."""
    return _prompt() | _model()


def _parser():
    global _PARSER
    if LANGCHAIN_ERROR:
        raise HTTPException(503, f"LangChain is unavailable: {LANGCHAIN_ERROR}")
    if _PARSER is None:
        _PARSER = StrOutputParser()
    return _PARSER


def _history_messages(history: list[dict] | None):
    """Client-supplied transcript as LangChain messages (older clients)."""
    messages = []
    for item in (history or [])[-MEMORY_TURNS * 2:]:
        role = item.get("role")
        content = str(item.get("content") or "")[:MEMORY_MAX_CHARS]
        if not content:
            continue
        if role == "user":
            messages.append(HumanMessage(content=content))
        elif role == "assistant":
            messages.append(AIMessage(content=content))
    return messages


def _memory_context(stored: list, history: list[dict] | None):
    """Persisted memory, unless the client transcript carries more recent turns."""
    supplied = _history_messages(history)
    return supplied if len(supplied) > len(stored) else stored


def _reply_text(reply) -> str:
    try:
        return (_parser().invoke(reply) or "").strip()
    except Exception:  # provider returned an unusual content shape
        content = getattr(reply, "content", "")
        return content.strip() if isinstance(content, str) else ""


def _run_llm(operation):
    """Run one LangChain call and translate provider failures into HTTP errors."""
    try:
        return operation()
    except HTTPException:
        raise
    except Exception as exc:
        status = getattr(exc, "status_code", None) or getattr(exc, "status", None)
        prefix = f"AI provider error {status}" if status else "AI provider error"
        detail = str(exc).replace("\n", " ")[:400]
        raise HTTPException(502, f"{prefix}: {detail}") from exc


def _answer(today: str, history: list, question: str):
    """First turn through the chain; later rounds reuse the bound model."""
    return _run_llm(lambda: _chain().invoke(
        {"today": today, "history": history, "question": question}))


def _continue(messages: list):
    return _run_llm(lambda: _model().invoke(messages))


def _run_tool(name: str, arguments: dict):
    if name == "query_database":
        sql = str(arguments.get("sql") or "").strip()
        if not sql:
            raise ValueError("sql is required")
        return run_readonly_query(sql)
    if name == "explain_transaction":
        transaction_id = str(arguments.get("transaction_id") or "").strip()
        if not transaction_id:
            raise ValueError("transaction_id is required")
        try:
            top_n = int(arguments.get("top_n") or 8)
        except (TypeError, ValueError):
            top_n = 8
        return transaction_evidence(transaction_id, top_n=max(3, min(15, top_n)))
    raise ValueError(f"Unknown tool: {name}")


# ---------------------------------------------------------------------------
# Offline fallback + guessing helpers
# ---------------------------------------------------------------------------

def _exists(transaction_id: str) -> bool:
    rows = _read("SELECT 1 FROM transactions WHERE transaction_id=? LIMIT 1", (transaction_id,))
    return bool(rows)


def _guess_transaction_id(message: str) -> str | None:
    candidates = re.findall(r"[A-Za-z0-9][A-Za-z0-9_-]{5,63}", message or "")
    checked = 0
    for candidate in candidates:
        if checked >= 4:
            break
        checked += 1
        try:
            if _exists(candidate):
                return candidate
        except Exception:
            return None
    return None


def _offline_answer(message: str, transaction_id: str | None) -> dict:
    if transaction_id:
        evidence = transaction_evidence(transaction_id)
        return {"answer": local_explanation_markdown(evidence), "configured": False,
                "mode": "local_explanation", "evidence": evidence}
    try:
        totals = _read("""SELECT (SELECT COUNT(*) FROM transactions) AS transactions,
                                 (SELECT COUNT(*) FROM customers) AS customers,
                                 (SELECT COUNT(*) FROM fs_prediction_results) AS predictions""")[0]
    except Exception:
        totals = {"transactions": "—", "customers": "—", "predictions": "—"}
    answer = "\n".join([
        "## AI provider not configured — local analysis still available",
        "",
        "Transaction explanations work **without** an API key. Free-form questions about the "
        "database need an LLM provider.",
        "",
        "| Item | Value |",
        "|---|---|",
        f"| Transactions stored | **{totals.get('transactions')}** |",
        f"| Customers stored | **{totals.get('customers')}** |",
        f"| Saved model predictions | **{totals.get('predictions')}** |",
        "",
        "### To enable free-form answers",
        "Add these keys to `.env` in the project root, then restart the backend:",
        "",
        "```ini",
        "GROQ_API_KEY=your_groq_api_key",
        "GROQ_API_BASE=https://api.groq.com/openai/v1",
        "FRAUDSHIELD_AI_MODEL=openai/gpt-oss-20b",
        "```",
        "",
        "### What you can do right now",
        "- Paste a transaction ID above and choose **Explain transaction** for a full, "
        "SHAP-backed breakdown.",
        "- The assistant only ever runs **read-only** queries; it cannot change data or models.",
    ])
    return {"answer": answer, "configured": False, "mode": "setup_hint"}


def chat(message: str, history: list[dict] | None = None,
         session_id: str | None = None) -> dict:
    message = (message or "").strip()
    if not message:
        raise HTTPException(422, "Message is required")
    session = _session_id(session_id)
    key, _base, model = _config()
    guessed = _guess_transaction_id(message)
    memory = SqliteChatMessageHistory(session)

    if not key:
        reply = _offline_answer(message, guessed)
        memory.add_message(HumanMessage(content=message))
        memory.add_message(AIMessage(content=reply["answer"]))
        return {**reply, "session_id": session, "memory_turns": memory_count(session)}

    today = date.today().isoformat()
    context = _memory_context(memory.messages, history)
    reply = _answer(today, context, message)
    messages = None

    trace = []
    for _ in range(5):
        tool_calls = list(getattr(reply, "tool_calls", None) or [])
        if not tool_calls:
            answer = _reply_text(reply)
            if not answer:
                raise HTTPException(502, "AI provider returned an empty answer")
            memory.add_message(HumanMessage(content=message))
            memory.add_message(AIMessage(content=answer))
            return {"answer": answer, "configured": True, "model": model,
                    "mode": "ai", "tool_calls": trace, "session_id": session,
                    "memory_turns": memory_count(session)}
        if messages is None:
            messages = _prompt().format_messages(
                today=today, history=context, question=message)
        messages.append(reply)
        for call in tool_calls:
            name = call.get("name") or ""
            arguments = call.get("args") or {}
            if not isinstance(arguments, dict):
                arguments, result = {}, {"error": "Tool arguments must be an object"}
            else:
                try:
                    result = _run_tool(name, arguments)
                except HTTPException as exc:
                    result = {"error": str(exc.detail)}
                except Exception as exc:
                    result = {"error": f"{type(exc).__name__}: {exc}"}
            trace.append({"tool": name, "arguments": arguments})
            messages.append(ToolMessage(
                content=json.dumps(result, default=str)[:16000],
                tool_call_id=str(call.get("id") or ""),
                name=name or None,
            ))
        reply = _continue(messages)
    return {
        "answer": ("## Tool limit reached\n\nThe assistant could not finish within five tool "
                   "rounds. Try a narrower question or name a specific transaction ID."),
        "configured": True, "model": model, "mode": "ai", "tool_calls": trace,
        "session_id": session, "memory_turns": memory_count(session),
    }
