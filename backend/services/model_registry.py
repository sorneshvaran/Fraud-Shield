"""Local, explicit-approval model registry. No model artifacts are overwritten."""
import json
import os
import re
import threading
from datetime import UTC, datetime
from pathlib import Path

import joblib

ROOT = Path(__file__).resolve().parents[2]
MODELS = ROOT / 'models'
ORIGINAL = MODELS / 'fraud_model.pkl'
VERSIONS = MODELS / 'versions'
STATE = MODELS / 'active_model.json'
AUDIT = MODELS / 'model_management_audit.jsonl'
LOCK = threading.RLock()
VERSION_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_-]{0,100}$')


def _now():
    return datetime.now(UTC).isoformat()


def _path(version):
    if version == 'original':
        return ORIGINAL
    if not VERSION_RE.fullmatch(version):
        raise ValueError('Invalid model version identifier')
    return VERSIONS / (version + '.pkl')


def _validate_bundle(bundle):
    if not isinstance(bundle, dict) or not {'model', 'features', 'threshold'} <= set(bundle):
        raise ValueError('Invalid saved model package')
    if not hasattr(bundle['model'], 'predict_proba') or not isinstance(bundle['features'], (list, tuple)):
        raise ValueError('Unsupported saved model')
    if not 0 <= float(bundle['threshold']) <= 1:
        raise ValueError('Invalid saved model threshold')
    return bundle


_CACHE = {}
_CACHE_LOCK = threading.RLock()


def load(version):
    path = _path(version)
    if not path.is_file():
        raise FileNotFoundError('Model version not found')
    # Artifacts are immutable (activation only rewrites active_model.json), so a
    # signature-keyed cache avoids re-unpickling large forests on every request.
    try:
        stat = path.stat()
        key = (stat.st_mtime_ns, stat.st_size)
    except OSError:
        key = None
    if key is not None:
        with _CACHE_LOCK:
            cached = _CACHE.get(str(path))
            if cached is not None and cached[0] == key:
                return cached[1]
    # Only load artifacts generated locally by this trusted project.
    bundle = _validate_bundle(joblib.load(path))
    if key is not None:
        with _CACHE_LOCK:
            _CACHE[str(path)] = (key, bundle)
    return bundle


def active_version():
    if not STATE.exists():
        return 'original'
    obj = json.loads(STATE.read_text(encoding='utf-8'))
    version = obj.get('active_version')
    if not isinstance(version, str):
        raise ValueError('Invalid active-model configuration')
    _path(version)
    return version


def active_bundle():
    with LOCK:
        version = active_version()
        return version, load(version)


def list_models():
    with LOCK:
        current = active_version()
        names = ['original'] + sorted(p.stem for p in VERSIONS.glob('*.pkl') if VERSION_RE.fullmatch(p.stem)) if VERSIONS.exists() else ['original']
        rows = []
        for version in names:
            path = _path(version)
            if not path.exists():
                rows.append({'version': version, 'available': False, 'active': version == current})
                continue
            try:
                bundle = load(version)
                rows.append({'version': version, 'available': True, 'active': version == current,
                             'name': str(bundle.get('model_name', 'FraudShield')),
                             'threshold': float(bundle['threshold']),
                             'feature_count': len(bundle['features']),
                             'status': str(bundle.get('status', 'original' if version == 'original' else 'candidate')),
                             'created_at_utc': bundle.get('created_at_utc')})
            except Exception as exc:
                rows.append({'version': version, 'available': False, 'active': version == current,
                             'error': type(exc).__name__})
        return {'active_version': current, 'models': rows}


def activate(version, approved, reason):
    if approved is not True:
        raise ValueError('Explicit employee approval is required')
    reason = reason.strip()
    if len(reason) < 8 or len(reason) > 500:
        raise ValueError('Provide an activation reason of 8–500 characters')
    with LOCK:
        new_bundle = load(version)
        previous = active_version()
        old_bundle = load(previous)
        if list(new_bundle['features']) != list(old_bundle['features']):
            raise ValueError('Feature schema differs from active model; switching blocked')
        if version == previous:
            return {'active_version': previous, 'previous_version': previous, 'changed': False}
        MODELS.mkdir(parents=True, exist_ok=True)
        payload = {'active_version': version, 'previous_version': previous, 'activated_at_utc': _now(), 'reason': reason}
        temporary = STATE.with_suffix('.json.tmp')
        temporary.write_text(json.dumps(payload, indent=2), encoding='utf-8')
        os.replace(temporary, STATE)
        with AUDIT.open('a', encoding='utf-8') as handle:
            handle.write(json.dumps({'event': 'model_activated', **payload}) + '\n')
        return {'active_version': version, 'previous_version': previous, 'changed': True,
                'note': 'New predictions use this version. Previously stored predictions are not overwritten.'}
