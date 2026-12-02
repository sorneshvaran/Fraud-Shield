"""Durable, import-scoped automatic scoring. One worker per API process."""
import logging
import math
import os
import threading

from backend.database import get_connection
from backend.services.model_registry import active_version
from backend.services.prediction_history import save
from backend.services.prediction_service import artifact, predict

_lock = threading.RLock()
_worker = None
_stop = threading.Event()
_pause = threading.Event()
log = logging.getLogger(__name__)


def setup():
    from backend.routers.predictions import ensure_predictions_table
    with get_connection() as c:
        ensure_predictions_table(c)
        c.executescript('''
        CREATE TABLE IF NOT EXISTS fs_scoring_jobs (
          job_id TEXT PRIMARY KEY, status TEXT NOT NULL DEFAULT 'queued',
          processed INTEGER NOT NULL DEFAULT 0, scored INTEGER NOT NULL DEFAULT 0,
          skipped INTEGER NOT NULL DEFAULT 0, failed INTEGER NOT NULL DEFAULT 0,
          last_rowid INTEGER NOT NULL DEFAULT 0, error TEXT,
          updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
          model_version TEXT
        );
        CREATE TABLE IF NOT EXISTS fs_auto_predictions (
          job_id TEXT NOT NULL, transaction_id TEXT PRIMARY KEY,
          FOREIGN KEY(job_id) REFERENCES fs_imports(job_id)
        );
        CREATE INDEX IF NOT EXISTS idx_fs_scoring_jobs_status ON fs_scoring_jobs(status);
        ''')
        cols={r[1] for r in c.execute('PRAGMA table_info(fs_scoring_jobs)')}
        if 'model_version' not in cols:
            c.execute('ALTER TABLE fs_scoring_jobs ADD COLUMN model_version TEXT')


def enqueue(job_id):
    setup()
    with get_connection() as c:
        c.execute("INSERT OR IGNORE INTO fs_scoring_jobs(job_id,model_version) VALUES (?,?)", (job_id,active_version()))
    start()


def start():
    global _worker
    if os.getenv('FRAUDSHIELD_AUTO_SCORE', '1') == '0':
        return
    with _lock:
        if _worker is not None and _worker.is_alive():
            return
        with get_connection() as c:
            if c.execute("SELECT 1 FROM fs_scoring_jobs WHERE status='paused' LIMIT 1").fetchone():
                return
        _pause.clear()
        _stop.clear()
        _worker = threading.Thread(target=_run, daemon=True, name='fraudshield-auto-scoring')
        _worker.start()


def pause():
    with _lock:
        _pause.set()
        with get_connection() as c:
            c.execute("UPDATE fs_scoring_jobs SET status='paused',updated_at=CURRENT_TIMESTAMP WHERE status IN ('queued','running')")


def resume():
    with _lock:
        if _worker is not None and _worker.is_alive():
            return False
        with get_connection() as c:
            pending = c.execute("SELECT 1 FROM fs_scoring_jobs WHERE status='paused' LIMIT 1").fetchone()
            if not pending or os.getenv('FRAUDSHIELD_AUTO_SCORE','1') == '0':
                return False
            c.execute("UPDATE fs_scoring_jobs SET status='queued',updated_at=CURRENT_TIMESTAMP WHERE status='paused'")
        start()
        return True


def shutdown():
    _stop.set()
    with _lock:
        worker = _worker
    if worker and worker.is_alive():
        worker.join(timeout=3)


def _run():
    try:
        artifact()  # If unavailable, leave jobs recoverable rather than deleting them.
        while not (_stop.is_set() or _pause.is_set()):
            # Manual full-dataset batch and import-specific scoring should not overlap.
            from backend.routers.predictions import _batch, _batch_lock
            with _batch_lock:
                batch_running = _batch['running']
            if batch_running:
                _stop.wait(2)
                continue
            with get_connection() as c:
                job = c.execute("SELECT job_id,last_rowid,model_version FROM fs_scoring_jobs WHERE status IN ('queued','running') ORDER BY rowid LIMIT 1").fetchone()
                if job is None:
                    break
                job_id, cursor = job[0], int(job[1])
                pinned_version = job[2] or active_version()
                if not job[2]:
                    c.execute("UPDATE fs_scoring_jobs SET model_version=? WHERE job_id=?",(pinned_version,job_id))
                c.execute("UPDATE fs_scoring_jobs SET status='running',updated_at=CURRENT_TIMESTAMP WHERE job_id=? AND status IN ('queued','running')", (job_id,))
            while not (_stop.is_set() or _pause.is_set()):
                with get_connection() as c:
                    rows = c.execute('''SELECT rowid,record_id FROM fs_import_rows
                        WHERE job_id=? AND kind='transaction' AND rowid>? ORDER BY rowid LIMIT 100''',
                        (job_id,cursor)).fetchall()
                if not rows:
                    with get_connection() as c:
                        c.execute("UPDATE fs_scoring_jobs SET status='completed',updated_at=CURRENT_TIMESTAMP WHERE job_id=? AND status IN ('queued','running')", (job_id,))
                    break
                for rowid, txid in rows:
                    if _stop.is_set() or _pause.is_set():
                        break
                    # Do not overlap import scoring with an active full batch.
                    while not (_stop.is_set() or _pause.is_set()):
                        from backend.routers.predictions import _batch, _batch_lock
                        with _batch_lock:
                            running = _batch['running']
                        if not running: break
                        _stop.wait(2)
                    if _stop.is_set() or _pause.is_set(): break
                    try:
                        result = predict(txid,model_version=pinned_version)
                        prob = float(result['fraud_probability'])
                        if not math.isfinite(prob):
                            raise ValueError('Non-finite model probability')
                        with get_connection() as c:
                            c.execute('BEGIN IMMEDIATE')
                            # Never overwrite an existing manual or batch prediction.
                            inserted = save(c,result,'automatic_import')
                            if inserted:
                                c.execute('INSERT OR IGNORE INTO fs_auto_predictions(job_id,transaction_id) VALUES (?,?)',(job_id,txid))
                            c.execute('''UPDATE fs_scoring_jobs SET last_rowid=?,processed=processed+1,
                                scored=scored+?,skipped=skipped+?,updated_at=CURRENT_TIMESTAMP WHERE job_id=?''',
                                (rowid,int(bool(inserted)),int(not inserted),job_id))
                            c.commit()
                    except Exception as exc:
                        log.exception('Auto scoring failed for %s', txid)
                        with get_connection() as c:
                            c.execute('''UPDATE fs_scoring_jobs SET last_rowid=?,processed=processed+1,
                                failed=failed+1,error=?,updated_at=CURRENT_TIMESTAMP WHERE job_id=?''',
                                (rowid,f'{type(exc).__name__}: {exc}'[:400],job_id))
                    cursor = rowid
    except Exception:
        log.exception('Automatic scoring worker stopped unexpectedly')


def status():
    setup()
    with get_connection() as c:
        rows = c.execute('''SELECT s.*, (SELECT COUNT(*) FROM fs_import_rows r
          WHERE r.job_id=s.job_id AND r.kind='transaction') AS total,
          i.filename FROM fs_scoring_jobs s JOIN fs_imports i ON i.job_id=s.job_id
          ORDER BY s.rowid DESC LIMIT 30''').fetchall()
        return [dict(r) for r in rows]
