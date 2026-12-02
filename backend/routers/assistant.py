"""AI assistant endpoints. Read-only over business data: no imports or model changes.

The only write is the chat's own memory table (``fs_assistant_memory``), one row per turn
for the browser session that asked the question.
"""
from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from backend.services import assistant

router = APIRouter(prefix="/assistant", tags=["AI assistant"])


class HistoryItem(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(max_length=8000)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    history: list[HistoryItem] = Field(default_factory=list)
    session_id: str = Field(default="default", min_length=1, max_length=64,
                            pattern=r"^[A-Za-z0-9_-]+$")


@router.get("/status")
def assistant_status():
    return assistant.status()


@router.get("/flagged")
def flagged_transactions(limit: int = Query(200, ge=1, le=500)):
    """Transactions with a saved model alert, ready for one-click explanations."""
    try:
        return assistant.flagged_transactions(limit)
    except Exception as exc:
        raise HTTPException(
            503, f"Flagged transactions unavailable: {type(exc).__name__}: {exc}") from exc


@router.get("/explain/{transaction_id}")
def explain_transaction(transaction_id: str, top_n: int = Query(8, ge=3, le=15)):
    """Deterministic Markdown explanation; no AI provider required."""
    try:
        evidence = assistant.transaction_evidence(transaction_id, top_n=top_n)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(503, f"Explanation unavailable: {type(exc).__name__}: {exc}") from exc
    return {
        "transaction_id": evidence["transaction"]["transaction_id"],
        "alerting_models": evidence["alerting_models"],
        "model_disagreement": evidence["model_disagreement"],
        "markdown": assistant.local_explanation_markdown(evidence),
        "evidence": evidence,
    }


@router.post("/chat")
def assistant_chat(payload: ChatRequest):
    try:
        return assistant.chat(payload.message,
                              [item.model_dump() for item in payload.history],
                              session_id=payload.session_id)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(500, f"Assistant failed: {type(exc).__name__}: {exc}") from exc


@router.delete("/memory/{session_id}")
def clear_assistant_memory(session_id: str):
    """Forget the stored conversation for this browser session."""
    try:
        return assistant.clear_memory(session_id)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(500, f"Memory could not be cleared: {type(exc).__name__}: {exc}") from exc
