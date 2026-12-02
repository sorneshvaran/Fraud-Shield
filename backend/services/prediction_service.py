# Past-only, single-transaction scoring using the saved FraudShield Pipeline.

# All customer histories are restricted to timestamps STRICTLY earlier than target.

# The source dataset used naive local timestamps; configure FRAUDSHIELD_SOURCE_TIMEZONE

# (default Asia/Kolkata) to match the timezone assumed at CSV import.
import math
import os
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
from fastapi import HTTPException

from backend.database import get_connection

ROOT = Path(__file__).resolve().parents[2]
MODEL_PATH = ROOT / 'models' / 'fraud_model.pkl'

def artifact():
    """Resolve the explicitly selected active model on each request."""
    from backend.services.model_registry import active_bundle
    try:
        _, bundle = active_bundle()
        return bundle
    except Exception as exc:
        raise HTTPException(503, f'Active model unavailable: {type(exc).__name__}') from exc


def source_timezone():
    try:
        name = os.getenv('FRAUDSHIELD_SOURCE_TIMEZONE', 'Asia/Kolkata')
        if name == 'Asia/Kolkata':
            return timezone(timedelta(hours=5, minutes=30))
        if name == 'UTC':
            return UTC
        return ZoneInfo(name)
    except Exception as exc:
        raise HTTPException(503, 'Invalid FRAUDSHIELD_SOURCE_TIMEZONE setting') from exc

def parse_utc(value):
    return datetime.fromisoformat(str(value).replace('Z', '+00:00')).astimezone(UTC)

def parse_account(value):
    if not value:
        return None
    dt = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=source_timezone())
    return dt.astimezone(UTC)

def safe_float(value):
    try:
        return float(value) if value is not None and math.isfinite(float(value)) else np.nan
    except (TypeError, ValueError, OverflowError):
        return np.nan

def get_context(transaction_id, connection=None):
    from contextlib import nullcontext
    with (get_connection() if connection is None else nullcontext(connection)) as conn:
        tx = conn.execute('SELECT * FROM transactions WHERE transaction_id=?', (transaction_id,)).fetchone()
        if tx is None:
            raise HTTPException(404, 'Transaction not found')
        tx = dict(tx)
        customer = conn.execute('SELECT * FROM customers WHERE customer_id=?', (tx['customer_id'],)).fetchone()
        if customer is None:
            raise HTTPException(409, 'Customer profile missing')
        # Indexed customer_id+timestamp lookup; excludes same-time and future rows.
        history = [dict(r) for r in conn.execute('''
            SELECT timestamp, amount, transaction_status, merchant_id, payee_id, device_id
            FROM transactions WHERE customer_id=? AND timestamp<?
            ORDER BY timestamp ASC, transaction_id ASC
        ''', (tx['customer_id'], tx['timestamp']))]
    return tx, dict(customer), history

def make_features(tx, customer, history):
    utc = parse_utc(tx['timestamp'])
    local = utc.astimezone(source_timezone())
    age_date = parse_account(customer.get('account_creation_date'))
    age_days = (utc - age_date).days if age_date else np.nan
    coords = [safe_float(customer.get('customer_registered_latitude')),
              safe_float(customer.get('customer_registered_longitude')),
              safe_float(tx.get('transaction_latitude')),safe_float(tx.get('transaction_longitude'))]
    distance = np.nan
    if all(math.isfinite(v) for v in coords):
        lat1, lon1, lat2, lon2 = map(math.radians, coords)
        dlat, dlon = lat2-lat1, lon2-lon1
        a = math.sin(dlat/2)**2 + math.cos(lat1)*math.cos(lat2)*math.sin(dlon/2)**2
        distance = 12742*math.asin(math.sqrt(max(0,min(1,a))))
    # Histories are strictly before the target timestamp, never same-time rows.
    hist = [(parse_utc(r['timestamp']),r) for r in history]
    h1 = [r for t,r in hist if t >= utc-timedelta(hours=1)]
    h24 = [r for t,r in hist if t >= utc-timedelta(days=1)]
    h7 = [r for t,r in hist if t >= utc-timedelta(days=7)]
    h30 = [(t,r) for t,r in hist if t >= utc-timedelta(days=30)]
    eligible = [safe_float(r['amount']) for _,r in hist if r['transaction_status']=='SUCCESS'
                and safe_float(r['amount'])>0]
    mean = float(np.mean(eligible)) if eligible else np.nan
    std = float(np.std(eligible,ddof=1)) if len(eligible)>=2 else np.nan
    amount = safe_float(tx['amount'])
    recent = [safe_float(r['amount']) for _,r in h30 if r['transaction_status']=='SUCCESS'
              and safe_float(r['amount'])>0]
    recent_avg = float(np.mean(recent)) if recent else np.nan
    devices = [r['device_id'] for _,r in hist if r.get('device_id')]
    prior_merchants = {r['merchant_id'] for _,r in hist if r.get('merchant_id')}
    prior_payees = {r['payee_id'] for _,r in hist if r.get('payee_id')}
    merchant, payee = tx.get('merchant_id'), tx.get('payee_id')
    prior_hours = [t.astimezone(source_timezone()).hour for t,_ in h30]
    if prior_hours:
        unusual = int(min(min(abs(local.hour-h),24-abs(local.hour-h)) for h in prior_hours)>4)
    else:
        unusual = 0
    f = {
        'amount':amount,
        'card_present':safe_float(tx.get('card_present')),
        'is_international':safe_float(tx.get('is_international')),
        'transaction_hour':local.hour,'transaction_day':local.weekday(),
        'is_weekend':int(local.weekday()>=5),
        'account_age_days':age_days,'distance_from_home_km':distance,
        'device_change':int(bool(tx.get('device_id')) and bool(devices) and tx['device_id']!=devices[-1]),
        'transactions_last_1h':len(h1),'transactions_last_24h':len(h24),
        'failed_attempts_24h':sum(r['transaction_status']=='FAILED' for r in h24),
        'customer_prior_transaction_count':len(eligible),
        'customer_avg_amount_prior':mean,'customer_std_amount_prior':std,
        'amount_deviation_ratio':amount/mean if mean>0 else np.nan,
        'unusual_transaction_time':unusual,
        'new_merchant_for_customer':int(bool(merchant) and merchant not in prior_merchants),
        'new_payee':int(bool(payee) and payee not in prior_payees),
        'has_time_history':int(bool(h30)),
        'has_merchant_history':int(bool(merchant) and bool(prior_merchants)),
        'has_payee_history':int(bool(payee) and bool(prior_payees)),
        'hours_since_last_transaction':(utc-hist[-1][0]).total_seconds()/3600 if hist else np.nan,
        'transactions_last_7d':len(h7),'transactions_last_30d':len(h30),
        'unique_payees_last_30d':len({r['payee_id'] for _,r in h30 if r.get('payee_id')}),
        'amount_vs_recent_average':amount/recent_avg if recent_avg>0 else np.nan,
        'transaction_type':tx.get('transaction_type') or np.nan,
        'transaction_subtype':tx.get('transaction_subtype') or np.nan,
        'merchant_category':tx.get('merchant_category') or np.nan,
    }
    return f

def predict(transaction_id, include_context=False, model_version=None):
    tx, customer, history = get_context(transaction_id)
    if model_version is None:
        version, bundle = __import__("backend.services.model_registry", fromlist=["active_bundle"]).active_bundle()
    else:
        version = model_version
        bundle = __import__("backend.services.model_registry", fromlist=["load"]).load(version)
    feature_names = list(bundle['features'])
    f = make_features(tx,customer,history)
    missing = set(feature_names)-set(f)
    if missing:
        raise HTTPException(503, 'Unsupported model features: '+', '.join(sorted(missing)))
    X = pd.DataFrame([{name:f[name] for name in feature_names}],columns=feature_names)
    try:
        prob = float(bundle['model'].predict_proba(X)[0,1])
    except Exception as exc:
        raise HTTPException(503, f'Model inference failed: {type(exc).__name__}: {exc}') from exc
    threshold = float(bundle['threshold'])
    result = {'transaction_id':transaction_id,'customer_id':tx['customer_id'],
              'fraud_probability':prob,'threshold':threshold,'alert':prob>=threshold,
              'model_name':str(bundle.get('model_name','FraudShield')),'model_version':version,
              'interpretation':'Model alert, not confirmed fraud' if prob>=threshold else 'No model alert; not a guarantee of legitimacy',
              'source_timezone':str(source_timezone())}
    return (result, X, bundle) if include_context else result
