"""On-demand, idempotent four-model scoring with model-specific SHAP explanations.

No batch progress is modified. No existing prediction is overwritten.
"""
from __future__ import annotations

import math
import threading
from functools import lru_cache

import numpy as np
import pandas as pd
from fastapi import HTTPException

from backend.database import get_connection
from backend.services import model_registry
from backend.services.prediction_history import initialize, save
from backend.services.prediction_service import get_context, make_features

VERSIONS = ('original', 'hist_gradient_boosting', 'random_forest', 'logistic_regression')
_LOCKS = {version: threading.RLock() for version in VERSIONS}


def _stored(transaction_id, version):
    with get_connection() as con:
        row = con.execute('''SELECT transaction_id,customer_id,model_version,model_name,
            fraud_probability,threshold,alert,source,scored_at
            FROM fs_prediction_results WHERE transaction_id=? AND model_version=?''',
            (transaction_id, version)).fetchone()
    return dict(row) if row else None


def _model_row(row, status):
    return {**row, 'alert': bool(row['alert']), 'prediction_status': status}


def _features_for(bundle, feature_values):
    names = list(bundle['features'])
    missing = set(names) - set(feature_values)
    if missing:
        raise ValueError('Missing features: ' + ', '.join(sorted(missing)))
    return pd.DataFrame([{name: feature_values[name] for name in names}], columns=names)


def _score_missing(transaction_id, tx, features, version):
    # Lock protects same-process requests; UNIQUE(transaction_id,model_version)
    # plus INSERT OR IGNORE protects concurrent requests across processes.
    with _LOCKS[version]:
        saved = _stored(transaction_id, version)
        if saved is not None:
            return _model_row(saved, 'reused')
        bundle = model_registry.load(version)
        X = _features_for(bundle, features)
        probability = float(bundle['model'].predict_proba(X)[0, 1])
        threshold = float(bundle['threshold'])
        if not math.isfinite(probability) or not 0 <= probability <= 1:
            raise ValueError('Model returned invalid probability')
        result = {'transaction_id': transaction_id, 'customer_id': tx['customer_id'],
                  'model_version': version, 'model_name': str(bundle.get('model_name', version)),
                  'fraud_probability': probability, 'threshold': threshold,
                  'alert': probability >= threshold}
        with get_connection() as con:
            inserted = save(con, result, source='transaction_analysis', overwrite=False)
        saved = _stored(transaction_id, version)
        if saved is None:
            raise RuntimeError('Prediction was not persisted')
        return _model_row(saved, 'created' if inserted else 'reused')


def analyze(transaction_id: str, *, explain: bool = True, top_n: int = 10):
    if not transaction_id.strip():
        raise HTTPException(422, 'Transaction ID is required')
    if not 1 <= top_n <= 30:
        raise HTTPException(422, 'top_n must be between 1 and 30')
    initialize()
    tx, customer, history = get_context(transaction_id.strip())
    features = make_features(tx, customer, history)
    results = []
    for version in VERSIONS:
        try:
            result = _score_missing(tx['transaction_id'], tx, features, version)
            if explain:
                try:
                    result['explanation'] = explain_prediction(version, features, top_n)
                except Exception as exc:
                    result['explanation'] = {'status': 'unavailable', 'error': f'{type(exc).__name__}: {exc}'}
            results.append(result)
        except Exception as exc:
            results.append({'model_version': version, 'prediction_status': 'failed',
                            'error': f'{type(exc).__name__}: {exc}'})
    successful = [r for r in results if r['prediction_status'] != 'failed']
    alerts = sum(bool(r['alert']) for r in successful)
    return {'transaction_id': tx['transaction_id'], 'customer_id': tx['customer_id'],
            'transaction': {k: tx.get(k) for k in ('timestamp','amount','currency','merchant_category','transaction_status')},
            'models': results, 'completed_models': len(successful), 'total_models': len(VERSIONS),
            'alerting_models': alerts,
            'model_disagreement': len(successful) >= 2 and 0 < alerts < len(successful),
            'note': 'Alerts are model signals, not verified fraud. Existing scores are reused; SHAP describes the current model artifact.'}


@lru_cache(maxsize=8)
def _background(version):
    """Small, real, past-only feature sample as SHAP reference distribution.

    Cache is process-local; model artifacts should not be replaced in place.
    """
    with get_connection() as con:
        n = con.execute('SELECT COUNT(*) FROM transactions').fetchone()[0]
        if not n:
            raise ValueError('No transactions available for SHAP background')
        # Distributed deterministic offsets, avoiding expensive ORDER BY RANDOM().
        offsets = sorted({min(n - 1, int(n * i / 12)) for i in range(12)})
        ids = [con.execute('SELECT transaction_id FROM transactions LIMIT 1 OFFSET ?', (i,)).fetchone()[0]
               for i in offsets]
    bundle = model_registry.load(version)
    examples = []
    for tx_id in ids:
        try:
            tx, customer, hist = get_context(tx_id)
            examples.append(_features_for(bundle, make_features(tx, customer, hist)).iloc[0])
        except Exception:
            continue
    if len(examples) < 2:
        raise ValueError('Insufficient reference transactions for SHAP')
    return pd.DataFrame(examples, columns=list(bundle['features']))


def _numeric_shap_inputs(background, target):
    """Represent mixed-type model inputs numerically for SHAP's masker.

    SHAP's permutation masker performs numeric subtraction internally. Passing
    raw categorical strings raises TypeError: unsupported operand type(s) for -.
    The inverse conversion below reconstructs the original input values before
    every model prediction; category codes are *not* passed to the model.
    """
    columns = list(target.columns)
    sample = pd.concat([background[columns], target[columns]], ignore_index=True)
    numeric = {}
    category_lookup = {}
    for name in columns:
        col = sample[name]
        if pd.api.types.is_numeric_dtype(col):
            numeric[name] = True
        else:
            # Object columns can contain numbers and strings. Preserve all
            # values as categories unless conversion is unambiguously numeric.
            numeric[name] = False
            unique = list(pd.unique(col.dropna()))
            category_lookup[name] = unique

    def encode(frame):
        result = pd.DataFrame(index=range(len(frame)))
        for name in columns:
            col = frame[name].reset_index(drop=True)
            if numeric[name]:
                result[name] = pd.to_numeric(col, errors='coerce').astype(float)
            else:
                mapping = {v: i for i, v in enumerate(category_lookup[name])}
                result[name] = col.map(mapping).astype(float)
        return result[columns].to_numpy(dtype=float)

    def decode(rows):
        arr = np.asarray(rows, dtype=float).reshape(-1, len(columns))
        result = pd.DataFrame(index=range(len(arr)))
        for i, name in enumerate(columns):
            if numeric[name]:
                result[name] = arr[:, i]
            else:
                choices = category_lookup[name]
                decoded = []
                for value in arr[:, i]:
                    if np.isnan(value):
                        decoded.append(np.nan)
                    else:
                        idx = int(round(value))
                        if idx < 0 or idx >= len(choices) or abs(value-idx)>1e-7:
                            raise ValueError('Invalid encoded category for '+name)
                        decoded.append(choices[idx])
                result[name] = decoded
        return result[columns]

    return encode(background), encode(target), decode


def explain_prediction(version, features, top_n=10):
    import shap
    bundle = model_registry.load(version)
    model = bundle['model']
    X = _features_for(bundle, features)
    background = _background(version)
    background_encoded, target_encoded, decode = _numeric_shap_inputs(background, X)

    def positive_probability(rows):
        frame = decode(rows)
        return np.asarray(model.predict_proba(frame)[:, 1], dtype=float)

    masker = shap.maskers.Independent(background_encoded, max_samples=len(background_encoded))
    explainer = shap.Explainer(positive_probability, masker, algorithm='permutation')
    values = explainer(target_encoded, max_evals=max(2 * len(X.columns) + 1, 101))
    contribution = np.asarray(values.values)[0]
    if contribution.ndim != 1 or len(contribution) != len(X.columns):
        raise ValueError('Unexpected SHAP explanation dimensions')
    base = float(np.asarray(values.base_values).reshape(-1)[0])
    expected = float(model.predict_proba(X)[0, 1])
    reconstructed = base + float(contribution.sum())
    if not np.isfinite(reconstructed) or abs(reconstructed - expected) > 0.02:
        raise ValueError('SHAP contributions do not reconstruct model probability')
    ranked = sorted(zip(X.columns, contribution), key=lambda v: abs(float(v[1])), reverse=True)
    return {'status': 'available', 'method': 'SHAP permutation explainer',
            'units': 'probability difference from SHAP reference (not causal effect)',
            'baseline_probability': base, 'model_probability': expected,
            'reference_transactions': len(background),
            'contributions': [{'feature': name, 'shap_value': float(value)}
                              for name, value in ranked[:top_n]],
            'note': 'Explanations reflect the currently installed model and reference data, which may differ from an older saved prediction.'}
