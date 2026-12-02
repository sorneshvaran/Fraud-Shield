
import time
from datetime import datetime, timedelta
from threading import Lock

from fastapi import APIRouter, Query

from backend.database import get_connection

router = APIRouter(prefix='/analytics', tags=['Analytics'])


# ============================================================
# OVERVIEW CACHE CONFIGURATION
# ============================================================

_OVERVIEW_CACHE = None
_OVERVIEW_CACHE_TIME = 0.0
_OVERVIEW_CACHE_TTL = 10
_OVERVIEW_LOCK = Lock()


# ============================================================
# 1. DASHBOARD OVERVIEW (OPTIMIZED)
# ============================================================

@router.get('/overview')
def overview():
    global _OVERVIEW_CACHE, _OVERVIEW_CACHE_TIME

    now = time.monotonic()

    # Return cached data if it is still valid.
    if (
        _OVERVIEW_CACHE is not None
        and now - _OVERVIEW_CACHE_TIME < _OVERVIEW_CACHE_TTL
    ):
        return _OVERVIEW_CACHE

    # Prevent concurrent requests from repeating expensive queries.
    with _OVERVIEW_LOCK:

        # Check again in case another request refreshed the cache.
        now = time.monotonic()

        if (
            _OVERVIEW_CACHE is not None
            and now - _OVERVIEW_CACHE_TIME < _OVERVIEW_CACHE_TTL
        ):
            return _OVERVIEW_CACHE

        with get_connection() as c:
            tx = c.execute('''
                SELECT
                    COUNT(*) total_transactions,
                    COUNT(DISTINCT customer_id) active_customers,
                    COALESCE(SUM(amount), 0) total_amount,
                    COALESCE(AVG(amount), 0) average_amount,
                    COALESCE(
                        SUM(
                            CASE
                                WHEN transaction_status = 'FAILED'
                                THEN 1
                                ELSE 0
                            END
                        ),
                        0
                    ) failed_transactions
                FROM transactions
            ''').fetchone()

            customers = c.execute(
                'SELECT COUNT(*) FROM customers'
            ).fetchone()[0]

        result = {
            'transactions': dict(tx),
            'registered_customers': customers,
            'note': (
                'Transaction metrics only; fraud labels and '
                'predictions are not stored in this table.'
            )
        }

        # Update cache after successful database queries.
        _OVERVIEW_CACHE = result
        _OVERVIEW_CACHE_TIME = time.monotonic()

        return result


# ============================================================
# 2. MERCHANT CATEGORY ANALYTICS
# ============================================================

@router.get('/merchant-categories')
def merchant_categories(limit: int = Query(10, ge=1, le=50), all_categories: bool = False):
    """Combine categories that differ only in case or surrounding whitespace."""

    with get_connection() as c:
        rows = c.execute('''
            SELECT
                CASE
                    WHEN merchant_category IS NULL
                         OR TRIM(merchant_category) = ''
                        THEN 'UNKNOWN'
                    ELSE UPPER(TRIM(merchant_category))
                END AS category,
                COUNT(*) AS transaction_count,
                SUM(amount) AS total_amount
            FROM transactions
            GROUP BY
                CASE
                    WHEN merchant_category IS NULL
                         OR TRIM(merchant_category) = ''
                        THEN 'UNKNOWN'
                    ELSE UPPER(TRIM(merchant_category))
                END
            ORDER BY transaction_count DESC, category ASC
            LIMIT ?
        ''', (-1 if all_categories else limit,)).fetchall()

    return {'data': [dict(r) for r in rows]}


# ============================================================
# 3. TRANSACTION TRENDS
# ============================================================

@router.get('/transaction-trends')
def trends(days: int = Query(30, ge=1, le=365), full_history: bool = False):
    if full_history:
        return adaptive_trends()

    with get_connection() as c:
        rows = c.execute('''
            SELECT
                substr(timestamp, 1, 10) date,
                COUNT(*) transaction_count,
                SUM(amount) total_amount
            FROM transactions
            WHERE timestamp >= strftime(
                '%Y-%m-%dT%H:%M:%S',
                (SELECT MAX(timestamp) FROM transactions),
                ?
            )
            GROUP BY substr(timestamp, 1, 10)
            ORDER BY date
        ''', (f'-{days} days',)).fetchall()

    return {
        'data': [dict(r) for r in rows],
        'timezone': 'UTC'
    }


# ============================================================
# 4. TRANSACTION STATUS DISTRIBUTION
# ============================================================

@router.get('/status-distribution')
def status_distribution():

    with get_connection() as c:
        rows = c.execute('''
            SELECT
                COALESCE(transaction_status, 'Unknown') status,
                COUNT(*) count
            FROM transactions
            GROUP BY transaction_status
            ORDER BY count DESC
        ''').fetchall()

    return {'data': [dict(r) for r in rows]}


def adaptive_trends():
    # Aggregate in SQLite; never transfer individual transactions to the browser.
    with get_connection() as c:
        bounds = c.execute("SELECT MIN(datetime(timestamp)), MAX(datetime(timestamp)) FROM transactions").fetchone()
        if not bounds[0]:
            return {'data': [], 'interval': 'day', 'interval_label': 'Full history', 'timezone': 'UTC'}
        start, end = (datetime.fromisoformat(v) for v in bounds)
        span = (end.date() - start.date()).days + 1
        if span == 1:
            interval, label, expr = 'hour', 'Hourly', "strftime('%Y-%m-%d %H:00:00', timestamp)"
        elif span <= 31:
            interval, label, expr = 'day', 'Daily', 'date(timestamp)'
        elif span <= 90:
            interval, label, expr = '3day', '3-day groups', "date(?, '+' || (CAST((julianday(date(timestamp))-julianday(?))/3 AS INTEGER)*3) || ' days')"
        elif span <= 180:
            interval, label, expr = 'week', 'Weekly', "date(timestamp, '-' || ((CAST(strftime('%w',timestamp) AS INTEGER)+6)%7) || ' days')"
        elif span <= 730:
            interval, label, expr = 'month', 'Monthly', "date(timestamp,'start of month')"
        elif span <= 1826:
            interval, label, expr = 'quarter', 'Quarterly', "printf('%04d-%02d-01', CAST(strftime('%Y',timestamp) AS INTEGER), ((CAST(strftime('%m',timestamp) AS INTEGER)-1)/3)*3+1)"
        else:
            interval, label, expr = 'year', 'Yearly', "date(timestamp,'start of year')"
        params = (start.date().isoformat(),)*2 if interval == '3day' else ()
        rows = c.execute(f"SELECT {expr} AS date, COUNT(*) AS transaction_count, SUM(amount) AS total_amount FROM transactions WHERE datetime(timestamp) IS NOT NULL GROUP BY 1 ORDER BY 1", params).fetchall()
    by_date = {r['date']: dict(r) for r in rows}
    if not by_date:
        return {'data': [], 'interval': interval, 'interval_label': label, 'timezone': 'UTC'}
    cursor = datetime.fromisoformat(min(by_date)); last = datetime.fromisoformat(max(by_date)); result = []
    while cursor <= last:
        key = cursor.strftime('%Y-%m-%d %H:00:00') if interval == 'hour' else cursor.date().isoformat()
        result.append(by_date.get(key, {'date': key, 'transaction_count': 0, 'total_amount': 0}))
        if interval in ('month','quarter','year'):
            month = cursor.year*12+cursor.month-1+{'month':1,'quarter':3,'year':12}[interval]
            cursor = cursor.replace(year=month//12, month=month%12+1, day=1)
        else:
            cursor += {'hour':timedelta(hours=1),'day':timedelta(days=1),'3day':timedelta(days=3),'week':timedelta(days=7)}[interval]
    return {'data': result, 'interval': interval, 'interval_label': label, 'timezone': 'UTC', 'start': bounds[0], 'end': bounds[1]}
