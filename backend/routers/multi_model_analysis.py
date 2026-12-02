"""On-demand four-model analysis independent of batch activation."""
from fastapi import APIRouter
from pydantic import BaseModel, Field

from backend.services.multi_model_analysis import analyze

router = APIRouter(prefix='/transactions', tags=['Multi-model transaction analysis'])

class AnalysisRequest(BaseModel):
    transaction_id: str = Field(min_length=1, max_length=128)
    explain: bool = True
    top_n: int = Field(default=10, ge=1, le=30)

@router.post('/analyze')
def analyze_transaction(payload: AnalysisRequest):
    return analyze(payload.transaction_id, explain=payload.explain, top_n=payload.top_n)

