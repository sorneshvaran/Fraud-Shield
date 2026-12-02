"""Persistent import history for irreversible, confirmed Excel master imports."""
import json
from datetime import UTC, datetime

from backend.database import get_connection


def now(): return datetime.now(UTC).isoformat()

def setup():
    with get_connection() as c:
        c.executescript('''
        CREATE TABLE IF NOT EXISTS fs_imports(
          job_id TEXT PRIMARY KEY, filename TEXT NOT NULL, created_at TEXT NOT NULL,
          status TEXT NOT NULL, preview_json TEXT, result_json TEXT, error TEXT,
          undone_at TEXT, undo_reason TEXT);
        CREATE TABLE IF NOT EXISTS fs_import_rows(
          job_id TEXT NOT NULL, kind TEXT NOT NULL, record_id TEXT NOT NULL,
          PRIMARY KEY(job_id,kind,record_id));
        CREATE INDEX IF NOT EXISTS idx_fs_import_rows_record ON fs_import_rows(kind,record_id);
        ''')

def create(job_id,filename):
    with get_connection() as c:
        c.execute('INSERT INTO fs_imports(job_id,filename,created_at,status) VALUES (?,?,?,?)',(job_id,filename,now(),'previewing'))

def update(job_id,status,field=None,value=None):
    with get_connection() as c:
        if field:
            c.execute(f'UPDATE fs_imports SET status=?,{field}=? WHERE job_id=?',(status,json.dumps(value) if field.endswith('_json') else value,job_id))
        else:c.execute('UPDATE fs_imports SET status=? WHERE job_id=?',(status,job_id))

def history():
    with get_connection() as c:
        c.row_factory=__import__('sqlite3').Row
        rows=c.execute('SELECT * FROM fs_imports ORDER BY created_at DESC LIMIT 100').fetchall()
        return [dict(r) for r in rows]

