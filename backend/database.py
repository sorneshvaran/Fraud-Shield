"""SQLite connection and idempotent schema initialization for FraudShield."""
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB = PROJECT_ROOT / "data" / "fraudshield.db"

def database_path() -> Path:
    return Path(os.getenv("FRAUDSHIELD_DB_PATH", str(DEFAULT_DB))).expanduser().resolve()

@contextmanager
def get_connection():
    path = database_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=30)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

def initialize_database():
    with get_connection() as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS transactions (
            transaction_id TEXT PRIMARY KEY,
            customer_id TEXT NOT NULL,
            timestamp TEXT NOT NULL,
            amount REAL NOT NULL CHECK(amount >= 0),
            currency TEXT,
            merchant_id TEXT,
            merchant_category TEXT,
            transaction_type TEXT,
            transaction_subtype TEXT,
            payee_id TEXT,
            device_id TEXT,
            transaction_status TEXT,
            card_present INTEGER,
            is_international INTEGER,
            transaction_latitude REAL,
            transaction_longitude REAL,
            raw_json TEXT NOT NULL
        )""")
        conn.execute("""CREATE TABLE IF NOT EXISTS customers (
            customer_id TEXT PRIMARY KEY,
            customer_registered_latitude REAL,
            customer_registered_longitude REAL,
            account_creation_date TEXT
        )""")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_tx_customer_time ON transactions(customer_id, timestamp)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_tx_timestamp ON transactions(timestamp)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_tx_status ON transactions(transaction_status)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_tx_customer_status_time ON transactions(customer_id, transaction_status, timestamp)")
        conn.execute("""CREATE TABLE IF NOT EXISTS investigation_cases (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            transaction_id TEXT NOT NULL UNIQUE,
            status TEXT NOT NULL CHECK(status IN ('open','investigating','closed')),
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            FOREIGN KEY(transaction_id) REFERENCES transactions(transaction_id)
        )""")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_cases_status ON investigation_cases(status, updated_at)")
