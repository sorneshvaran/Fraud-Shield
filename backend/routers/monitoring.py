"""FraudShield monitoring API: database, model, and saved retrospective drift results."""

import json
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd
from fastapi import APIRouter

from backend.database import get_connection
from backend.services.drift_service import HISTORY_FILE, get_automatic_status
from backend.services.prediction_service import artifact

router = APIRouter(prefix="/monitoring", tags=["Monitoring"])

BASE_DIR = Path(__file__).resolve().parent.parent.parent
from backend.database import DEFAULT_DB, database_path

# Retrospective reports belong to the active database environment.
REPORT_DIR = (database_path().parent / "monitoring" / "retrospective"
              if database_path() != DEFAULT_DB.resolve()
              else BASE_DIR / "reports" / "fraud_intelligence")
DRIFT_REPORT = REPORT_DIR / "drift_report.csv"
DRIFT_METADATA = REPORT_DIR / "drift_metadata.json"
DRIFT_DETAILS = REPORT_DIR / "drift_group_details.csv"


def _drift_result():
    """Read saved drift analysis without triggering a costly recalculation."""
    if not DRIFT_REPORT.is_file():
        return {
            "status": "not_evaluated",
            "message": "No saved drift report found. Run run_drift_monitoring() first.",
            "source": "saved_retrospective_report",
        }

    try:
        report = pd.read_csv(DRIFT_REPORT)
        required = {"feature", "psi", "status"}
        if not required.issubset(report.columns) or report.empty:
            raise ValueError("Drift report is empty or missing required columns")

        report = report.copy()
        report["psi"] = pd.to_numeric(report["psi"], errors="coerce")
        report["status"] = report["status"].astype(str).str.strip()
        allowed = {"Low", "Moderate", "High", "Not evaluated"}
        if not report["status"].isin(allowed).all():
            raise ValueError("Drift report contains unknown status values")
        if ((report["psi"].dropna() < 0).any()
                or (~report["psi"].dropna().map(lambda x: x < float("inf"))).any()):
            raise ValueError("Drift report contains invalid PSI values")
        if (report["status"].eq("Not evaluated") != report["psi"].isna()).any():
            raise ValueError("Drift report PSI values do not match evaluation statuses")
        if report["feature"].isna().any() or report["feature"].duplicated().any():
            raise ValueError("Drift report has missing or duplicate feature names")

        high = int(report["status"].eq("High").sum())
        moderate = int(report["status"].eq("Moderate").sum())
        low = int(report["status"].eq("Low").sum())
        unevaluated = int(report["status"].eq("Not evaluated").sum())

        overall = (
            "high_drift" if high else
            "moderate_drift" if moderate else
            "partially_evaluated" if unevaluated else
            "low_drift"
        )

        features = [
            {
                "feature": str(row.feature),
                "psi": None if pd.isna(row.psi) else float(row.psi),
                "status": str(row.status),
            }
            for row in report.itertuples(index=False)
        ]

        result = {
            "status": overall,
            "features_monitored": len(features),
            "features_evaluated": len(features) - unevaluated,
            "high_drift_features": high,
            "moderate_drift_features": moderate,
            "low_drift_features": low,
            "not_evaluated_features": unevaluated,
            "features": features,
            "source": "saved_retrospective_report",
            "report_modified_at": datetime.fromtimestamp(
                DRIFT_REPORT.stat().st_mtime, tz=UTC
            ).isoformat(),
            "message": "Historical reference-versus-later-period drift results; not live monitoring.",
            "group_details_available": DRIFT_DETAILS.is_file(),
        }
        if DRIFT_METADATA.is_file():
            try:
                metadata = json.loads(DRIFT_METADATA.read_text(encoding="utf-8"))
                if isinstance(metadata, dict):
                    result["metadata"] = metadata
            except (OSError, ValueError):
                result["metadata_warning"] = "Saved drift metadata could not be read."
        return result
    except (OSError, ValueError, TypeError, pd.errors.ParserError) as exc:
        return {
            "status": "report_invalid",
            "message": f"Saved drift report could not be validated: {exc}",
            "source": "saved_retrospective_report",
        }


@router.get("/status")
def status():
    with get_connection() as connection:
        transactions = connection.execute(
            "SELECT COUNT(*) FROM transactions"
        ).fetchone()[0]
        customers = connection.execute(
            "SELECT COUNT(*) FROM customers"
        ).fetchone()[0]

    model = artifact()
    automatic = get_automatic_status()
    return {
        "database": {
            "transactions": transactions,
            "customers": customers,
        },
        "model": {
            "name": model.get("model_name"),
            "threshold": model["threshold"],
            "validation_average_precision": model.get("validation_average_precision"),
        },
        "drift": automatic.get("historical") or {"status":"not_evaluated","message":"Waiting for subsequent evaluated imports against the initial reference."},
        "automatic_drift": automatic,
        "note": (
            "Validation AP comes from the saved training artifact, not live performance. "
            "Historical drift and automatic new-data drift are reported separately."
        ),
    }


@router.get("/history")
def monitoring_history(limit: int = 25):
    """Read-only recent automatic drift evaluations, newest first."""
    from collections import deque

    from fastapi import HTTPException

    if not 1 <= limit <= 100:
        raise HTTPException(status_code=422, detail="limit must be between 1 and 100")
    total = 0
    recent = deque(maxlen=limit)
    try:
        with (HISTORY_FILE.open("r", encoding="utf-8") if HISTORY_FILE.exists() else __import__("io").StringIO("")) as handle:
            for line in handle:
                if not line.strip():
                    continue
                total += 1
                recent.append(json.loads(line))
    except (OSError, ValueError, TypeError) as exc:
        raise HTTPException(status_code=503, detail=f"Monitoring history unavailable: {exc}") from exc
    from backend.services.drift_service import _setup
    with get_connection() as conn:
        _setup(conn)
        where = "WHERE json_extract(result_json,'$.status') != 'legacy_migrated'"
        total += conn.execute('SELECT COUNT(*) FROM fs_adaptive_drift '+where).fetchone()[0]
        rows = conn.execute('SELECT result_json FROM fs_adaptive_drift '+where+' ORDER BY rowid DESC LIMIT ?', (limit,)).fetchall()
    for row in reversed(rows):
        recent.append(json.loads(row[0]))
    return {"data": list(reversed(recent)), "total_records": total,
            "source": "automatic_monitoring_history"}
