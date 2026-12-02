"""Two-sheet XLSX import with durable status recovery and truthful progress."""
import json
import logging
import os
import tempfile
import threading
import uuid
from pathlib import Path

from fastapi import APIRouter, File, HTTPException, UploadFile
from pydantic import BaseModel

from backend.database import get_connection
from backend.services import import_management as management
from backend.services.import_service import (
    MAX_BYTES,
    ImportFormatError,
    import_transactions,
    preview_workbook,
)

router = APIRouter(prefix='/transactions', tags=['Transactions'])
_lock = threading.RLock()
_jobs = {}
_active = None

class ConfirmRequest(BaseModel):
    verified_correct_file: bool
    accepts_no_undo: bool
    filename: str


def _progress(job_id):
    def update(stage, processed, total):
        with _lock:
            job = _jobs.get(job_id)
            if job is not None:
                job.update(stage=stage, processed=int(processed or 0), total=int(total or 0))
    return update


def _history_job(job_id):
    """Return durable terminal state after reload; never invent a successful result."""
    management.setup()
    with get_connection() as conn:
        conn.row_factory = None  # Keep independent of custom row factory.
        cursor = conn.execute('SELECT * FROM fs_imports WHERE job_id=?', (job_id,))
        columns = [x[0] for x in cursor.description]
        row = cursor.fetchone()
    if row is None:
        return None
    record = dict(zip(columns, row))
    status = record.get('status')
    try:
        preview = json.loads(record['preview_json']) if record.get('preview_json') else None
    except (ValueError, TypeError):
        preview = None
    try:
        result = json.loads(record['result_json']) if record.get('result_json') else None
    except (ValueError, TypeError):
        result = None
    # In-memory preview files are not recoverable after a restart.
    if status in ('awaiting_confirmation', 'previewing'):
        return dict(job_id=job_id, filename=record.get('filename'), status='preview_expired',
                    stage='preview_expired', processed=0, total=0, preview=preview,
                    error='Preview session expired after backend restart. Upload and preview the file again.')
    if status == 'processing':
        return dict(job_id=job_id, filename=record.get('filename'), status='interrupted',
                    stage='interrupted', processed=0, total=0,
                    error='Backend restarted before final import status was recorded. Check import history and database before retrying.')
    return dict(job_id=job_id, filename=record.get('filename'), status=status,
                stage='completed' if status == 'completed' else status,
                processed=0, total=0, preview=preview, result=result, error=record.get('error'))


def _preview(job_id, path, filename):
    global _active
    try:
        preview = preview_workbook(filename, path, _progress(job_id))
        management.update(job_id, 'awaiting_confirmation', 'preview_json', preview)
        with _lock:
            _jobs[job_id].update(status='awaiting_confirmation', stage='ready', processed=0, total=0, preview=preview)
    except Exception as exc:
        logging.getLogger(__name__).exception('Import preview failed')
        message = str(exc) if isinstance(exc, ImportFormatError) else 'Preview failed; check backend logs'
        management.update(job_id, 'failed', 'error', message)
        with _lock:
            _jobs[job_id].update(status='failed', error=message)
        try: os.unlink(path)
        except OSError: pass
    finally:
        with _lock: _active = None


def _commit(job_id, path, filename):
    global _active
    try:
        result = import_transactions(filename, path, _progress(job_id), job_id=job_id)
        management.update(job_id, 'master_sync_pending', 'result_json', result)
        _progress(job_id)('master_transactions', 0, 0)
        from backend.services.master_excel import sync_master
        sync_master(progress=_progress(job_id))
        result['master_saved'] = True
        result['message'] = 'New valid records saved to the permanent master CSV. No post-import undo is available.'
        management.update(job_id, 'completed', 'result_json', result)
        if result.get('inserted', 0):
            try:
                from backend.services.auto_scoring import enqueue
                enqueue(job_id)
            except Exception:
                logging.getLogger(__name__).exception('Import committed but auto scoring could not be queued')
        # Fire-and-forget monitoring only after both SQLite and master CSV are saved.
        if result.get('inserted', 0):
            try:
                from backend.services.drift_service import request_monitoring
                request_monitoring()
            except Exception:
                logging.getLogger(__name__).exception('Import completed; drift monitor could not be notified')
        with _lock:
            if job_id in _jobs:
                _jobs[job_id].update(status='completed', stage='completed', processed=1, total=1, result=result)
    except Exception as exc:
        logging.getLogger(__name__).exception('Import or master save failed')
        with get_connection() as conn:
            record = conn.execute('SELECT status FROM fs_imports WHERE job_id=?', (job_id,)).fetchone()
        pending = bool(record and record[0] == 'master_sync_pending')
        message = ('Database import committed, but master CSV save failed. Do not import another file. '
                   'Close any open master CSV and restart backend to retry synchronization.'
                   if pending else str(exc) if isinstance(exc, (ImportFormatError, ValueError))
                   else 'Import failed before commit. Check backend logs.')
        management.update(job_id, 'master_sync_pending' if pending else 'failed', 'error', message)
        with _lock:
            if job_id in _jobs:
                _jobs[job_id].update(status='master_sync_pending' if pending else 'failed', error=message)
    finally:
        try: os.unlink(path)
        except OSError: pass
        with _lock: _active = None

@router.post('/import', status_code=202)
async def upload(file: UploadFile = File(...)):
    global _active
    if not file.filename or Path(file.filename).suffix.lower() != '.xlsx':
        raise HTTPException(422, 'Only Excel .xlsx workbooks are accepted')
    management.setup()
    with get_connection() as c:
        if c.execute("SELECT 1 FROM fs_imports WHERE status='master_sync_pending' LIMIT 1").fetchone():
            raise HTTPException(503, 'Master CSV synchronization is pending. Restart backend to retry before importing.')
    with _lock:
        if _active: raise HTTPException(409, 'Another preview or import is running')
        _active = 'uploading'
    path = None
    try:
        with tempfile.NamedTemporaryFile(suffix='.xlsx', delete=False) as tmp:
            path = tmp.name
            size = 0
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if MAX_BYTES and size > MAX_BYTES:
                    raise HTTPException(413, 'Configured upload size limit exceeded')
                tmp.write(chunk)
        if not size: raise HTTPException(422, 'Workbook is empty')
        job_id = uuid.uuid4().hex
        management.create(job_id, Path(file.filename).name)
        with _lock:
            _jobs[job_id] = dict(job_id=job_id, filename=Path(file.filename).name,
                                 path=path, status='previewing', stage='previewing',
                                 processed=0, total=0, error=None)
            _active = job_id
        threading.Thread(target=_preview, args=(job_id, path, file.filename), daemon=True).start()
        return {'job_id': job_id, 'filename': Path(file.filename).name, 'status': 'previewing'}
    except Exception:
        if path:
            try: os.unlink(path)
            except OSError: pass
        with _lock: _active = None
        raise
    finally:
        await file.close()

@router.get('/import/history')
def history():
    management.setup()
    return {'data': management.history()}

@router.get('/import/active')
def active_import():
    """Report whether a preview or import is currently running.

    Model management reads this to keep model activation disabled while rows are
    being read or written. Declared before ``/import/{job_id}`` so the literal
    path is not swallowed by the job id route.
    """
    with _lock:
        token = _active
        job = _jobs.get(token) if token else None
        if token:
            return {'active': True,
                    'job_id': token if job else None,
                    'status': (job or {}).get('status') or 'uploading',
                    'filename': (job or {}).get('filename')}
    return {'active': False}


@router.get('/import/{job_id}')
def status(job_id: str):
    with _lock:
        job = _jobs.get(job_id)
        if job:
            return {k: v for k, v in job.items() if k != 'path'}
    persisted = _history_job(job_id)
    if persisted is None:
        raise HTTPException(404, 'Unknown import job')
    return persisted

@router.post('/import/{job_id}/confirm', status_code=202)
def confirm(job_id: str, body: ConfirmRequest):
    global _active
    with _lock:
        job = _jobs.get(job_id)
        if not job: raise HTTPException(404, 'Preview session expired; upload again')
        if job['status'] != 'awaiting_confirmation': raise HTTPException(409, 'Job is not awaiting confirmation')
        preview = job.get('preview') or {}
        new_customers = int((preview.get('customers') or {}).get('new') or 0)
        new_transactions = int((preview.get('transactions') or {}).get('new') or 0)
        if new_customers + new_transactions == 0:
            raise HTTPException(422, 'No new valid records to import. Cancel this preview and upload a corrected workbook.')
        if not (body.verified_correct_file and body.accepts_no_undo):
            raise HTTPException(422, 'Both permanent-import acknowledgments are required')
        if body.filename != job['filename']:
            raise HTTPException(422, 'Confirmed filename does not match uploaded workbook')
        if _active: raise HTTPException(409, 'Another import is active')
        if not os.path.isfile(job['path']): raise HTTPException(410, 'Uploaded workbook no longer available')
        _active = job_id
        job.update(status='processing', stage='customers', processed=0, total=0)
        management.update(job_id, 'processing')
        threading.Thread(target=_commit, args=(job_id, job['path'], job['filename']), daemon=True).start()
    return {'job_id': job_id, 'status': 'processing'}

@router.post('/import/{job_id}/cancel')
def cancel(job_id: str):
    with _lock:
        job = _jobs.get(job_id)
        if not job: raise HTTPException(404, 'Preview session expired')
        if job['status'] != 'awaiting_confirmation':
            raise HTTPException(409, 'Only unconfirmed previews can be canceled')
        job['status'] = 'cancelled'
        path = job['path']
        management.update(job_id, 'cancelled')
    try: os.unlink(path)
    except OSError: pass
    return {'status': 'cancelled'}
