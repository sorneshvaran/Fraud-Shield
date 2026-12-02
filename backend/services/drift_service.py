"""Import-level adaptive PSI with durable SQLite evaluation journal."""
import json
import logging
import os
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
from modules.fraud_intelligence import DRIFT_FEATURES, calculate_psi, classify_drift

from backend.database import get_connection

LOG = logging.getLogger(__name__)
ROOT = Path(__file__).resolve().parents[2]
from backend.database import DEFAULT_DB, database_path

# Preserve the original development layout, but isolate any alternate database.
_ISOLATED = database_path() != DEFAULT_DB.resolve()
STATE_DIR = (database_path().parent / 'monitoring' / 'automatic' if _ISOLATED
             else ROOT / 'reports' / 'fraud_intelligence' / 'automatic')
STATE_FILE = STATE_DIR / 'state.json'
BASELINE_FILE = STATE_DIR / 'baseline.csv'
REPORT_FILE = STATE_DIR / 'latest.json'
HISTORY_FILE = STATE_DIR / 'history.jsonl'
LOCK = threading.Lock()
STOP = threading.Event()
THREAD = None
WAKE = threading.Event()
RUNTIME_LOCK = threading.Lock()
RUNTIME = {'running': False, 'stage': 'idle', 'processed': 0, 'total': 0,
           'last_checked_at_utc': None, 'next_evaluation_at_utc': None, 'error': None}


def _runtime_update(**changes):
    with RUNTIME_LOCK:
        RUNTIME.update(changes)


def request_monitoring():
    """Wake an existing worker after a successful import; never block the import."""
    if os.getenv('FRAUDSHIELD_AUTO_DRIFT', '0') != '1':
        return False
    start_monitor()
    WAKE.set()
    return True



def _now():
    return datetime.now(UTC).isoformat()


def _write_json(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(json.dumps(payload, indent=2, allow_nan=False), encoding='utf-8')
    temporary.replace(path)


def _read_json(path):
    return json.loads(path.read_text(encoding='utf-8')) if path.is_file() else None


def _setup(conn):
    conn.execute("CREATE TABLE IF NOT EXISTS fs_adaptive_drift (job_id TEXT PRIMARY KEY, result_json TEXT NOT NULL, reference_json TEXT)")


def _jobs(conn):
    return conn.execute("""SELECT i.job_id, COUNT(*) AS n, MAX(t.rowid) AS last_row
        FROM fs_imports i JOIN fs_import_rows r ON r.job_id=i.job_id AND r.kind='transaction'
        JOIN transactions t ON t.transaction_id=r.record_id
        WHERE i.status='completed' AND NOT EXISTS
        (SELECT 1 FROM fs_adaptive_drift d WHERE d.job_id=i.job_id)
        GROUP BY i.job_id ORDER BY MIN(t.rowid)""").fetchall()


def _sample(frame):
    n = max(1, int(os.getenv('FRAUDSHIELD_DRIFT_BASELINE_SAMPLE', '50000')))
    return frame.sample(n=min(n,len(frame)), random_state=42).reset_index(drop=True)


def _compare(reference, current):
    rows = []
    for name, kind in DRIFT_FEATURES.items():
        a, b = reference[name], current[name]
        if kind == 'categorical':
            a, b = pd.to_numeric(a,errors='coerce').astype('Int64'), pd.to_numeric(b,errors='coerce').astype('Int64')
        psi = calculate_psi(a, b, feature_type=kind)
        rows.append({'feature':name,'psi':round(float(psi),6) if psi is not None else None,'status':classify_drift(psi)})
    return rows


def _latest(conn):
    row = conn.execute('SELECT result_json FROM fs_adaptive_drift ORDER BY rowid DESC LIMIT 1').fetchone()
    return json.loads(row[0]) if row else None


def _reference(conn):
    row = conn.execute('SELECT reference_json FROM fs_adaptive_drift WHERE reference_json IS NOT NULL ORDER BY rowid DESC LIMIT 1').fetchone()
    return pd.DataFrame(json.loads(row[0]), columns=list(DRIFT_FEATURES)) if row else None


def _pending(conn):
    return sum(int(r['n']) for r in _jobs(conn))


def evaluate_new_transactions():
    from backend.services.master_excel import MASTER
    with LOCK, get_connection() as conn:
        _setup(conn)
        _ensure_original(conn)
        jobs = _jobs(conn)
        if not jobs:
            return {'pending_transactions':0}
        job = jobs[0]
        job_id = job['job_id']
        old = _read_json(STATE_FILE) or {}
        # Legacy completed jobs already evaluated under the old watermark are not replayed.
        watermark = int(old.get('last_processed_rowid',old.get('initial_rowid_watermark',0)))
        if job['last_row'] <= watermark and BASELINE_FILE.exists():
            conn.execute('INSERT INTO fs_adaptive_drift VALUES (?,?,NULL)',(job_id,json.dumps({'status':'legacy_migrated','job_id':job_id})))
            return {'pending_transactions':sum(int(r['n']) for r in jobs[1:])}
        ids = {r[0] for r in conn.execute("SELECT record_id FROM fs_import_rows WHERE job_id=? AND kind='transaction'",(job_id,))}
        _runtime_update(stage='reading_master_features',processed=0,total=len(ids))
        parts = []
        done = 0
        for chunk in pd.read_csv(MASTER,usecols=['transaction_id',*DRIFT_FEATURES],dtype={'transaction_id':str},chunksize=50000):
            selected = chunk.loc[chunk.transaction_id.isin(ids)]
            if not selected.empty:
                parts.append(selected)
                done += len(selected)
                _runtime_update(processed=done)
        if done != len(ids):
            raise RuntimeError('Master CSV is missing import records; synchronization required')
        current = pd.concat(parts,ignore_index=True)
        if current.transaction_id.duplicated().any():
            raise RuntimeError('Duplicate master transaction IDs')
        current = current[list(DRIFT_FEATURES)]
        STATE_DIR.mkdir(parents=True,exist_ok=True)
        original = pd.read_csv(BASELINE_FILE) if BASELINE_FILE.exists() else None
        if original is None and os.getenv('FRAUDSHIELD_DRIFT_REFERENCE_PATH'):
            original = _sample(pd.read_csv(os.environ['FRAUDSHIELD_DRIFT_REFERENCE_PATH'],usecols=list(DRIFT_FEATURES)))
            if original.empty: raise ValueError('Approved reference is empty')
            tmp = BASELINE_FILE.with_suffix('.tmp'); original.to_csv(tmp,index=False); tmp.replace(BASELINE_FILE)
        adaptive = _reference(conn)
        if adaptive is None: adaptive = original
        minimum = max(500,int(os.getenv('FRAUDSHIELD_DRIFT_MIN_REFERENCE_ROWS','500')))
        _runtime_update(stage='calculating_psi')
        features = _compare(adaptive,current) if adaptive is not None else [{'feature':k,'psi':None,'status':'Not evaluated'} for k in DRIFT_FEATURES]
        fixed = _compare(original,current) if original is not None else []
        high = sum(x['status']=='High' for x in features)
        moderate = sum(x['status']=='Moderate' for x in features)
        low = sum(x['status']=='Low' for x in features)
        eligible = len(current)>=minimum and (adaptive is None or low==len(features))
        candidate = _sample(current) if eligible else None
        status = ('baseline_initialized' if adaptive is None and eligible else 'awaiting_reference' if adaptive is None else 'high_drift' if high else 'moderate_drift' if moderate else 'low_drift' if low==len(features) else 'partially_evaluated')
        result = {'job_id':job_id,'status':status,'source':'automatic_import_drift','evaluated_at_utc':_now(),
            'message':'Completed import compared against the previous adaptive reference.' if adaptive is not None else 'No previous reference; initial baseline established.' if eligible else 'Insufficient rows to establish initial reference.',
            'features':features,'fixed_features':fixed,'features_monitored':len(features),'features_evaluated':high+moderate+low,
            'high_drift_features':high,'moderate_drift_features':moderate,'low_drift_features':low,'not_evaluated_features':len(features)-high-moderate-low,
            'new_transactions_evaluated':len(current),'pending_transactions':sum(int(r['n']) for r in jobs[1:]),
            'baseline':{'baseline_rows':len(adaptive) if adaptive is not None else 0},
            'baseline_updated':eligible,'baseline_update_reason':'Eligible import; reference updated' if eligible else 'Reference retained: minimum sample or low-drift gate not met',
            'adaptive_baseline_rows':len(candidate) if eligible else len(adaptive) if adaptive is not None else 0,
            'caution':'Reference eligibility is a statistical gate, not verified legitimacy or model accuracy.'}
        # The initial original reference is recoverable from the committed journal.
        payload = candidate.to_json(orient='records') if eligible else None
        conn.execute('INSERT INTO fs_adaptive_drift VALUES (?,?,?)',(job_id,json.dumps(result,allow_nan=False),payload))
        if eligible:
            conn.execute('UPDATE fs_adaptive_drift SET reference_json=NULL WHERE reference_json IS NOT NULL AND rowid NOT IN (SELECT MIN(rowid) FROM fs_adaptive_drift WHERE reference_json IS NOT NULL) AND job_id<>?',(job_id,))
        _refresh_rolling(conn)
        return result


def _ensure_original(conn):
    if not BASELINE_FILE.exists():
        row = conn.execute('SELECT reference_json FROM fs_adaptive_drift WHERE reference_json IS NOT NULL ORDER BY rowid LIMIT 1').fetchone()
        if row:
            STATE_DIR.mkdir(parents=True,exist_ok=True)
            tmp = BASELINE_FILE.with_suffix('.tmp')
            pd.DataFrame(json.loads(row[0]),columns=list(DRIFT_FEATURES)).to_csv(tmp,index=False)
            tmp.replace(BASELINE_FILE)


def _historical(conn):
    row = conn.execute("SELECT result_json FROM fs_adaptive_drift WHERE json_extract(result_json,'$.historical') IS NOT NULL ORDER BY rowid DESC LIMIT 1").fetchone()
    return json.loads(row[0])['historical'] if row else None


def _refresh_historical(conn):
    from backend.services.master_excel import MASTER
    rows = conn.execute("SELECT job_id, result_json FROM fs_adaptive_drift WHERE json_extract(result_json,'$.status') != 'legacy_migrated' ORDER BY rowid").fetchall()
    if not rows:
        return
    latest = json.loads(rows[-1][1])
    if latest.get('historical') is not None:
        return
    first = next((r for r in rows if json.loads(r[1]).get('status') == 'baseline_initialized'), None)
    if first is None or not BASELINE_FILE.exists():
        return
    later = [r[0] for r in rows[rows.index(first)+1:]]
    if not later:
        return
    # Select only evaluated imports after the fixed initial reference.
    ids = {r[0] for r in conn.execute("SELECT r.record_id FROM fs_import_rows r JOIN fs_adaptive_drift d ON d.job_id=r.job_id WHERE r.kind='transaction' AND d.rowid > (SELECT rowid FROM fs_adaptive_drift WHERE job_id=?) AND json_extract(d.result_json,'$.status') != 'legacy_migrated'", (first[0],))}
    if not ids:
        return
    cap = max(1, int(os.getenv('FRAUDSHIELD_DRIFT_BASELINE_SAMPLE','50000')))
    rng = np.random.default_rng(42)
    sample = pd.DataFrame()
    count = 0
    for chunk in pd.read_csv(MASTER,usecols=['transaction_id',*DRIFT_FEATURES],dtype={'transaction_id':str},chunksize=50000):
        selected = chunk.loc[chunk.transaction_id.isin(ids)].copy()
        if selected.empty:
            continue
        count += len(selected)
        selected['_priority'] = rng.random(len(selected))
        sample = pd.concat([sample,selected],ignore_index=True).nsmallest(cap,'_priority')
    if count != len(ids):
        raise RuntimeError('Historical monitoring: master records do not match evaluated imports')
    reference = pd.read_csv(BASELINE_FILE)
    features = _compare(reference,sample)
    high = sum(f['status']=='High' for f in features)
    moderate = sum(f['status']=='Moderate' for f in features)
    low = sum(f['status']=='Low' for f in features)
    latest['historical'] = {'status':'high_drift' if high else 'moderate_drift' if moderate else 'low_drift' if low==len(features) else 'partially_evaluated', 'source':'cumulative_import_drift','features':features,'evaluated_at_utc':_now(),'metadata':{'reference_transactions':len(reference),'current_transactions':count,'comparison_sample_rows':len(sample),'reference_population_rows':json.loads(first[1])['new_transactions_evaluated']}}
    conn.execute('UPDATE fs_adaptive_drift SET result_json=? WHERE job_id=?',(json.dumps(latest,allow_nan=False),rows[-1][0]))


def _refresh_rolling(conn):
    """Compare latest journaled import with preceding evaluated imports in insertion order."""
    from backend.services.master_excel import MASTER
    rows = conn.execute("SELECT job_id,result_json FROM fs_adaptive_drift WHERE json_extract(result_json,'$.status') != 'legacy_migrated' ORDER BY rowid DESC LIMIT 1").fetchall()
    if not rows:
        return
    job_id, raw = rows[0]
    latest = json.loads(raw)
    cap = max(1, min(50000, int(os.getenv('FRAUDSHIELD_ROLLING_REFERENCE_ROWS','50000'))))
    if latest.get('rolling', {}).get('reference_limit') == cap:
        return
    current_ids = {r[0] for r in conn.execute("SELECT DISTINCT record_id FROM fs_import_rows WHERE job_id=? AND kind='transaction'", (job_id,))}
    reference_ids = {r[0] for r in conn.execute("""SELECT t.transaction_id FROM transactions t WHERE EXISTS (
        SELECT 1 FROM fs_import_rows r JOIN fs_adaptive_drift d ON d.job_id=r.job_id
        WHERE r.record_id=t.transaction_id AND r.kind='transaction' AND d.job_id<>?
        AND json_extract(d.result_json,'$.status') != 'legacy_migrated'
        AND d.rowid < (SELECT rowid FROM fs_adaptive_drift WHERE job_id=?))
        AND NOT EXISTS (SELECT 1 FROM fs_import_rows r WHERE r.job_id=? AND r.kind='transaction' AND r.record_id=t.transaction_id)
        ORDER BY t.rowid DESC LIMIT ?""", (job_id,job_id,job_id,cap))}
    result = {'job_id':job_id,'reference_limit':cap,'reference_transactions':len(reference_ids),'comparison_transactions':len(current_ids),'evaluated_at_utc':_now(),'status':'awaiting_reference','features':[]}
    if reference_ids and current_ids:
        a,b = [],[]
        for chunk in pd.read_csv(MASTER,usecols=['transaction_id',*DRIFT_FEATURES],dtype={'transaction_id':str},chunksize=50000):
            a.append(chunk.loc[chunk.transaction_id.isin(reference_ids)])
            b.append(chunk.loc[chunk.transaction_id.isin(current_ids)])
        ref,cur = pd.concat(a,ignore_index=True),pd.concat(b,ignore_index=True)
        for frame,ids in ((ref,reference_ids),(cur,current_ids)):
            if frame.transaction_id.duplicated().any() or set(frame.transaction_id)!=ids:
                raise RuntimeError('Rolling monitoring: master records do not match evaluated imports')
        features = _compare(ref,cur)
        statuses = [f['status'] for f in features]
        result.update(features=features,status='high_drift' if 'High' in statuses else 'moderate_drift' if 'Moderate' in statuses else 'low_drift' if all(x=='Low' for x in statuses) else 'partially_evaluated')
    latest['rolling'] = result
    conn.execute('UPDATE fs_adaptive_drift SET result_json=? WHERE job_id=?',(json.dumps(latest,allow_nan=False),job_id))


def _refresh_quality(conn):
    """Exact streaming quality counts for journaled imports; no fraud labels required."""
    from backend.services.master_excel import MASTER
    row = conn.execute("SELECT job_id,result_json FROM fs_adaptive_drift WHERE json_extract(result_json,'$.status') != 'legacy_migrated' ORDER BY rowid DESC LIMIT 1").fetchone()
    if not row:
        return
    latest = json.loads(row[1])
    if latest.get('feature_quality') is not None:
        return
    ids = {r[0] for r in conn.execute("SELECT DISTINCT r.record_id FROM fs_import_rows r JOIN fs_adaptive_drift d ON d.job_id=r.job_id WHERE r.kind='transaction' AND json_extract(d.result_json,'$.status') != 'legacy_migrated'")}
    history = ['has_payee_history','has_merchant_history','has_time_history']
    stats = {k: {'missing':0,'invalid':0,'valid':0,'min':None,'max':None,'ones':0} for k in DRIFT_FEATURES}
    coverage = {k: {'available':0,'unavailable':0,'unknown':0} for k in history}
    total = missing_payees = 0
    for chunk in pd.read_csv(MASTER,usecols=['transaction_id','payee_id',*DRIFT_FEATURES,*history],dtype={'transaction_id':str,'payee_id':str},chunksize=50000):
        chunk = chunk.loc[chunk.transaction_id.isin(ids)]
        total += len(chunk)
        missing_payees += int(chunk.payee_id.isna().sum())
        for k, kind in DRIFT_FEATURES.items():
            raw = chunk[k]; x = pd.to_numeric(raw,errors='coerce')
            valid = x.notna() & np.isfinite(x)
            if kind == 'categorical': valid &= x.isin([0,1])
            else: valid &= x.ge(0)
            a = stats[k]; a['missing'] += int(raw.isna().sum()); a['invalid'] += int((raw.notna() & ~valid).sum())
            v = x[valid]; a['valid'] += len(v)
            if len(v):
                lo, hi = float(v.min()), float(v.max())
                a['min'] = lo if a['min'] is None else min(lo,a['min'])
                a['max'] = hi if a['max'] is None else max(hi,a['max'])
                a['ones'] += int(v.eq(1).sum())
        for k in history:
            x = pd.to_numeric(chunk[k],errors='coerce'); a = coverage[k]
            a['available'] += int(x.eq(1).sum()); a['unavailable'] += int(x.eq(0).sum()); a['unknown'] += int((~x.isin([0,1])).sum())
    if total != len(ids):
        raise RuntimeError('Feature quality: master records do not match evaluated imports')
    features = []
    for k,a in stats.items():
        n = a['valid']; binary = DRIFT_FEATURES[k]=='categorical'
        constant = n>0 and a['min']==a['max']
        dominant = max(a['ones'],n-a['ones'])/n if binary and n else (1.0 if constant else None)
        flags = []
        if not n: flags.append('No valid values')
        if constant: flags.append('Constant feature')
        elif dominant is not None and dominant>=.95: flags.append('Low variability')
        if a['invalid']: flags.append('Invalid values')
        if total and a['missing']/total>=.2: flags.append('High missingness')
        features.append({'feature':k,'valid':n,'missing':a['missing'],'invalid':a['invalid'],'constant':constant,'dominant_pct':round(100*dominant,2) if dominant is not None else None,'ones':a['ones'] if binary else None,'zeros':n-a['ones'] if binary else None,'min':a['min'],'max':a['max'],'flags':flags})
    latest['feature_quality'] = {'transactions':total,'features':features,'history':coverage,'missing_payee_ids':missing_payees,'evaluated_at_utc':_now()}
    conn.execute('UPDATE fs_adaptive_drift SET result_json=? WHERE job_id=?',(json.dumps(latest,allow_nan=False),row[0]))


def get_automatic_status():
    """Return live worker state and fresh SQLite pending count; do not rewrite reports."""
    enabled = os.getenv('FRAUDSHIELD_AUTO_DRIFT', '0') == '1'
    with RUNTIME_LOCK:
        runtime = dict(RUNTIME)
    worker_alive = THREAD is not None and THREAD.is_alive()
    with get_connection() as conn:
        _setup(conn)
        row = conn.execute("SELECT result_json FROM fs_adaptive_drift WHERE json_extract(result_json,'$.status') != 'legacy_migrated' ORDER BY rowid DESC LIMIT 1").fetchone()
        report = json.loads(row[0]) if row else _read_json(REPORT_FILE)
        pending = _pending(conn)
        totals = conn.execute("SELECT COUNT(*), COALESCE(SUM(json_extract(result_json,'$.new_transactions_evaluated')),0), COALESCE(SUM(CASE WHEN json_extract(result_json,'$.status')='high_drift' THEN 1 ELSE 0 END),0) FROM fs_adaptive_drift WHERE json_extract(result_json,'$.status') != 'legacy_migrated'").fetchone()
        historical = _historical(conn)
        state = {'baseline_rows':report.get('adaptive_baseline_rows',report.get('baseline',{}).get('baseline_rows',0)) if report else 0,
                 'reference_type':'adaptive_import_reference','warning':'Adaptive updates require at least 500 rows and low drift on every monitored feature; initial reference is unverified.'}

    if not enabled:
        current = 'disabled'
    elif not worker_alive:
        current = 'worker_offline'
    elif runtime['running']:
        current = 'evaluating'
    elif WAKE.is_set():
        current = 'queued'
    elif runtime['error']:
        current = 'failed'
    elif pending:
        current = 'scheduled'
    else:
        current = 'idle'
    return {
        'status': current, 'enabled': enabled, 'worker_alive': worker_alive,
        'source': 'automatic_new_sqlite_rows',
        'message': {
            'disabled': 'Automatic monitoring is disabled in backend configuration.',
            'worker_offline': 'Automatic monitoring worker is not running.',
            'evaluating': 'Evaluating newly imported transactions in the background.',
            'queued': 'A monitoring evaluation has been requested.',
            'failed': 'The last monitoring check failed; see error and backend logs.',
            'scheduled': 'New transactions are pending the next scheduled check.',
            'idle': 'Monitoring is active and waiting for new transactions.'
        }[current],
        'stage': runtime['stage'], 'processed': runtime['processed'],
        'total': runtime['total'], 'pending_transactions': pending,
        'last_checked_at_utc': runtime['last_checked_at_utc'],
        'next_evaluation_at_utc': runtime['next_evaluation_at_utc'] if enabled and worker_alive else None,
        'interval_seconds': max(60, int(os.getenv('FRAUDSHIELD_DRIFT_INTERVAL_SECONDS', '1800'))),
        'error': runtime['error'], 'baseline': state or {},
        'last_evaluation': report,
        'historical': historical,
        'cumulative': {'processed_batches':totals[0],'monitored_transactions':totals[1],'high_drift_batches':totals[2]},
        # Existing UI compatibility; last result is always explicitly historical.
        'new_transactions_evaluated': report.get('new_transactions_evaluated') if report else None,
        'evaluated_at_utc': report.get('evaluated_at_utc') if report else None,
    }


def _loop():
    interval = max(60, int(os.getenv('FRAUDSHIELD_DRIFT_INTERVAL_SECONDS', '1800')))
    while not STOP.is_set():
        WAKE.clear()
        _runtime_update(running=True, stage='checking', processed=0, total=0,
                        next_evaluation_at_utc=None, error=None)
        try:
            # Drain the backlog in bounded batches. Do not advance watermark on failure.
            while not STOP.is_set():
                result = evaluate_new_transactions()
                if not result.get('pending_transactions'):
                    with get_connection() as conn:
                        _setup(conn)
                        _ensure_original(conn)
                        _runtime_update(stage="calculating_historical_psi")
                        _refresh_historical(conn)
                        _runtime_update(stage="checking_feature_quality")
                        _refresh_quality(conn)
                        _runtime_update(stage="calculating_rolling_psi")
                        _refresh_rolling(conn)
                    break
        except Exception as exc:
            LOG.exception('Automatic drift monitoring failed; last successful state retained')
            _runtime_update(error=str(exc))
        finally:
            now = datetime.now(UTC)
            _runtime_update(running=False, stage='idle', last_checked_at_utc=now.isoformat(),
                            next_evaluation_at_utc=(now + timedelta(seconds=interval)).isoformat())
        # WAKE also handles requests arriving during the current check.
        if STOP.is_set():
            break
        WAKE.wait(interval)


def start_monitor():
    global THREAD
    if os.getenv('FRAUDSHIELD_AUTO_DRIFT', '0') != '1':
        return
    if THREAD is not None and THREAD.is_alive():
        return
    STOP.clear()
    WAKE.clear()
    THREAD = threading.Thread(target=_loop, name='fraudshield-drift-monitor', daemon=True)
    THREAD.start()


def stop_monitor():
    STOP.set()
    WAKE.set()
    if THREAD is not None:
        THREAD.join(timeout=5)
