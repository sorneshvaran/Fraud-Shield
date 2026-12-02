@echo off
setlocal
cd /d "%~dp0"
if /i not "%~nx0"=="RESET FRAUDSHIELD.bat" echo Running reset utility
python -c "import sys,pathlib; s=pathlib.Path(sys.argv[1]).read_text(encoding='utf-8'); exec(compile(s.split(chr(10)+'# PYTHON_PAYLOAD'+chr(10),1)[1],sys.argv[1],'exec'))" "%~f0"
if errorlevel 1 echo Reset did not complete. Review the error before restarting.
pause
exit /b
# PYTHON_PAYLOAD
import os, sqlite3, sys, tempfile, socket, shutil
from pathlib import Path
import csv
root = Path.cwd().resolve()
if root.name.lower() != 'fraud shield' or not (root/'backend/database.py').is_file():
    raise SystemExit('Refusing: this is not Fraud Shield.')
for port in (8000,5173):
    with socket.socket() as s:
        if s.connect_ex(('127.0.0.1',port)) == 0:
            raise SystemExit(f'Stop FraudShield first: port {port} is in use.')
db=root/'data/fraudshield.db'; master=root/'data/FraudShield_Master.csv'
for env, path in [('FRAUDSHIELD_DB_PATH',db),('FRAUDSHIELD_MASTER_PATH',master)]:
    if os.getenv(env) and Path(os.environ[env]).expanduser().resolve()!=path.resolve():
        raise SystemExit(f'Refusing alternate {env}')
allowed=set('transactions customers investigation_cases fs_prediction_results fs_prediction_batches fs_imports fs_import_rows fs_scoring_jobs fs_auto_predictions fs_model_evaluations fs_model_evaluation_inputs fs_model_evaluation_results model_predictions fs_adaptive_drift'.split())
paths=[master.with_name('FraudShield_Master.recovery.xlsx'),master.with_name('FraudShield_Master.recovery.tmp')]
for folder,names in [('reports/fraud_intelligence/automatic','state.json baseline.csv baseline.tmp latest.json history.jsonl state.json.tmp latest.json.tmp'),('reports/fraud_intelligence','drift_report.csv drift_metadata.json drift_group_details.csv'),('reports/drift_monitoring','drift_report.csv drift_summary.json drift_report.md'),('reports/drift_monitoring_v2','drift_report.csv drift_summary.json')]:
    paths.extend(root/folder/n for n in names.split())
for p in [db,master,*paths]:
    if not p.resolve().is_relative_to(root): raise SystemExit(f'Unsafe path: {p}')
ref=os.getenv('FRAUDSHIELD_DRIFT_REFERENCE_PATH')
if ref and Path(ref).expanduser().resolve() in [p.resolve() for p in [db,master,*paths]]: raise SystemExit('Configured reference overlaps reset files; refusing.')
if not db.is_file() or not master.is_file(): raise SystemExit('Database or Master CSV missing.')
conn=sqlite3.connect(db.as_uri()+'?mode=rw',uri=True,timeout=2)
try:
    tables={r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}
    if tables-allowed or not {'transactions','customers'}<=tables: raise RuntimeError(f'Unexpected schema: {tables-allowed}')
    before=db.stat().st_size
    if shutil.disk_usage(db.parent).free < 2*before:
        raise RuntimeError('Insufficient free disk space for safe database compaction.')
    print('Tables to clear:', ', '.join(sorted(tables)))
    if input('Permanent reset. Close Excel and all servers. Type RESET: ')!='RESET': raise SystemExit('Cancelled.')
    from backend.services.master_excel import MASTER_COLUMNS

    if len(MASTER_COLUMNS) != 45:
        raise RuntimeError('Unexpected Master CSV schema')

    fd,name=tempfile.mkstemp(suffix='.csv',dir=master.parent)
    os.close(fd)
    tmp=Path(name)

    try:
        with tmp.open('w',encoding='utf-8',newline='') as handle:
            csv.writer(handle).writerow(MASTER_COLUMNS)
            handle.flush()
            os.fsync(handle.fileno())

        conn.execute('PRAGMA foreign_keys=OFF'); conn.execute('BEGIN EXCLUSIVE')
        for t in sorted(tables): conn.execute(f'DELETE FROM "{t}"')
        if conn.execute("SELECT 1 FROM sqlite_master WHERE name='sqlite_sequence'").fetchone(): conn.execute('DELETE FROM sqlite_sequence')
        if conn.execute('PRAGMA foreign_key_check').fetchone(): raise RuntimeError('Foreign key check failed')
        if conn.execute('PRAGMA integrity_check').fetchone()[0]!='ok': raise RuntimeError('Integrity check failed')
        conn.commit()
        os.replace(tmp,master)
    except BaseException:
        conn.rollback(); raise
    finally: tmp.unlink(missing_ok=True)
    for p in paths: p.unlink(missing_ok=True)
    for t in sorted(tables):
        count=conn.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0]; print(f'{t}: {count}')
        if count: raise RuntimeError('Nonempty table')
    with master.open(encoding='utf-8',newline='') as handle:
        reader=csv.reader(handle)
        if next(reader)!=list(MASTER_COLUMNS) or next(reader,None) is not None:
            raise RuntimeError('Master CSV reset verification failed')

    print('Master CSV columns:',len(MASTER_COLUMNS))
    print('Master CSV records: 0')
    print('Compacting SQLite database...')
    conn.execute('VACUUM')
    conn.execute('PRAGMA wal_checkpoint(TRUNCATE)')
    if conn.execute('PRAGMA integrity_check').fetchall()!=[('ok',)]:
        raise RuntimeError('Post-compaction integrity check failed')
    after=db.stat().st_size
    print(f'Database before: {before/1024**2:.2f} MiB')
    print(f'Database after: {after/1024**2:.2f} MiB')
    print(f'Space recovered: {(before-after)/1024**2:.2f} MiB')
    print('RESET COMPLETE. Master CSV headers retained; monitoring snapshot cleared.')
finally: conn.close()
