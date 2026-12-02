"""Streaming, atomic two-sheet XLSX import with bounded-memory batches."""
import json
import math
import os
import sqlite3
from datetime import UTC, date, datetime
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.utils.datetime import from_excel

from backend.database import get_connection

# Zero means no application-level file-size cap; physical disk and XLSX limits still apply.
MAX_BYTES = max(0, int(os.getenv('FRAUDSHIELD_IMPORT_MAX_MB', '0'))) * 1024 * 1024
BATCH_SIZE = max(100, min(20000, int(os.getenv('FRAUDSHIELD_IMPORT_BATCH_SIZE', '5000'))))
FIELDS = ('transaction_id','customer_id','timestamp','amount','currency','merchant_id',
          'merchant_category','transaction_type','transaction_subtype','payee_id','device_id',
          'transaction_status','card_present','is_international','transaction_latitude','transaction_longitude')
REQUIRED = ('transaction_id','customer_id','timestamp','amount')
CUSTOMER_FIELDS = ('customer_id','account_creation_date','customer_registered_latitude','customer_registered_longitude')

class ImportFormatError(ValueError):
    pass

def _blank(value):
    return value is None or (isinstance(value, str) and not value.strip())

def _number(value, field, low=None, high=None):
    if _blank(value): return None
    try: result = float(value)
    except (TypeError, ValueError, OverflowError): raise ValueError(f'{field} must be numeric')
    if not math.isfinite(result) or (low is not None and result < low) or (high is not None and result > high):
        raise ValueError(f'{field} is outside the allowed range')
    return result

def _bool(value):
    if _blank(value): return None
    if isinstance(value, bool): return int(value)
    v = str(value).strip().lower()
    if v in ('1','true','yes','y'): return 1
    if v in ('0','false','no','n'): return 0
    raise ValueError('boolean fields must be true/false, yes/no or 1/0')

def _id(value, field):
    if _blank(value) or isinstance(value, bool): raise ValueError(f'{field} is required or invalid')
    if isinstance(value, float) and value.is_integer(): value = int(value)
    result = str(value).strip()
    if len(result) > 128: raise ValueError(f'{field} is too long')
    return result

def _datetime(value, field):
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        try:
            if not math.isfinite(float(value)) or value < 1 or value > 2958465: raise ValueError()
            value = from_excel(value)
        except (ValueError, OverflowError, TypeError):
            raise ValueError(f"{field} must be a valid Excel date or ISO datetime")
    if isinstance(value, datetime): dt = value
    elif isinstance(value, date): dt = datetime(value.year, value.month, value.day)
    else:
        try: dt = datetime.fromisoformat(str(value).strip().replace('Z', '+00:00'))
        except (ValueError, TypeError): raise ValueError(f'{field} must be a valid date or ISO datetime')
    if dt.tzinfo is None: dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC).isoformat().replace('+00:00','Z')

def _clean_customer(raw):
    for key in CUSTOMER_FIELDS:
        if _blank(raw.get(key)): raise ValueError(f'{key} is required')
    return {'customer_id':_id(raw['customer_id'],'customer_id'),
            'account_creation_date':_datetime(raw['account_creation_date'],'account_creation_date'),
            'customer_registered_latitude':_number(raw['customer_registered_latitude'],'customer_registered_latitude',-90,90),
            'customer_registered_longitude':_number(raw['customer_registered_longitude'],'customer_registered_longitude',-180,180)}

def _clean_transaction(raw):
    for key in REQUIRED:
        if _blank(raw.get(key)): raise ValueError(f'{key} is required')
    d = {k:(v.strip() if isinstance(v,str) else v) for k,v in raw.items() if k in FIELDS}
    d['transaction_id'] = _id(d['transaction_id'],'transaction_id')
    d['customer_id'] = _id(d['customer_id'],'customer_id')
    d['timestamp'] = _datetime(d['timestamp'],'timestamp')
    d['amount'] = _number(d['amount'],'amount',0)
    for k in ('card_present','is_international'): d[k] = _bool(d.get(k))
    d['transaction_latitude'] = _number(d.get('transaction_latitude'),'transaction_latitude',-90,90)
    d['transaction_longitude'] = _number(d.get('transaction_longitude'),'transaction_longitude',-180,180)
    for k in FIELDS:
        if k not in d or _blank(d[k]): d[k] = None
        elif isinstance(d[k],str) and len(d[k]) > 500: raise ValueError(f'{k} is too long')
    # Preserve supplied labels without treating predictions as ground truth.
    label = raw.get('class')
    if not _blank(label):
        if str(label).strip() not in ('0','1','0.0','1.0'):
            raise ValueError('Class must be 0 or 1 when supplied')
        d['Class'] = int(float(label))
    if not _blank(raw.get('fraud_type')):
        d['fraud_type'] = str(raw['fraud_type']).strip()
    return d

def _sheet_rows(sheet, allowed, required):
    iterator = sheet.iter_rows(values_only=True)
    header = next(iterator, None)
    if not header: raise ImportFormatError(f'{sheet.title}: missing headers')
    names = [str(v).strip().lower() if v is not None else '' for v in header]
    if any(not n for n in names) or len(set(names)) != len(names):
        raise ImportFormatError(f'{sheet.title}: column names must be nonempty and unique')
    missing = [n for n in required if n not in names]
    if missing: raise ImportFormatError(f'{sheet.title}: missing columns: {", ".join(missing)}')
    unknown = [n for n in names if n not in allowed]
    if unknown: raise ImportFormatError(f'{sheet.title}: unknown columns: {", ".join(unknown)}')
    for row_number, values in enumerate(iterator, 2):
        if all(_blank(v) for v in values): continue
        yield row_number, dict(zip(names, values))

def import_transactions(filename, path, progress=None, job_id=None):
    """Stream Excel rows into SQLite; both sheets commit or roll back together.

    progress(stage, processed, total) is a best-effort callback. Processed counts
    include invalid/duplicate rows. File is opened in read-only streaming mode.
    """
    if Path(filename).suffix.lower() != '.xlsx': raise ImportFormatError('Only .xlsx files are allowed')
    try: workbook = load_workbook(path, read_only=True, data_only=True, keep_links=False)
    except Exception as exc: raise ImportFormatError('Unable to read Excel workbook') from exc
    try:
        names = {name.strip().lower():name for name in workbook.sheetnames}
        if len(workbook.sheetnames) != 2 or set(names) != {'transactions','customers'}:
            raise ImportFormatError('Workbook must contain exactly two sheets named Transactions and Customers')
        customer_sheet = workbook[names['customers']]
        transaction_sheet = workbook[names['transactions']]
        # Validate both header sets BEFORE writing anything.
        customers_iter = _sheet_rows(customer_sheet,CUSTOMER_FIELDS,CUSTOMER_FIELDS)
        transactions_iter = _sheet_rows(transaction_sheet,FIELDS+('class','fraud_type'),REQUIRED)
        # Force header validation (generator is lazy) without retaining rows.
        def prepare(sheet,allowed,required):
            header = next(sheet.iter_rows(min_row=1,max_row=1,values_only=True),None)
            if not header: raise ImportFormatError(f'{sheet.title}: missing headers')
            cols = [str(v).strip().lower() if v is not None else '' for v in header]
            if any(not c for c in cols) or len(cols)!=len(set(cols)):
                raise ImportFormatError(f'{sheet.title}: column names must be nonempty and unique')
            missing = set(required)-set(cols); unknown = set(cols)-set(allowed)
            if missing: raise ImportFormatError(f'{sheet.title}: missing columns: {", ".join(sorted(missing))}')
            if unknown: raise ImportFormatError(f'{sheet.title}: unknown columns: {", ".join(sorted(unknown))}')
        prepare(customer_sheet,CUSTOMER_FIELDS,CUSTOMER_FIELDS)
        prepare(transaction_sheet,FIELDS+('class','fraud_type'),REQUIRED)
        total_customers = max(0, (customer_sheet.max_row or 1) - 1)
        total_transactions = max(0, (transaction_sheet.max_row or 1) - 1)
        result = {'filename':Path(filename).name,'rows_read':0,'inserted':0,'duplicates_skipped':0,
                  'invalid_skipped':0,'unknown_customers_skipped':0,'customers_rows_read':0,
                  'customers_inserted':0,'customers_duplicates_skipped':0,'customers_invalid_skipped':0,
                  'errors':[]}
        def report_error(sheet,row,reason,txid=None):
            if len(result['errors']) < 50:
                item = {'sheet':sheet,'row':row,'reason':str(reason)}
                if txid is not None: item['transaction_id'] = txid
                result['errors'].append(item)
        def update(stage,count,total):
            if progress: progress(stage,count,total)
        with get_connection() as conn:
            # Explicit transaction prevents partial imports on unexpected errors.
            conn.execute('BEGIN IMMEDIATE')
            try:
                update('customers',0,total_customers)
                batch = []
                def flush_customers():
                    if not batch: return
                    before = conn.total_changes
                    inserted = 0
                    for values in batch:
                        row = conn.execute('INSERT OR IGNORE INTO customers (customer_id,account_creation_date,customer_registered_latitude,customer_registered_longitude) VALUES (?,?,?,?) RETURNING customer_id',values).fetchone()
                        if row:
                            inserted += 1
                            if job_id: conn.execute('INSERT INTO fs_import_rows(job_id,kind,record_id) VALUES (?,?,?)',(job_id,'customer',row[0]))
                    result['customers_inserted'] += inserted
                    result['customers_duplicates_skipped'] += len(batch)-inserted
                    batch.clear()
                for row,raw in customers_iter:
                    result['customers_rows_read'] += 1
                    try: d = _clean_customer(raw)
                    except ValueError as exc:
                        result['customers_invalid_skipped'] += 1; report_error('Customers',row,exc)
                    else:
                        batch.append(tuple(d[k] for k in CUSTOMER_FIELDS))
                    if len(batch)>=BATCH_SIZE: flush_customers()
                    if result['customers_rows_read']%BATCH_SIZE==0: update('customers',result['customers_rows_read'],total_customers)
                flush_customers()
                update('customers',result['customers_rows_read'],total_customers)
                # Transactions: per-row INSERT OR IGNORE allows duplicate IDs to be skipped
                # without keeping a million IDs in RAM; SQLite indexes handle lookups.
                update('transactions',0,total_transactions)
                sql = f"INSERT OR IGNORE INTO transactions ({','.join(FIELDS)},raw_json) VALUES ({','.join('?' for _ in range(len(FIELDS)+1))})"
                tx_batch=[]
                def flush_transactions():
                    if not tx_batch: return
                    before = conn.total_changes
                    inserted = 0
                    for values in tx_batch:
                        row=conn.execute(sql+' RETURNING transaction_id',values).fetchone()
                        if row:
                            inserted += 1
                            if job_id: conn.execute('INSERT INTO fs_import_rows(job_id,kind,record_id) VALUES (?,?,?)',(job_id,'transaction',row[0]))
                    result['inserted'] += inserted
                    result['duplicates_skipped'] += len(tx_batch)-inserted
                    tx_batch.clear()
                # Cached customer IDs are bounded by batch size, not whole dataset.
                customer_cache={}
                for row,raw in transactions_iter:
                    result['rows_read'] += 1
                    try: d = _clean_transaction(raw)
                    except ValueError as exc:
                        result['invalid_skipped'] += 1; report_error('Transactions',row,exc)
                    else:
                        cid=d['customer_id']
                        if cid not in customer_cache:
                            if len(customer_cache)>=BATCH_SIZE: customer_cache.clear()
                            customer_cache[cid]=bool(conn.execute('SELECT 1 FROM customers WHERE customer_id=?',(cid,)).fetchone())
                        if not customer_cache[cid]:
                            result['unknown_customers_skipped'] += 1
                            report_error('Transactions',row,'Customer ID not found in the database or Customers sheet',d['transaction_id'])
                        else:
                            tx_batch.append(tuple(d[k] for k in FIELDS)+(json.dumps(d,allow_nan=False),))
                    if len(tx_batch)>=BATCH_SIZE: flush_transactions()
                    if result['rows_read']%BATCH_SIZE==0: update('transactions',result['rows_read'],total_transactions)
                flush_transactions()
                # Reject before committing if the permanent two-sheet Excel master
                # cannot represent all accumulated records.
                from backend.services.master_excel import check_capacity
                check_capacity(conn)
                if job_id:
                    # Durable recovery marker in the SAME transaction as the data.
                    # A process crash after commit cannot silently leave a stale XLSX.
                    conn.execute("UPDATE fs_imports SET status='master_sync_pending', result_json=? WHERE job_id=?",(json.dumps(result),job_id))
                conn.commit()
            except Exception:
                conn.rollback()
                raise
        update('completed',result['rows_read'],result['rows_read'])
        result['message'] = ('Both sheets imported. New transactions will be checked by automatic drift monitoring on its next scheduled run.' if result['inserted'] else 'Both sheets processed. No new transactions inserted.')
        return result
    finally:
        workbook.close()


def preview_workbook(filename,path,progress=None):
    if Path(filename).suffix.lower()!='.xlsx':raise ImportFormatError('Only .xlsx files are allowed')
    try: wb=load_workbook(path,read_only=True,data_only=True,keep_links=False)
    except Exception as exc:raise ImportFormatError('Unable to read Excel workbook') from exc
    try:
        if len(wb.sheetnames)!=2 or {n.strip().lower() for n in wb.sheetnames}!={'transactions','customers'}:
            raise ImportFormatError('Workbook must contain exactly two sheets: Transactions and Customers')
        sheets={n.strip().lower():wb[n] for n in wb.sheetnames}
        result={'customers':{'rows':0,'new':0,'existing':0,'invalid':0},'transactions':{'rows':0,'new':0,'existing':0,'invalid':0,'unknown_customer':0},'errors':[]}
        # A temporary on-disk table tracks duplicate IDs within the workbook.
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            scratch=sqlite3.connect(str(Path(td)/'preview.sqlite'))
            try:
                scratch.executescript('CREATE TABLE customers(id TEXT PRIMARY KEY);CREATE TABLE transactions(id TEXT PRIMARY KEY);')
                with get_connection() as c:
                    for sheet_name,allowed,required,clean,kind in (
                        ('customers',CUSTOMER_FIELDS,CUSTOMER_FIELDS,_clean_customer,'customers'),
                        ('transactions',FIELDS+('class','fraud_type'),REQUIRED,_clean_transaction,'transactions')):
                        sh=sheets[sheet_name]
                        # The iterator validates headers even if the sheet has no rows.
                        header=next(sh.iter_rows(min_row=1,max_row=1,values_only=True),None)
                        if not header:raise ImportFormatError(f'{sheet_name}: missing headers')
                        cols=[str(v).strip().lower() if v is not None else '' for v in header]
                        if any(not x for x in cols) or len(set(cols))!=len(cols) or set(required)-set(cols) or set(cols)-set(allowed):
                            raise ImportFormatError(f'{sheet_name}: invalid or missing columns')
                        for row,raw in _sheet_rows(sh,allowed,required):
                            stats=result[kind];stats['rows']+=1
                            try:d=clean(raw)
                            except ValueError as exc:
                                stats['invalid']+=1
                                if len(result['errors'])<30:result['errors'].append({'sheet':sheet_name,'row':row,'reason':str(exc)})
                                continue
                            key=d['customer_id'] if kind=='customers' else d['transaction_id']
                            if not scratch.execute(f'INSERT OR IGNORE INTO {kind}(id) VALUES (?) RETURNING id',(key,)).fetchone():
                                stats['existing']+=1;continue
                            if c.execute(f'SELECT 1 FROM {kind} WHERE {"customer_id" if kind=="customers" else "transaction_id"}=?',(key,)).fetchone():
                                stats['existing']+=1;continue
                            if kind=='transactions':
                                cid=d['customer_id']
                                if not (c.execute('SELECT 1 FROM customers WHERE customer_id=?',(cid,)).fetchone() or scratch.execute('SELECT 1 FROM customers WHERE id=?',(cid,)).fetchone()):
                                    stats['unknown_customer']+=1;continue
                            stats['new']+=1
                            if progress and stats['rows']%BATCH_SIZE==0:progress('preview_' + kind,stats['rows'],max(0, (sh.max_row or 1) - 1))
                        if progress: progress('preview_' + kind, stats['rows'], max(stats['rows'], (sh.max_row or 1)-1))
            finally:scratch.close()
        return result
    finally:wb.close()
