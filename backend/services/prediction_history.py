"""Version-scoped operational predictions. Legacy model_predictions is read-only.

No historical row is assigned a version by guessing from its display name.
"""
import sqlite3
import time
from contextlib import closing
from pathlib import Path

from backend.database import database_path, get_connection


def initialize():
    with get_connection() as c:
        c.executescript('''
        CREATE TABLE IF NOT EXISTS fs_prediction_results (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          transaction_id TEXT NOT NULL,
          customer_id TEXT NOT NULL,
          model_version TEXT NOT NULL,
          model_name TEXT NOT NULL,
          fraud_probability REAL NOT NULL,
          threshold REAL NOT NULL,
          alert INTEGER NOT NULL,
          source TEXT NOT NULL,
          batch_run_id TEXT,
          scored_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
          UNIQUE(transaction_id,model_version)
        );
        CREATE INDEX IF NOT EXISTS idx_fs_pred_model_customer ON fs_prediction_results(model_version,customer_id);
        CREATE INDEX IF NOT EXISTS idx_fs_pred_customer ON fs_prediction_results(customer_id);
        CREATE TABLE IF NOT EXISTS fs_prediction_batches (
          run_id TEXT PRIMARY KEY,
          model_version TEXT NOT NULL,
          model_name TEXT NOT NULL,
          status TEXT NOT NULL,
          started_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
          updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
          completed_at TEXT,
          error TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_fs_batches_version ON fs_prediction_batches(model_version,started_at);
        ''')


def save(c, result, source='single', batch_run_id=None, overwrite=False):
    """Save one result for a model/transaction; batch never overwrites manual results."""
    values=(result['transaction_id'],result['customer_id'],result['model_version'],result['model_name'],
            float(result['fraud_probability']),float(result['threshold']),int(result['alert']),source,batch_run_id)
    if overwrite:
        c.execute('''INSERT INTO fs_prediction_results
          (transaction_id,customer_id,model_version,model_name,fraud_probability,threshold,alert,source,batch_run_id)
          VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT(transaction_id,model_version) DO UPDATE SET
          customer_id=excluded.customer_id,model_name=excluded.model_name,
          fraud_probability=excluded.fraud_probability,threshold=excluded.threshold,
          alert=excluded.alert,source=excluded.source,batch_run_id=excluded.batch_run_id,
          scored_at=CURRENT_TIMESTAMP''',values)
    else:
        c.execute('''INSERT OR IGNORE INTO fs_prediction_results
          (transaction_id,customer_id,model_version,model_name,fraud_probability,threshold,alert,source,batch_run_id)
          VALUES (?,?,?,?,?,?,?,?,?)''',values)
    return c.execute('SELECT changes()').fetchone()[0]


def backup_legacy_once():
    """Verified SQLite snapshot before the first new-schema initialization.
    Only required if the old prediction table exists and has data.
    """
    path=database_path()
    if not path.exists(): return None
    with closing(sqlite3.connect(str(path),timeout=30)) as source:
        exists=source.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='model_predictions'").fetchone()
        if not exists or not source.execute('SELECT 1 FROM model_predictions LIMIT 1').fetchone(): return None
        already=source.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='fs_prediction_results'").fetchone()
        if already: return None
        target=path.with_name(path.stem+'.before_model_history'+path.suffix)
        if target.exists():
            with closing(sqlite3.connect(str(target))) as saved:
                if saved.execute('PRAGMA quick_check').fetchone()[0]!='ok':
                    raise RuntimeError('Existing recovery snapshot is invalid; migration halted')
            return str(target)
        temporary=Path(str(target)+'.partial')
        # A prior failed startup may have left a partial file. Never treat it as
        # a verified snapshot, and never remove it while Windows holds a lock.
        if temporary.exists():
            for attempt in range(10):
                try:
                    temporary.unlink()
                    break
                except PermissionError:
                    if attempt == 9:
                        raise RuntimeError(
                            f'Cannot access temporary SQLite snapshot {temporary}. '
                            'Close database viewers, pause OneDrive syncing, and retry.'
                        ) from None
                    time.sleep(1)
        with closing(sqlite3.connect(str(temporary), timeout=30)) as copy:
            source.backup(copy)
            if copy.execute('PRAGMA quick_check').fetchone()[0] != 'ok':
                raise RuntimeError('Recovery snapshot verification failed')
        # On Windows, antivirus and cloud-sync tools may briefly hold the
        # completed snapshot. Retry the atomic rename rather than failing startup.
        for attempt in range(15):
            try:
                temporary.replace(target)
                break
            except PermissionError:
                if attempt == 14:
                    raise RuntimeError(
                        f'Windows is locking the SQLite snapshot {temporary}. '
                        'Close database viewers, pause OneDrive syncing, and retry. '
                        'The original database was not modified by this backup step.'
                    ) from None
                time.sleep(1)
        with closing(sqlite3.connect(str(target), timeout=30)) as saved:
            if saved.execute('PRAGMA quick_check').fetchone()[0] != 'ok':
                raise RuntimeError('Final recovery snapshot verification failed')
        return str(target)
