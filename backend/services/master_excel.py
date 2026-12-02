"""Atomic SQLite to unified engineered CSV projection."""
import csv
import json
import math
import os
import tempfile
from pathlib import Path

from backend.database import database_path, get_connection

ROOT = Path(__file__).resolve().parents[2]
MASTER = Path(
    os.getenv(
        "FRAUDSHIELD_MASTER_PATH",
        str(database_path().parent / "FraudShield_Master.csv"),
    )
).expanduser().resolve().with_suffix(".csv")
TX_COLUMNS = ('transaction_id','customer_id','timestamp','amount','currency','merchant_id',
              'merchant_category','transaction_type','transaction_subtype','payee_id','device_id',
              'transaction_status','card_present','is_international','transaction_latitude','transaction_longitude')
CUSTOMER_COLUMNS = ('customer_id','account_creation_date','customer_registered_latitude','customer_registered_longitude')
REPORT_EVERY = 5000


def counts(conn=None):
    if conn is None:
        with get_connection() as c:
            return counts(c)
    return (conn.execute('SELECT COUNT(*) FROM transactions').fetchone()[0],
            conn.execute('SELECT COUNT(*) FROM customers').fetchone()[0])


def check_capacity(conn):
    # CSV has no worksheet row limit; retain compatibility with import_service.
    return None


def _notify(progress, stage, done=0, total=0):
    if progress:
        progress(stage, done, total)


FEATURE_COLUMNS = ('transaction_hour','transaction_day','is_weekend','distance_from_home_km',
    'account_age_days','device_change','transactions_last_1h','transactions_last_24h',
    'failed_attempts_24h','customer_prior_transaction_count','customer_avg_amount_prior',
    'customer_std_amount_prior','amount_deviation_ratio','new_merchant_for_customer',
    'has_merchant_history','new_payee','has_payee_history','unusual_transaction_time',
    'has_time_history','hours_since_last_transaction','transactions_last_7d',
    'transactions_last_30d','unique_payees_last_30d','amount_vs_recent_average')
MASTER_COLUMNS = TX_COLUMNS + ('Class','fraud_type','customer_registered_latitude',
    'customer_registered_longitude','account_creation_date') + FEATURE_COLUMNS

def _create_temp(conn, progress=None):
    from backend.services.prediction_service import get_context, make_features
    MASTER.parent.mkdir(parents=True, exist_ok=True)
    total, _ = counts(conn)
    fd, filename = tempfile.mkstemp(prefix='.fraudshield-master-', suffix='.csv', dir=MASTER.parent)
    path = Path(filename)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8', newline='') as handle:
            writer = csv.DictWriter(handle, fieldnames=MASTER_COLUMNS)
            writer.writeheader()
            _notify(progress, 'master_transactions', 0, total)
            ids = iter(conn.execute('SELECT transaction_id FROM transactions ORDER BY rowid'))
            copied = 0
            if MASTER.exists():
                with MASTER.open(encoding='utf-8', newline='') as previous:
                    reader = csv.DictReader(previous)
                    if reader.fieldnames != list(MASTER_COLUMNS):
                        raise RuntimeError('Existing master CSV schema mismatch; preserve it and rebuild explicitly')
                    for record in reader:
                        expected = next(ids, None)
                        if expected is None or expected[0] != record['transaction_id'] or None in record or any(v is None for v in record.values()):
                            raise RuntimeError('Master CSV does not match SQLite insertion order; explicit rebuild required')
                        writer.writerow(record)
                        copied += 1
            for n, row in enumerate(ids, copied + 1):
                tx, customer, history = get_context(row[0], connection=conn)
                features = make_features(tx, customer, history)
                raw = json.loads(tx['raw_json'])
                record = {**tx, **customer, **features}
                record['Class'] = raw.get('Class', raw.get('class'))
                record['fraud_type'] = raw.get('fraud_type')
                writer.writerow({k: (None if isinstance(record.get(k), float) and not math.isfinite(record[k]) else record.get(k)) for k in MASTER_COLUMNS})
                if n % REPORT_EVERY == 0:
                    _notify(progress, 'master_transactions', n, total)
            handle.flush()
            os.fsync(handle.fileno())
        _notify(progress, 'master_transactions', total, total)
        _notify(progress, 'master_verifying', 0, total)
        with path.open(encoding='utf-8', newline='') as handle:
            reader = csv.reader(handle)
            if next(reader) != list(MASTER_COLUMNS) or sum(1 for row in reader if len(row)==len(MASTER_COLUMNS)) != total:
                raise RuntimeError('Master CSV verification failed')
        return path
    except Exception:
        path.unlink(missing_ok=True)
        raise


def sync_master(progress=None):
    with get_connection() as conn:
        conn.execute('BEGIN')
        temp = _create_temp(conn, progress)
        tx, cust = counts(conn)
    try:
        _notify(progress, 'master_replacing', 0, 0)
        os.replace(temp, MASTER)
        _notify(progress, 'master_complete', 1, 1)
    finally:
        temp.unlink(missing_ok=True)
    return {'path': str(MASTER), 'transactions': tx, 'customers': cust}


def initialize_master():
    """Recover durable pending exports at startup (as in original design)."""
    with get_connection() as conn:
        pending_ids = [r[0] for r in conn.execute("SELECT job_id FROM fs_imports WHERE status='master_sync_pending'")]
    if not MASTER.exists() or pending_ids:
        result = sync_master()
        if pending_ids:
            with get_connection() as conn:
                for job_id in pending_ids:
                    row = conn.execute('SELECT result_json FROM fs_imports WHERE job_id=?',(job_id,)).fetchone()
                    payload = json.loads(row[0]) if row[0] else {}
                    payload['master_saved'] = True
                    payload['message'] = 'Master CSV synchronization recovered after restart.'
                    conn.execute("UPDATE fs_imports SET status='completed', error=NULL, result_json=? WHERE job_id=?",(json.dumps(payload),job_id))
        return {'master': result, 'recovered_jobs': pending_ids}
    return None
