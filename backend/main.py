import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.database import initialize_database
from backend.routers.analytics import router as analytics_router
from backend.routers.assistant import router as assistant_router
from backend.routers.auto_alerts import router as auto_alerts_router
from backend.routers.cases import router as cases_router
from backend.routers.customers import router as customers_router
from backend.routers.explanations import router as explanations_router
from backend.routers.model_evaluation import router as model_evaluation_router
from backend.routers.model_management import router as model_management_router
from backend.routers.monitoring import router as monitoring_router
from backend.routers.multi_model_analysis import router as multi_model_analysis_router
from backend.routers.predictions import router as predictions_router
from backend.routers.transaction_import import router as transaction_import_router
from backend.routers.transactions import router as transactions_router
from backend.services.drift_service import start_monitor, stop_monitor


def _warm_assistant():
    try:
        from backend.services.assistant import warmup
        warmup()
    except Exception:
        pass

@asynccontextmanager
async def lifespan(app):
    initialize_database()
    from backend.services.prediction_history import backup_legacy_once
    from backend.services.prediction_history import (
        initialize as initialize_prediction_history,
    )
    backup_legacy_once()
    initialize_prediction_history()
    from backend.services.import_management import setup
    setup()
    from backend.services.master_excel import initialize_master
    master_recovery = initialize_master()
    from backend.services.auto_scoring import setup as scoring_setup
    from backend.services.auto_scoring import start as scoring_start
    scoring_setup()
    if master_recovery:
        from backend.services.auto_scoring import enqueue
        for recovered_job in master_recovery.get('recovered_jobs', []):
            enqueue(recovered_job)
    scoring_start()
    from backend.services.model_evaluation import recover as recover_evaluations
    recover_evaluations()
    start_monitor()
    threading.Thread(target=_warm_assistant, daemon=True, name='fraudshield-assistant-warmup').start()
    try:
        yield
    finally:
        stop_monitor()
        from backend.services.auto_scoring import shutdown
        shutdown()

app=FastAPI(title='FraudShield API',version='2.0.0',lifespan=lifespan)
app.add_middleware(CORSMiddleware,allow_origins=['http://localhost:5173','http://127.0.0.1:5173',
    'http://localhost:3000','http://127.0.0.1:3000'],allow_credentials=False,
    allow_methods=['GET','POST','PATCH'],allow_headers=['Content-Type','Authorization'])
@app.get('/health',tags=['Health'])
def health():return {'status':'ok','service':'fraudshield-api'}
for router in (transactions_router,multi_model_analysis_router,transaction_import_router,predictions_router,customers_router,analytics_router,
               monitoring_router,explanations_router,cases_router,auto_alerts_router,model_management_router,model_evaluation_router,
               assistant_router):
    app.include_router(router,prefix='/api/v1')

# One lightweight change stream per browser; SQLite reports committed changes only.
import asyncio
import sqlite3

from fastapi import Request
from fastapi.responses import StreamingResponse

from backend.database import PROJECT_ROOT, database_path


@app.get('/api/v1/events', tags=['Synchronization'])
async def synchronization_events(request: Request):
    async def stream():
        conn = sqlite3.connect(database_path(), timeout=0.2)
        try:
            previous = None
            while not await request.is_disconnected():
                try:
                    version = conn.execute('PRAGMA data_version').fetchone()[0]
                    model = PROJECT_ROOT / 'models' / 'active_model.json'
                    signature = (version, model.stat().st_mtime_ns if model.exists() else 0)
                    if signature != previous:
                        previous = signature
                        yield 'event: change\ndata: {}\n\n'
                    else:
                        yield ': heartbeat\n\n'
                except (sqlite3.Error, OSError):
                    pass
                await asyncio.sleep(1)
        finally:
            conn.close()
    return StreamingResponse(stream(), media_type='text/event-stream', headers={'Cache-Control':'no-cache','X-Accel-Buffering':'no'})
