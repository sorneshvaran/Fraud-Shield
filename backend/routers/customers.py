from fastapi import APIRouter, HTTPException, Query

from backend.database import get_connection

router=APIRouter(prefix='/customers',tags=['Customers'])
@router.get('/{customer_id}')
def profile(customer_id:str):
    with get_connection() as c:
        row=c.execute('SELECT * FROM customers WHERE customer_id=?',(customer_id,)).fetchone()
        if not row: raise HTTPException(404,'Customer not found')
        stats=c.execute('''SELECT COUNT(*) n, AVG(amount) avg_amount, SUM(amount) total_amount,
            MIN(timestamp) first_transaction, MAX(timestamp) last_transaction,
            SUM(CASE WHEN transaction_status='FAILED' THEN 1 ELSE 0 END) failed_count
            FROM transactions WHERE customer_id=?''',(customer_id,)).fetchone()
    return {'customer':dict(row),'statistics':dict(stats)}
@router.get('/{customer_id}/transactions')
def history(customer_id:str,page:int=Query(1,ge=1),page_size:int=Query(25,ge=1,le=100)):
    with get_connection() as c:
        if not c.execute('SELECT 1 FROM customers WHERE customer_id=?',(customer_id,)).fetchone():
            raise HTTPException(404,'Customer not found')
        rows=c.execute('''SELECT transaction_id,customer_id,timestamp,amount,transaction_status,
            merchant_category,merchant_id,payee_id FROM transactions WHERE customer_id=?
            ORDER BY timestamp DESC, transaction_id DESC LIMIT ? OFFSET ?''',
            (customer_id,page_size,(page-1)*page_size)).fetchall()
    return {'customer_id':customer_id,'page':page,'page_size':page_size,'data':[dict(r) for r in rows]}
