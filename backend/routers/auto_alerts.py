"""Read-only fraud alert queue and automatic scoring status."""
from fastapi import APIRouter, Query

from backend.database import get_connection
from backend.services import auto_scoring, model_registry
from backend.services.prediction_history import initialize

router = APIRouter(prefix='/predictions', tags=['Fraud alerts'])

@router.get('/auto/status')
def auto_status():
    return {'jobs':auto_scoring.status()}

@router.post('/auto/resume')
def auto_resume():
    auto_scoring.start()
    return {'status':'started_or_running'}

@router.get('/alerts')
def alerts(page:int=Query(1,ge=1), page_size:int=Query(20,ge=1,le=100), search:str='', import_id:str='', model_version:str=''):
    initialize()
    version=model_version or model_registry.active_version()
    search=search.strip()
    where=['p.alert=1','p.model_version=?']
    args=[version]
    if search:
        where.append('(p.transaction_id LIKE ? OR p.customer_id LIKE ?)')
        args.extend([f'%{search}%',f'%{search}%'])
    if import_id:
        where.append('a.job_id=?')
        args.append(import_id)
    condition=' AND '.join(where)
    with get_connection() as c:
        auto_scoring.setup()
        total=c.execute(f'''SELECT COUNT(*) FROM fs_prediction_results p
            LEFT JOIN fs_auto_predictions a ON a.transaction_id=p.transaction_id AND p.source='automatic_import'
            WHERE {condition}''',args).fetchone()[0]
        rows=c.execute(f'''SELECT p.transaction_id,p.customer_id,p.fraud_probability,p.threshold,
          p.model_name,p.model_version,p.scored_at,t.amount,t.timestamp,t.merchant_category,a.job_id AS import_id
          FROM fs_prediction_results p JOIN transactions t ON t.transaction_id=p.transaction_id
          LEFT JOIN fs_auto_predictions a ON a.transaction_id=p.transaction_id AND p.source='automatic_import'
          WHERE {condition} ORDER BY p.fraud_probability DESC,p.scored_at DESC
          LIMIT ? OFFSET ?''',args+[page_size,(page-1)*page_size]).fetchall()
    return {'data':[dict(r) for r in rows], 'pagination':{'page':page,'page_size':page_size,'total_records':total,'total_pages':(total+page_size-1)//page_size}}
