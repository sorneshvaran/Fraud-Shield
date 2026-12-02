from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, Query

from backend.schemas.transaction import ErrorResponse, Transaction, TransactionPage
from backend.services.transaction_service import get_transaction, list_transactions

router = APIRouter(prefix="/transactions", tags=["Transactions"])

def iso_utc(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        raise HTTPException(status_code=422, detail="Date filters must include timezone information")
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")

@router.get("", response_model=TransactionPage)
def transactions(
    transaction_id: str | None = None,
    customer_id: str | None = None,
    start_date: datetime | None = None,
    end_date: datetime | None = None,
    min_amount: float | None = Query(None, ge=0),
    max_amount: float | None = Query(None, ge=0),
    transaction_status: str | None = None,
    merchant_category: str | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
    sort_by: str = Query("timestamp", pattern="^(timestamp|amount|transaction_id|customer_id)$"),
    sort_order: str = Query("desc", pattern="^(asc|desc)$"),
):
    if min_amount is not None and max_amount is not None and min_amount > max_amount:
        raise HTTPException(400, detail="min_amount must be <= max_amount")
    if start_date and end_date and start_date > end_date:
        raise HTTPException(400, detail="start_date must be <= end_date")
    return list_transactions(transaction_id=transaction_id, customer_id=customer_id,
        start_date=iso_utc(start_date), end_date=iso_utc(end_date),
        min_amount=min_amount, max_amount=max_amount,
        transaction_status=transaction_status, merchant_category=merchant_category,
        page=page, page_size=page_size, sort_by=sort_by, sort_order=sort_order)

@router.get("/{transaction_id}", response_model=Transaction, responses={404: {"model": ErrorResponse}})
def transaction_detail(transaction_id: str):
    result = get_transaction(transaction_id)
    if result is None:
        raise HTTPException(status_code=404, detail="Transaction not found")
    return result
