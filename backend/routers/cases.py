from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from backend.database import get_connection

router=APIRouter(prefix='/cases',tags=['Investigation cases'])
VALID={'open','investigating','closed'}
class CaseCreate(BaseModel):
    transaction_id:str=Field(min_length=1)
    notes:str=Field(default='',max_length=4000)
class CaseUpdate(BaseModel):
    status:str
    notes:str|None=None

def now():return datetime.now(UTC).isoformat().replace('+00:00','Z')
@router.post('',status_code=201)
def create_case(payload:CaseCreate):
    with get_connection() as c:
        if not c.execute('SELECT 1 FROM transactions WHERE transaction_id=?',(payload.transaction_id,)).fetchone():
            raise HTTPException(404,'Transaction not found')
        try:
            cur=c.execute('''INSERT INTO investigation_cases(transaction_id,status,notes,created_at,updated_at)
                VALUES (?,'open',?,?,?)''',(payload.transaction_id,payload.notes,now(),now()))
        except Exception as exc:
            if 'UNIQUE constraint failed' in str(exc): raise HTTPException(409,'Case already exists') from exc
            raise
        row=c.execute('SELECT * FROM investigation_cases WHERE id=?',(cur.lastrowid,)).fetchone()
    return dict(row)
@router.get('')
def list_cases(status:str|None=None,limit:int=Query(50,ge=1,le=100),offset:int=Query(0,ge=0)):
    if status and status not in VALID:raise HTTPException(422,'Invalid status')
    with get_connection() as c:
        rows=c.execute('''SELECT * FROM investigation_cases WHERE (? IS NULL OR status=?)
            ORDER BY updated_at DESC, id DESC LIMIT ? OFFSET ?''',(status,status,limit,offset)).fetchall()
    return {'data':[dict(r) for r in rows]}
@router.get('/{case_id}')
def get_case(case_id:int):
    with get_connection() as c:row=c.execute('SELECT * FROM investigation_cases WHERE id=?',(case_id,)).fetchone()
    if not row:raise HTTPException(404,'Case not found')
    return dict(row)
@router.patch('/{case_id}')
def update_case(case_id:int,payload:CaseUpdate):
    if payload.status not in VALID:raise HTTPException(422,'Invalid status')
    if payload.notes is not None and len(payload.notes)>4000:raise HTTPException(422,'Notes too long')
    with get_connection() as c:
        if not c.execute('SELECT 1 FROM investigation_cases WHERE id=?',(case_id,)).fetchone():
            raise HTTPException(404,'Case not found')
        c.execute('''UPDATE investigation_cases SET status=?, notes=COALESCE(?,notes), updated_at=?
            WHERE id=?''',(payload.status,payload.notes,now(),case_id))
        row=c.execute('SELECT * FROM investigation_cases WHERE id=?',(case_id,)).fetchone()
    return dict(row)
