"""Non-destructive, persistent, background multi-model master evaluation.

Uses SQLite transactions (the authoritative master source), not the XLSX projection.
Runs are independent of active-model selection and model_predictions.
"""
import json
import math
import threading
import time
import uuid
from datetime import UTC, datetime

import pandas as pd

from backend.database import get_connection
from backend.services import model_registry
from backend.services.prediction_service import get_context, make_features

_LOCK = threading.RLock()
_WORKER = None

def _utcnow():
    return datetime.now(UTC).isoformat()

def _is_cancelling(run_id):
    with get_connection() as c:
        row = c.execute('SELECT status FROM fs_model_evaluations WHERE run_id=?', (run_id,)).fetchone()
    return row is None or row[0] in ('cancelling', 'cancelled')

def _finish_cancel(run_id):
    with get_connection() as c:
        c.execute("UPDATE fs_model_evaluations SET status='cancelled', completed_at=? WHERE run_id=? AND status='cancelling'", (_utcnow(), run_id))

def cancel(run_id):
    setup()
    with _LOCK:
        with get_connection() as c:
            c.execute('BEGIN IMMEDIATE')
            row = c.execute('SELECT status FROM fs_model_evaluations WHERE run_id=?', (run_id,)).fetchone()
            if row is None:
                raise KeyError(run_id)
            status = row[0]
            if status in ('queued', 'running'):
                c.execute("UPDATE fs_model_evaluations SET status='cancelling' WHERE run_id=?", (run_id,))
                status = 'cancelling'
            c.commit()
        # If the worker is no longer present, finalize the cancellation immediately.
        if status == 'cancelling' and (_WORKER is None or not _WORKER.is_alive()):
            _finish_cancel(run_id)
            status = 'cancelled'
    return {'run_id': run_id, 'status': status}



def setup():
    with get_connection() as c:
        c.executescript('''
        CREATE TABLE IF NOT EXISTS fs_model_evaluations (
          run_id TEXT PRIMARY KEY, status TEXT NOT NULL, versions_json TEXT NOT NULL,
          total INTEGER NOT NULL DEFAULT 0, processed INTEGER NOT NULL DEFAULT 0,
          created_at TEXT NOT NULL, completed_at TEXT, error TEXT);
        CREATE TABLE IF NOT EXISTS fs_model_evaluation_inputs (
          run_id TEXT NOT NULL, transaction_id TEXT NOT NULL,
          PRIMARY KEY(run_id, transaction_id));
        CREATE TABLE IF NOT EXISTS fs_model_evaluation_results (
          run_id TEXT NOT NULL, transaction_id TEXT NOT NULL, version TEXT NOT NULL,
          fraud_probability REAL NOT NULL, threshold REAL NOT NULL,
          alert INTEGER NOT NULL, inference_ms REAL NOT NULL,
          PRIMARY KEY(run_id, transaction_id, version));
        CREATE INDEX IF NOT EXISTS idx_fs_eval_results_version
          ON fs_model_evaluation_results(run_id,version);
        ''')


def dataset_size():
    with get_connection() as c:
        return int(c.execute("SELECT COUNT(*) FROM transactions").fetchone()[0])


def start(versions, sample_size=None):
    setup()
    if not isinstance(versions, list) or not 1 <= len(versions) <= 12:
        raise ValueError('Choose 1â€“12 model versions')
    if len(versions) != len(set(versions)):
        raise ValueError('Duplicate model versions')
    available = dataset_size()
    if sample_size is not None and (not isinstance(sample_size, int) or isinstance(sample_size, bool) or sample_size < 1 or sample_size > available):
        raise ValueError(f'Sample size must be between 1 and {available}')
    with _LOCK:
        with get_connection() as c:
            running = c.execute("SELECT run_id FROM fs_model_evaluations WHERE status IN ('queued','running','cancelling') LIMIT 1").fetchone()
            if running:
                raise RuntimeError(f'An evaluation is already running: {running[0]}')
        # Validate before snapshotting; only local trusted model files are loaded.
        bundles = {v: model_registry.load(v) for v in versions}
        schemas = [tuple(b['features']) for b in bundles.values()]
        if len(set(schemas)) != 1:
            raise ValueError('Selected models use different feature schemas')
        run_id = uuid.uuid4().hex
        with get_connection() as c:
            c.execute('BEGIN IMMEDIATE')
            c.execute('''INSERT INTO fs_model_evaluations
                (run_id,status,versions_json,created_at)
                VALUES (?,?,?,?)''', (run_id,'queued',json.dumps(versions),datetime.now(UTC).isoformat()))
            if sample_size is None or sample_size == available:
                c.execute('''INSERT INTO fs_model_evaluation_inputs(run_id,transaction_id)
                    SELECT ?,transaction_id FROM transactions''',(run_id,))
            else:
                # Random sample is chosen ONCE and persisted for every selected model.
                c.execute('''INSERT INTO fs_model_evaluation_inputs(run_id,transaction_id)
                    SELECT ?,transaction_id FROM transactions ORDER BY RANDOM() LIMIT ?''',
                    (run_id,sample_size))
            total = c.execute('SELECT COUNT(*) FROM fs_model_evaluation_inputs WHERE run_id=?',(run_id,)).fetchone()[0]
            c.execute('UPDATE fs_model_evaluations SET total=? WHERE run_id=?',(total,run_id))
            c.commit()
        if total == 0:
            with get_connection() as c:
                c.execute("UPDATE fs_model_evaluations SET status='completed',completed_at=? WHERE run_id=? AND status='running'",(_utcnow(),run_id))
        else:
            _spawn(run_id)
        return {'run_id':run_id,'status':'queued' if total else 'completed','total':total,'versions':versions,'master_total_at_start':available}


def _spawn(run_id):
    global _WORKER
    if _WORKER is not None and _WORKER.is_alive():
        raise RuntimeError('Evaluation worker already running')
    _WORKER = threading.Thread(target=_run,args=(run_id,),daemon=True,name='fraudshield-model-evaluation')
    _WORKER.start()


def recover():
    """Restart an interrupted evaluation after API restart."""
    setup()
    with _LOCK:
        with get_connection() as c:
            c.execute("UPDATE fs_model_evaluations SET status='cancelled', completed_at=? WHERE status='cancelling'", (_utcnow(),))
            row = c.execute("SELECT run_id FROM fs_model_evaluations WHERE status IN ('queued','running') ORDER BY created_at LIMIT 1").fetchone()
        if row and (_WORKER is None or not _WORKER.is_alive()):
            _spawn(row[0])


def _run(run_id):
    try:
        with get_connection() as c:
            row = c.execute('SELECT versions_json FROM fs_model_evaluations WHERE run_id=?',(run_id,)).fetchone()
            versions = json.loads(row[0])
            c.execute("UPDATE fs_model_evaluations SET status='running' WHERE run_id=? AND status='queued'",(run_id,))
        if _is_cancelling(run_id):
            _finish_cancel(run_id)
            return
        bundles = {v:model_registry.load(v) for v in versions}
        feature_names = list(next(iter(bundles.values()))['features'])
        while True:
            if _is_cancelling(run_id):
                _finish_cancel(run_id)
                return
            with get_connection() as c:
                ids = [r[0] for r in c.execute('''SELECT i.transaction_id FROM fs_model_evaluation_inputs i
                    WHERE i.run_id=? AND NOT EXISTS
                    (SELECT 1 FROM fs_model_evaluation_results r WHERE r.run_id=i.run_id
                     AND r.transaction_id=i.transaction_id AND r.version=?)
                    ORDER BY i.transaction_id LIMIT 100''',(run_id,versions[0])).fetchall()]
            if not ids:
                break
            for txid in ids:
                if _is_cancelling(run_id):
                    _finish_cancel(run_id)
                    return
                tx,customer,history = get_context(txid)
                features = make_features(tx,customer,history)
                missing = set(feature_names)-set(features)
                if missing:
                    raise ValueError('Missing features: '+', '.join(sorted(missing)))
                frame = pd.DataFrame([{f:features[f] for f in feature_names}],columns=feature_names)
                rows=[]
                for version,bundle in bundles.items():
                    started=time.perf_counter()
                    prob=float(bundle['model'].predict_proba(frame)[0,1])
                    elapsed=(time.perf_counter()-started)*1000
                    if not math.isfinite(prob) or not 0 <= prob <= 1:
                        raise ValueError('Invalid probability from '+version)
                    threshold=float(bundle['threshold'])
                    rows.append((run_id,txid,version,prob,threshold,int(prob>=threshold),elapsed))
                with get_connection() as c:
                    c.execute('BEGIN IMMEDIATE')
                    state = c.execute('SELECT status FROM fs_model_evaluations WHERE run_id=?', (run_id,)).fetchone()
                    if state is None or state[0] != 'running':
                        c.rollback()
                        _finish_cancel(run_id)
                        return
                    c.executemany('''INSERT OR IGNORE INTO fs_model_evaluation_results
                        (run_id,transaction_id,version,fraud_probability,threshold,alert,inference_ms)
                        VALUES (?,?,?,?,?,?,?)''',rows)
                    c.execute('''UPDATE fs_model_evaluations SET processed=(
                        SELECT COUNT(*) FROM fs_model_evaluation_results
                        WHERE run_id=? AND version=?) WHERE run_id=?''',(run_id,versions[0],run_id))
                    c.commit()
        with get_connection() as c:
            c.execute("UPDATE fs_model_evaluations SET status='completed',completed_at=? WHERE run_id=? AND status='running'",(_utcnow(),run_id))
    except Exception as exc:
        with get_connection() as c:
            c.execute("UPDATE fs_model_evaluations SET status='failed',error=? WHERE run_id=? AND status IN ('queued','running')",(f'{type(exc).__name__}: {exc}'[:800],run_id))
        _finish_cancel(run_id)


def runs(limit=30):
    setup()
    with get_connection() as c:
        return [dict(r) for r in c.execute('SELECT * FROM fs_model_evaluations ORDER BY created_at DESC LIMIT ?', (limit,)).fetchall()]


def report(run_id):
    setup()
    with get_connection() as c:
        row=c.execute('SELECT * FROM fs_model_evaluations WHERE run_id=?',(run_id,)).fetchone()
        if row is None:
            raise KeyError(run_id)
        info=dict(row)
        stats=[dict(r) for r in c.execute('''SELECT version, COUNT(*) evaluated,
            SUM(alert) alerts, ROUND(AVG(alert)*100,3) alert_rate_pct,
            ROUND(AVG(fraud_probability),6) mean_probability,
            ROUND(MIN(fraud_probability),6) min_probability,
            ROUND(MAX(fraud_probability),6) max_probability,
            ROUND(AVG(inference_ms),3) mean_inference_ms,
            ROUND(SUM(inference_ms),1) total_inference_ms
            FROM fs_model_evaluation_results WHERE run_id=? GROUP BY version ORDER BY version''',(run_id,)).fetchall()]
        disagreements=[dict(r) for r in c.execute('''SELECT transaction_id, COUNT(DISTINCT alert) AS distinct_alerts,
            MIN(fraud_probability) min_probability, MAX(fraud_probability) max_probability
            FROM fs_model_evaluation_results WHERE run_id=?
            GROUP BY transaction_id HAVING COUNT(*)=? AND COUNT(DISTINCT alert)>1
            ORDER BY (MAX(fraud_probability)-MIN(fraud_probability)) DESC LIMIT 100''',
            (run_id,len(json.loads(info['versions_json'])))).fetchall()]
        buckets=[dict(r) for r in c.execute('''SELECT version,
            CASE WHEN fraud_probability<0.2 THEN '0â€“20%'
                 WHEN fraud_probability<0.4 THEN '20â€“40%'
                 WHEN fraud_probability<0.6 THEN '40â€“60%'
                 WHEN fraud_probability<0.8 THEN '60â€“80%'
                 ELSE '80â€“100%' END AS risk_band,
            COUNT(*) AS count FROM fs_model_evaluation_results
            WHERE run_id=? GROUP BY version,risk_band ORDER BY version,risk_band''',(run_id,)).fetchall()]
        return {'run':info,'models':stats,'risk_distribution':buckets,
                'disagreement_sample':disagreements,
                'note':'No ground-truth fraud labels in master transactions; these are prediction comparisons, not accuracy metrics.'}
