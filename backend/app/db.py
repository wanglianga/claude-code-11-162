"""SQLite 连接与 schema。所有金额列为 INTEGER，单位：人民币分。"""
from __future__ import annotations

import os
import sqlite3
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = BASE_DIR / "data" / "app.db"


def db_path() -> Path:
    p = Path(os.environ.get("APP_DB_PATH", str(DEFAULT_DB_PATH)))
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


SCHEMA_SQL = """
PRAGMA journal_mode=WAL;

CREATE TABLE IF NOT EXISTS app_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    username TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    name TEXT NOT NULL,
    role TEXT NOT NULL CHECK(role IN ('employee','manager','finance','cashier','admin')),
    department TEXT NOT NULL DEFAULT '',
    manager_id INTEGER REFERENCES users(id),
    active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS org_changes (
    id INTEGER PRIMARY KEY,
    employee_id INTEGER NOT NULL REFERENCES users(id),
    old_manager_id INTEGER REFERENCES users(id),
    new_manager_id INTEGER NOT NULL REFERENCES users(id),
    reason TEXT NOT NULL DEFAULT '',
    changed_by INTEGER REFERENCES users(id),
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
    token TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    created_at TEXT NOT NULL,
    last_seen TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS trips (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    employee_id INTEGER NOT NULL REFERENCES users(id),
    purpose TEXT NOT NULL,
    destinations TEXT NOT NULL DEFAULT '[]',
    start_date TEXT NOT NULL,
    end_date TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'draft'
        CHECK(status IN ('draft','submitted','approved','rejected','cancelled','completed')),
    scope_note TEXT NOT NULL DEFAULT '',
    approved_scope_json TEXT NOT NULL DEFAULT '{}',
    submitted_manager_id INTEGER REFERENCES users(id),
    submitted_at TEXT,
    approved_by INTEGER REFERENCES users(id),
    approved_at TEXT,
    approve_note TEXT NOT NULL DEFAULT '',
    rejected_by INTEGER REFERENCES users(id),
    rejected_at TEXT,
    reject_reason TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_trips_employee ON trips(employee_id);
CREATE INDEX IF NOT EXISTS idx_trips_status ON trips(status);

CREATE TABLE IF NOT EXISTS receipts (
    id INTEGER PRIMARY KEY,
    receipt_no TEXT NOT NULL,
    issuer TEXT NOT NULL DEFAULT '',
    kind TEXT NOT NULL DEFAULT 'other',
    title TEXT NOT NULL DEFAULT '',
    total_cents INTEGER NOT NULL CHECK(total_cents >= 0),
    currency TEXT NOT NULL DEFAULT 'CNY',
    service_start TEXT,
    service_end TEXT,
    period_evidence TEXT NOT NULL DEFAULT '',
    file_name TEXT NOT NULL DEFAULT '',
    file_aliases TEXT NOT NULL DEFAULT '[]',
    content_sha256 TEXT NOT NULL DEFAULT '',
    sample_json TEXT NOT NULL DEFAULT '{}',
    registered_by INTEGER NOT NULL REFERENCES users(id),
    created_at TEXT NOT NULL,
    UNIQUE(receipt_no, issuer)
);
CREATE INDEX IF NOT EXISTS idx_receipts_hash ON receipts(content_sha256);

CREATE TABLE IF NOT EXISTS reports (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    employee_id INTEGER NOT NULL REFERENCES users(id),
    trip_id INTEGER NOT NULL REFERENCES trips(id),
    title TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'draft'
        CHECK(status IN ('draft','submitted','needs_supplement','verified','settling','settled','closed','cancelled')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    submitted_at TEXT,
    closed_at TEXT,
    reopen_count INTEGER NOT NULL DEFAULT 0,
    note TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_reports_employee ON reports(employee_id);
CREATE INDEX IF NOT EXISTS idx_reports_trip ON reports(trip_id);

CREATE TABLE IF NOT EXISTS expense_lines (
    id INTEGER PRIMARY KEY,
    report_id INTEGER NOT NULL REFERENCES reports(id) ON DELETE CASCADE,
    seq INTEGER NOT NULL DEFAULT 1,
    receipt_id INTEGER NOT NULL REFERENCES receipts(id),
    category TEXT NOT NULL DEFAULT '其他',
    description TEXT NOT NULL DEFAULT '',
    payer_type TEXT NOT NULL DEFAULT 'self'
        CHECK(payer_type IN ('self','company','third_party')),
    payer_name TEXT NOT NULL DEFAULT '',
    paid_cents INTEGER NOT NULL CHECK(paid_cents >= 0),
    business_cents INTEGER NOT NULL DEFAULT 0 CHECK(business_cents >= 0),
    private_cents INTEGER NOT NULL DEFAULT 0 CHECK(private_cents >= 0),
    service_start TEXT,
    service_end TEXT,
    period_basis TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'draft'
        CHECK(status IN ('draft','submitted','approved','returned','rejected','denied','cancelled')),
    recognized_cents INTEGER,
    verify_note TEXT NOT NULL DEFAULT '',
    verified_by INTEGER REFERENCES users(id),
    verified_at TEXT,
    supplement_request TEXT NOT NULL DEFAULT '',
    supplement_evidence TEXT NOT NULL DEFAULT '',
    supplement_file TEXT NOT NULL DEFAULT '',
    returned_at TEXT,
    return_count INTEGER NOT NULL DEFAULT 0,
    denied_reason TEXT NOT NULL DEFAULT '',
    denied_by INTEGER REFERENCES users(id),
    denied_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_lines_report ON expense_lines(report_id);
-- 一张票据在“有效占用”状态下只能被一条费用行认领（硬约束兜底；服务层另有完整占用判定）
CREATE UNIQUE INDEX IF NOT EXISTS ux_lines_receipt_active
    ON expense_lines(receipt_id)
    WHERE status IN ('draft','submitted','approved','returned');

CREATE TABLE IF NOT EXISTS loans (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    trip_id INTEGER NOT NULL REFERENCES trips(id),
    employee_id INTEGER NOT NULL REFERENCES users(id),
    requested_cents INTEGER NOT NULL CHECK(requested_cents > 0),
    approved_cents INTEGER,
    status TEXT NOT NULL DEFAULT 'submitted'
        CHECK(status IN ('submitted','approved','disbursed','settled','closed','rejected','cancelled')),
    reason TEXT NOT NULL DEFAULT '',
    submitted_at TEXT NOT NULL,
    approved_by INTEGER REFERENCES users(id),
    approved_at TEXT,
    approve_note TEXT NOT NULL DEFAULT '',
    rejected_by INTEGER REFERENCES users(id),
    rejected_at TEXT,
    reject_reason TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_loans_employee ON loans(employee_id);
CREATE INDEX IF NOT EXISTS idx_loans_trip ON loans(trip_id);

CREATE TABLE IF NOT EXISTS settlements (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    report_id INTEGER NOT NULL UNIQUE REFERENCES reports(id),
    trip_id INTEGER NOT NULL REFERENCES trips(id),
    employee_id INTEGER NOT NULL REFERENCES users(id),
    loan_id INTEGER NOT NULL REFERENCES loans(id),
    recognized_total_cents INTEGER NOT NULL,
    loan_balance_cents INTEGER NOT NULL,
    offset_cents INTEGER NOT NULL,
    net_payable_cents INTEGER NOT NULL,
    repayment_due_cents INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'open'
        CHECK(status IN ('open','awaiting_payment','awaiting_repayment','completed')),
    created_by INTEGER REFERENCES users(id),
    created_at TEXT NOT NULL,
    completed_at TEXT
);

CREATE TABLE IF NOT EXISTS adjustments (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    report_id INTEGER NOT NULL REFERENCES reports(id),
    line_id INTEGER REFERENCES expense_lines(id),
    employee_id INTEGER NOT NULL REFERENCES users(id),
    amount_cents INTEGER NOT NULL CHECK(amount_cents > 0),
    kind TEXT NOT NULL DEFAULT 'recovery',
    reason TEXT NOT NULL,
    evidence TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'open'
        CHECK(status IN ('open','partially_repaid','repaid')),
    created_by INTEGER REFERENCES users(id),
    created_at TEXT NOT NULL,
    repaid_cents INTEGER NOT NULL DEFAULT 0,
    resolved_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_adjustments_report ON adjustments(report_id);
CREATE INDEX IF NOT EXISTS idx_adjustments_employee ON adjustments(employee_id);

CREATE TABLE IF NOT EXISTS payment_orders (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    direction TEXT NOT NULL CHECK(direction IN ('out','in')),
    kind TEXT NOT NULL CHECK(kind IN ('loan_disbursement','net_settlement','repayment','recovery_repayment')),
    employee_id INTEGER NOT NULL REFERENCES users(id),
    amount_cents INTEGER NOT NULL CHECK(amount_cents > 0),
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK(status IN ('pending','succeeded','failed','unknown')),
    account_label TEXT NOT NULL DEFAULT '',
    receipt_ref TEXT NOT NULL DEFAULT '',
    sim_script TEXT NOT NULL DEFAULT 'normal',
    sim_step INTEGER NOT NULL DEFAULT 0,
    query_count INTEGER NOT NULL DEFAULT 0,
    gateway_ref TEXT NOT NULL DEFAULT '',
    fail_reason TEXT NOT NULL DEFAULT '',
    loan_id INTEGER REFERENCES loans(id),
    report_id INTEGER REFERENCES reports(id),
    settlement_id INTEGER REFERENCES settlements(id),
    adjustment_id INTEGER REFERENCES adjustments(id),
    created_by INTEGER REFERENCES users(id),
    executed_by INTEGER REFERENCES users(id),
    executed_at TEXT,
    settled_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_payments_status ON payment_orders(status);
CREATE INDEX IF NOT EXISTS idx_payments_loan ON payment_orders(loan_id);
CREATE INDEX IF NOT EXISTS idx_payments_settlement ON payment_orders(settlement_id);
CREATE INDEX IF NOT EXISTS idx_payments_adjustment ON payment_orders(adjustment_id);

CREATE TABLE IF NOT EXISTS ledger_entries (
    id INTEGER PRIMARY KEY,
    event_key TEXT NOT NULL,
    occurred_at TEXT NOT NULL,
    account TEXT NOT NULL,
    direction TEXT NOT NULL CHECK(direction IN ('debit','credit')),
    amount_cents INTEGER NOT NULL CHECK(amount_cents > 0),
    ref_type TEXT NOT NULL DEFAULT '',
    ref_id INTEGER,
    memo TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_ledger_account ON ledger_entries(account);
CREATE INDEX IF NOT EXISTS idx_ledger_event ON ledger_entries(event_key);
CREATE INDEX IF NOT EXISTS idx_ledger_time ON ledger_entries(occurred_at, id);

CREATE TABLE IF NOT EXISTS audit_logs (
    id INTEGER PRIMARY KEY,
    actor_id INTEGER REFERENCES users(id),
    actor_name TEXT NOT NULL DEFAULT '',
    action TEXT NOT NULL,
    entity_type TEXT NOT NULL DEFAULT '',
    entity_id TEXT NOT NULL DEFAULT '',
    detail_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_audit_time ON audit_logs(created_at);
"""


def connect(db_file: Path | str | None = None) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_file or db_path()), timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=30000")
    return conn


def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA_SQL)
    conn.commit()


def get_db():
    """FastAPI 依赖：每请求一个连接。"""
    conn = connect()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
