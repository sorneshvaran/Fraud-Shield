from pydantic import BaseModel, Field


class Transaction(BaseModel):
    transaction_id: str
    customer_id: str
    timestamp: str
    amount: float
    currency: str | None = None
    merchant_id: str | None = None
    merchant_category: str | None = None
    transaction_type: str | None = None
    transaction_subtype: str | None = None
    payee_id: str | None = None
    device_id: str | None = None
    transaction_status: str | None = None
    card_present: bool | None = None
    is_international: bool | None = None
    transaction_latitude: float | None = None
    transaction_longitude: float | None = None
    fraud_assessment: None = None  # Not scored in this version; never infer risk from labels.

class Pagination(BaseModel):
    page: int = Field(ge=1)
    page_size: int = Field(ge=1)
    total_records: int = Field(ge=0)
    total_pages: int = Field(ge=0)

class TransactionPage(BaseModel):
    data: list[Transaction]
    pagination: Pagination

class ErrorDetail(BaseModel):
    code: str
    message: str

class ErrorResponse(BaseModel):
    error: ErrorDetail
