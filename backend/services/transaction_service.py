import math

from backend.database import get_connection

ALLOWED_SORT = {"timestamp", "amount", "transaction_id", "customer_id"}

def _to_transaction(row):
    record = dict(row)
    record.pop("raw_json", None)
    for key in ("card_present", "is_international"):
        if record[key] is not None:
            record[key] = bool(record[key])
    record["fraud_assessment"] = None
    return record

def list_transactions(*, page=1, page_size=25, transaction_id=None, customer_id=None,
                      start_date=None, end_date=None, min_amount=None, max_amount=None,
                      transaction_status=None, merchant_category=None,
                      sort_by="timestamp", sort_order="desc"):
    if sort_by not in ALLOWED_SORT or sort_order not in ("asc", "desc"):
        raise ValueError("Unsupported sorting option")
    conditions, params = [], []
    for col, value in (("transaction_id", transaction_id), ("customer_id", customer_id),
                       ("transaction_status", transaction_status), ("merchant_category", merchant_category)):
        if value is not None:
            conditions.append(f"{col} = ?")
            params.append(value)
    for op, col, value in ((">=", "timestamp", start_date), ("<=", "timestamp", end_date),
                           (">=", "amount", min_amount), ("<=", "amount", max_amount)):
        if value is not None:
            conditions.append(f"{col} {op} ?")
            params.append(value)
    where = " WHERE " + " AND ".join(conditions) if conditions else ""
    with get_connection() as conn:
        total = conn.execute("SELECT COUNT(*) FROM transactions" + where, params).fetchone()[0]
        rows = conn.execute(
            "SELECT * FROM transactions" + where + f" ORDER BY {sort_by} {sort_order.upper()}, transaction_id ASC LIMIT ? OFFSET ?",
            [*params, page_size, (page-1)*page_size]
        ).fetchall()
    return {"data": [_to_transaction(row) for row in rows],
            "pagination": {"page": page, "page_size": page_size,
                           "total_records": total, "total_pages": math.ceil(total/page_size)}}

def get_transaction(transaction_id: str):
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM transactions WHERE transaction_id = ?", (transaction_id,)).fetchone()
    return _to_transaction(row) if row else None
