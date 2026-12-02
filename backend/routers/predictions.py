"""Model-isolated operational scoring and batch processing."""
import math
from threading import Event, Lock, Thread
from uuid import uuid4

import pandas as pd
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend.database import get_connection
from backend.services import model_registry
from backend.services.prediction_history import initialize, save
from backend.services.prediction_service import make_features, predict

router=APIRouter(prefix='/predictions',tags=['Fraud prediction'])

class PredictionRequest(BaseModel):
    transaction_id:str=Field(min_length=1)

@router.post('')
def score(payload:PredictionRequest):
    result=predict(payload.transaction_id)
    initialize()
    with get_connection() as c:
        save(c,result,'single',overwrite=True)
    return result


def _version(version):
    v=version or model_registry.active_version()
    try: model_registry.load(v)
    except (ValueError,FileNotFoundError) as exc: raise HTTPException(422,str(exc)) from exc
    return v

@router.get('/customer-summary')
def customer_summary(model_version:str|None=None):
    v=_version(model_version)
    initialize()
    with get_connection() as c:
        row=c.execute('''SELECT COUNT(*) scored_customers,
          COALESCE(SUM(has_alert),0) flagged_customers,
          COALESCE(SUM(1-has_alert),0) no_alert_customers
          FROM (SELECT customer_id,MAX(alert) has_alert FROM fs_prediction_results
          WHERE model_version=? GROUP BY customer_id)''',(v,)).fetchone()
        count=c.execute('SELECT COUNT(*) FROM fs_prediction_results WHERE model_version=?',(v,)).fetchone()[0]
    return {**dict(row),'scored_transactions':count,'model_version':v,
            'note':'Results for this model only; alerts are not confirmed fraud.'}

@router.get('/model')
def model_metadata():
    v,b=model_registry.active_bundle()
    return {'model_name':b.get('model_name'),'model_version':v,'features':b['features'],
            'feature_count':len(b['features']),'threshold':b['threshold'],
            'validation_average_precision':b.get('validation_average_precision'),
            'alert_budget':b.get('alert_budget')}

@router.get('/history/transaction/{transaction_id}')
def transaction_history(transaction_id:str):
    initialize()
    with get_connection() as c:
        rows=c.execute('SELECT * FROM fs_prediction_results WHERE transaction_id=? ORDER BY scored_at DESC,id DESC',(transaction_id,)).fetchall()
        legacy=[]
        if c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='model_predictions'").fetchone():
            legacy=[dict(r) for r in c.execute('SELECT * FROM model_predictions WHERE transaction_id=?',(transaction_id,)).fetchall()]
    return {'transaction_id':transaction_id,'predictions':[dict(r) for r in rows],
            'legacy_unverified':legacy,'note':'Legacy records have no verified model version.'}

@router.get('/history/customer/{customer_id}')
def customer_history(customer_id:str):
    initialize()
    with get_connection() as c:
        rows=c.execute('''SELECT model_version,model_name,COUNT(*) assessed_transactions,
            SUM(alert) flagged_transactions,MAX(fraud_probability) highest_probability,
            MAX(scored_at) latest_scored_at FROM fs_prediction_results
            WHERE customer_id=? GROUP BY model_version,model_name ORDER BY model_version''',(customer_id,)).fetchall()
    return {'customer_id':customer_id,'models':[dict(r) for r in rows]}

_batch_lock=Lock()
_batch_stop=Event()
_batch={'running':False,'processed':0,'total':0,'error':None,'finished':False,'model_version':None,'run_id':None}


def ensure_predictions_table(conn):
    # Compatibility hook used by auto_scoring. Never create or mutate legacy rows.
    initialize()


def _automatic_running():
    from backend.services import auto_scoring
    worker = auto_scoring._worker
    return bool(worker is not None and worker.is_alive())


def _automatic_pause_requested():
    from backend.services import auto_scoring
    return auto_scoring._pause.is_set()


def _status_for(v):
    initialize()
    with get_connection() as c:
        total=c.execute('SELECT COUNT(*) FROM transactions').fetchone()[0]
        done=c.execute('SELECT COUNT(*) FROM fs_prediction_results WHERE model_version=?',(v,)).fetchone()[0]
        last=c.execute('SELECT * FROM fs_prediction_batches WHERE model_version=? ORDER BY started_at DESC LIMIT 1',(v,)).fetchone()
    with _batch_lock:
        live=_batch['running'] and _batch['model_version']==v
        error=_batch['error'] if _batch['model_version']==v else (last['error'] if last else None)
        other=_batch['model_version'] if _batch['running'] and _batch['model_version']!=v else None
    return {'running':live,'automatic_running':_automatic_running(),'automatic_pausing':_automatic_running() and _automatic_pause_requested(),'processed':done,'total':total,'error':error,
            'finished':done>=total>0,'model_version':v,
            'run_id':last['run_id'] if last else None,'other_model_running':other,
            'status':'running' if live else (last['status'] if last else 'not_started')}


def _batch_worker(version,bundle,run_id):
    try:
        names=list(bundle['features'])
        model=bundle['model']
        threshold=float(bundle['threshold'])
        name=str(bundle.get('model_name',version))
        with get_connection() as c:
            customers=[r[0] for r in c.execute('SELECT customer_id FROM customers ORDER BY customer_id')]
        for cid in customers:
            if _batch_stop.is_set(): break
            with get_connection() as c:
                cr=c.execute('SELECT * FROM customers WHERE customer_id=?',(cid,)).fetchone()
                txrows=c.execute('SELECT * FROM transactions WHERE customer_id=? ORDER BY timestamp,transaction_id',(cid,)).fetchall()
                existing={r[0] for r in c.execute('SELECT transaction_id FROM fs_prediction_results WHERE customer_id=? AND model_version=?',(cid,version))}
            if not cr or not txrows: continue
            customer=dict(cr); txs=[dict(r) for r in txrows]
            import bisect
            stamps=[t['timestamp'] for t in txs]
            pending=[(tx,make_features(tx,customer,txs[:bisect.bisect_left(stamps,tx['timestamp'])]))
                     for tx in txs if tx['transaction_id'] not in existing]
            if not pending: continue
            frame=pd.DataFrame([{n:f[n] for n in names} for _,f in pending],columns=names)
            probabilities=model.predict_proba(frame)[:,1]
            with get_connection() as c:
                for (tx,_),prob in zip(pending,probabilities):
                    if not math.isfinite(float(prob)): continue
                    save(c,{'transaction_id':tx['transaction_id'],'customer_id':cid,
                            'model_version':version,'model_name':name,'fraud_probability':float(prob),
                            'threshold':threshold,'alert':float(prob)>=threshold},'batch',run_id)
        with get_connection() as c:
            c.execute('UPDATE fs_prediction_batches SET status=?,updated_at=CURRENT_TIMESTAMP,completed_at=CASE WHEN ? THEN CURRENT_TIMESTAMP ELSE completed_at END WHERE run_id=?',
                      ('paused' if _batch_stop.is_set() else 'completed',not _batch_stop.is_set(),run_id))
    except Exception as exc:
        error=f'{type(exc).__name__}: {exc}'
        with get_connection() as c:
            c.execute('UPDATE fs_prediction_batches SET status=?,error=?,updated_at=CURRENT_TIMESTAMP WHERE run_id=?',('failed',error[:800],run_id))
        with _batch_lock: _batch['error']=error
    finally:
        with _batch_lock: _batch['running']=False

@router.post('/batch/start')
def start_batch():
    with _batch_lock:
        if _batch['running']:
            raise HTTPException(409,'Another model batch is running; stop it before starting a different batch.')
        if _automatic_running():
            raise HTTPException(409,'Automatic scoring is active; wait until it finishes.')
        version,bundle=model_registry.active_bundle()
        initialize()
        with get_connection() as c:
            total=c.execute('SELECT COUNT(*) FROM transactions').fetchone()[0]
            done=c.execute('SELECT COUNT(*) FROM fs_prediction_results WHERE model_version=?',(version,)).fetchone()[0]
        if not total or done>=total:
            raise HTTPException(409,'No unscored transactions for the active model.')
        from backend.services import auto_scoring
        if auto_scoring.resume():
            resumed = True
        else:
            resumed = False
        if not resumed:
            with get_connection() as c:
                old=c.execute('SELECT run_id FROM fs_prediction_batches WHERE model_version=? ORDER BY started_at DESC LIMIT 1',(version,)).fetchone()
                run_id=old['run_id'] if old else uuid4().hex
                if not old:
                    c.execute('INSERT INTO fs_prediction_batches(run_id,model_version,model_name,status) VALUES (?,?,?,?)',
                              (run_id,version,str(bundle.get('model_name',version)),'running'))
                else:
                    c.execute('UPDATE fs_prediction_batches SET status=?,error=NULL,updated_at=CURRENT_TIMESTAMP WHERE run_id=?',('running',run_id))
            _batch_stop.clear()
            _batch.update(running=True,model_version=version,run_id=run_id,error=None,finished=False)
            Thread(target=_batch_worker,args=(version,bundle,run_id),daemon=True).start()
    return _status_for(version)

@router.post('/batch/stop')
def stop_batch():
    from backend.services import auto_scoring
    with _batch_lock:
        if _batch['running']:
            _batch_stop.set()
        elif _automatic_running():
            auto_scoring.pause()
    return batch_status()

@router.get('/batch/status')
def batch_status(model_version:str|None=None):
    return _status_for(_version(model_version))

@router.get('/batch/models')
def batch_models():
    initialize()
    with get_connection() as c:
        total=c.execute('SELECT COUNT(*) FROM transactions').fetchone()[0]
        rows=c.execute('''SELECT model_version,COUNT(*) scored_transactions,SUM(alert) alerts,
                          COUNT(DISTINCT customer_id) scored_customers
                          FROM fs_prediction_results GROUP BY model_version''').fetchall()
    return {'total_transactions':total,'models':[dict(r) for r in rows]}

@router.get('/customers')
def prediction_customers(group:str='all',page:int=1,page_size:int=20,search:str='',model_version:str|None=None):
    if group not in ('all','flagged','no_alert'): raise HTTPException(422,'Invalid group')
    v=_version(model_version)
    page=max(1,page);page_size=max(1,min(100,page_size));search=search.strip()
    having='HAVING MAX(alert)=1' if group=='flagged' else 'HAVING MAX(alert)=0' if group=='no_alert' else ''
    where='AND customer_id LIKE ?' if search else ''
    params=(v,f'%{search}%') if search else (v,)
    grouped=f'''SELECT customer_id,COUNT(*) assessed_transactions,SUM(alert) flagged_transactions,
               MAX(fraud_probability) highest_probability,MAX(alert) has_alert
               FROM fs_prediction_results WHERE model_version=? {where}
               GROUP BY customer_id {having}'''
    initialize()
    with get_connection() as c:
        total=c.execute('SELECT COUNT(*) FROM ('+grouped+')',params).fetchone()[0]
        rows=c.execute('SELECT * FROM ('+grouped+') ORDER BY has_alert DESC,highest_probability DESC,customer_id LIMIT ? OFFSET ?',
                       params+(page_size,(page-1)*page_size)).fetchall()
    return {'data':[dict(r) for r in rows],'model_version':v,'pagination':{'page':page,'page_size':page_size,
            'total_records':total,'total_pages':math.ceil(total/page_size)}}
