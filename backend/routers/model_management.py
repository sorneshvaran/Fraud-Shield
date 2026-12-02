"""Saved model listing and explicit model activation; no retraining endpoints."""
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend.services import model_registry

router = APIRouter(prefix="/models", tags=["Model management"])

class Activation(BaseModel):
    approved: bool
    reason: str = Field(min_length=8, max_length=500)

@router.get("")
def versions():
    try:
        return model_registry.list_models()
    except Exception as exc:
        raise HTTPException(503, f"Model registry unavailable: {type(exc).__name__}") from exc

@router.post("/{version}/activate")
def activate(version: str, request: Activation):
    try:
        return model_registry.activate(version, request.approved, request.reason)
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(422, str(exc)) from exc
    except Exception as exc:
        raise HTTPException(503, f"Model activation unavailable: {type(exc).__name__}") from exc
