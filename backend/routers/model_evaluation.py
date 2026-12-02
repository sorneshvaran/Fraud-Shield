"""Isolated API endpoints for model comparisons on the master database."""
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend.services import model_evaluation

router = APIRouter(prefix='/model-evaluations', tags=['Model evaluations'])

class EvaluationRequest(BaseModel):
    versions: list[str] = Field(min_length=1,max_length=12)
    sample_size: int | None = Field(default=None,ge=1)

@router.post('',status_code=202)
def start(request: EvaluationRequest):
    try:
        return model_evaluation.start(request.versions, request.sample_size)
    except (ValueError,FileNotFoundError) as exc:
        raise HTTPException(422,str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(409,str(exc)) from exc

@router.get('')
def list_runs():
    return {'runs':model_evaluation.runs()}

@router.get('/dataset-size')
def get_dataset_size():
    return {'total_transactions':model_evaluation.dataset_size()}

@router.get('/{run_id}')
def get_report(run_id: str):
    try:
        return model_evaluation.report(run_id)
    except KeyError as exc:
        raise HTTPException(404,'Evaluation run not found') from exc

@router.post('/{run_id}/cancel')
def cancel_run(run_id: str):
    try:
        return model_evaluation.cancel(run_id)
    except KeyError as exc:
        raise HTTPException(404, 'Evaluation run not found') from exc
