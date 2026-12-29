"""SQLite storage and reproducible starting state for the simulation."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .fixtures import MARKETS

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY, value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY, client_id TEXT NOT NULL, symbol TEXT NOT NULL,
    side TEXT NOT NULL, lots REAL NOT NULL, price REAL NOT NULL, notional REAL NOT NULL,
    route TEXT NOT NULL, venue TEXT NOT NULL, status TEXT NOT NULL,
    reason TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS payments (
    id INTEGER PRIMARY KEY, client_id TEXT NOT NULL, direction TEXT NOT NULL,
    amount REAL NOT NULL, status TEXT NOT NULL, rail TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS kyc (
    id INTEGER PRIMARY KEY, client_id TEXT NOT NULL, document_type TEXT NOT NULL,
    scenario TEXT NOT NULL, confidence INTEGER NOT NULL, flags TEXT NOT NULL,
    status TEXT NOT NULL, summary TEXT NOT NULL, reviewer TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS tickets (
    id INTEGER PRIMARY KEY, client_id TEXT NOT NULL, language TEXT NOT NULL,
    category TEXT NOT NULL, message TEXT NOT NULL, draft TEXT NOT NULL, status TEXT NOT NULL,
    reviewer TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS coach (
    id INTEGER PRIMARY KEY, client_id TEXT NOT NULL, signal TEXT NOT NULL,
    message TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS approvals (
    id INTEGER PRIMARY KEY, kind TEXT NOT NULL, value TEXT NOT NULL,
    reason TEXT NOT NULL, status TEXT NOT NULL, reviewer TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS audit (
    id INTEGER PRIMARY KEY, category TEXT NOT NULL, action TEXT NOT NULL, actor TEXT NOT NULL,
    entity_id TEXT NOT NULL, detail TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS orders_symbol ON orders(symbol, status);
CREATE INDEX IF NOT EXISTS payments_client ON payments(client_id, status);
CREATE INDEX IF NOT EXISTS kyc_client ON kyc(client_id, status);
"""

BASE_PNL = 4_860.0
DEFAULT_POLICY = {
    "halted": False, "halt_reason": "", "max_b_lots": 1.0, "drawdown_cap": 12_500.0,
    "default_exposure_cap": 250_000.0, "scenario": "normal", "version": 1,
    "venue_status": "Online", "shock_pnl": None,
}

PREFIXES = {"orders": "ORD", "payments": "PAY", "kyc": "KYC", "tickets": "TKT",
            "coach": "COA", "approvals": "APR", "audit": "EVT"}


def timestamp(minutes_ago: int = 0) -> str:
    return (datetime.now(timezone.utc) - timedelta(minutes=minutes_ago)).isoformat(timespec="seconds")


def identifier(table: str, row_id: int) -> str:
    return f"{PREFIXES[table]}-{row_id:04d}"


@contextmanager
def connect(path: Path, *, write: bool = False):
    connection = sqlite3.connect(path, timeout=10)
    connection.row_factory = sqlite3.Row
    try:
        connection.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def initialize(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    try:
        connection.execute("PRAGMA journal_mode=WAL")
        connection.executescript(SCHEMA)
    finally:
        connection.close()
    with connect(path, write=True) as database:
        if not database.execute("SELECT 1 FROM settings WHERE key = 'policy'").fetchone():
            seed(database)


def get_policy(database: sqlite3.Connection) -> dict:
    return json.loads(database.execute("SELECT value FROM settings WHERE key = 'policy'").fetchone()[0])


def write_policy(database: sqlite3.Connection, policy: dict) -> None:
    database.execute("INSERT OR REPLACE INTO settings VALUES ('policy', ?)", (json.dumps(policy),))


def insert(database: sqlite3.Connection, table: str, **values) -> str:
    if table not in PREFIXES:
        raise ValueError("Unknown record table")
    columns = ", ".join(values)
    parameters = ", ".join("?" for _ in values)
    cursor = database.execute(f"INSERT INTO {table} ({columns}) VALUES ({parameters})", tuple(values.values()))
    return identifier(table, cursor.lastrowid)


def audit(database: sqlite3.Connection, category: str, action: str, actor: str, entity_id: str,
          detail: str, *, created_at: str | None = None) -> None:
    insert(database, "audit", category=category, action=action, actor=actor, entity_id=entity_id,
           detail=detail, created_at=created_at or timestamp())


def seed(database: sqlite3.Connection) -> None:
    for table in PREFIXES:
        database.execute(f"DELETE FROM {table}")
    write_policy(database, DEFAULT_POLICY)

    seed_orders = (
        ("CL-1002", "EURUSD", "Buy", 2.80, "A-Book", "Atlas Liquidity", "Professional flow sent to the primary LP."),
        ("CL-1001", "EURUSD", "Buy", 0.90, "B-Book", "Internal book", "Standard flow stayed inside the internal exposure limit."),
        ("CL-1003", "GBPUSD", "Sell", 0.65, "B-Book", "Internal book", "Standard flow stayed inside the internal exposure limit."),
        ("CL-1002", "NAS100", "Buy", 17.00, "A-Book", "Atlas Liquidity", "Professional flow sent to the primary LP."),
        ("CL-1005", "XAUUSD", "Buy", 0.40, "B-Book", "Internal book", "Gold allocation stayed inside the internal exposure limit."),
        ("CL-1002", "EURUSD", "Sell", 1.30, "LP Netting", "Atlas Liquidity", "Offset 1.30 lots against the existing external EURUSD position."),
        ("CL-1005", "BTCUSD", "Buy", 1.40, "A-Book", "Atlas Liquidity", "Order size exceeded the B-Book lot threshold."),
    )
    for sequence, (client_id, symbol, side, lots, route, venue, reason) in enumerate(seed_orders):
        market = MARKETS[symbol]
        created = timestamp(142 - sequence * 17)
        order_id = insert(database, "orders", client_id=client_id, symbol=symbol, side=side, lots=lots,
                          price=market["price"], notional=round(market["price"] * market["size"] * lots, 2),
                          route=route, venue=venue, status="Filled", reason=reason, created_at=created)
        audit(database, "Execution", "Order filled", "Routing Engine", order_id,
              f"{side} {lots:.2f} {symbol} via {route}.", created_at=created)

    for client_id, direction, amount, minutes in (("CL-1001", "Deposit", 2_500, 179),
                                                  ("CL-1003", "Deposit", 1_200, 116),
                                                  ("CL-1002", "Withdrawal", 500, 43)):
        created = timestamp(minutes)
        payment_id = insert(database, "payments", client_id=client_id, direction=direction, amount=amount,
                            status="Settled", rail="Sandbox Banking Rail", created_at=created)
        audit(database, "Payments", f"{direction} settled", "Demo Payment Gateway", payment_id,
              f"{client_id} · USD {amount:,.2f}", created_at=created)

    for client_id, document, scenario, confidence, flags, label, minutes in (
        ("CL-1004", "Passport", "clean", 98, [], "Name and validity match the synthetic profile.", 62),
        ("CL-1005", "National ID", "expired", 94, ["Document expired"], "The sample document is past its validity date.", 46),
    ):
        created = timestamp(minutes)
        case_id = insert(database, "kyc", client_id=client_id, document_type=document, scenario=scenario,
                         confidence=confidence, flags=json.dumps(flags), status="Pending", summary=label, created_at=created)
        audit(database, "Operations", "KYC review queued", "Document Extractor", case_id, label, created_at=created)

    created = timestamp(26)
    ticket_id = insert(database, "tickets", client_id="CL-1003", language="Spanish", category="Funding",
                       message="¿Dónde puedo consultar mi depósito de demostración?",
                       draft="Hola, Mateo. Abre el historial de movimientos para consultar el estado del depósito de demostración. Podemos ayudarte a revisar la referencia de la operación.",
                       status="Pending", created_at=created)
    audit(database, "Operations", "Support draft queued", "Support Draft Assistant", ticket_id,
          "Spanish funding draft prepared for review.", created_at=created)

    created = timestamp(19)
    coach_id = insert(database, "coach", client_id="CL-1001", signal="rapid_trading",
                      message="Several orders arrived in a short window. Consider a pause to review your activity and your personal limits.",
                      created_at=created)
    audit(database, "Coaching", "Behavioral alert generated", "Behavior Monitor", coach_id,
          "Opted-in rapid trading alert prepared for CL-1001.", created_at=created)

    created = timestamp(12)
    approval_id = insert(database, "approvals", kind="offer", value=json.dumps("Pilot extended weekend support"),
                         reason="Evaluate coverage gaps reported in the simulated competitor feed.",
                         status="Pending", created_at=created)
    audit(database, "Governance", "Offer approval requested", "Operator", approval_id,
          "Pilot extended weekend support.", created_at=created)
