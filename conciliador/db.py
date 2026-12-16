"""SQLite storage: raw imports, proposed matches, accountant decisions and an audit log.

SQLite keeps the demo self-contained. The schema is plain SQL, so the same
tables run on PostgreSQL in production (swap the connection, keep the queries).
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from .matching import ReconciliationResult

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at    TEXT NOT NULL,
    client        TEXT NOT NULL,
    period        TEXT NOT NULL,
    source_files  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS transactions (
    id          TEXT NOT NULL,
    run_id      INTEGER NOT NULL REFERENCES runs(id),
    date        TEXT NOT NULL,
    description TEXT NOT NULL,
    amount      REAL NOT NULL,
    PRIMARY KEY (run_id, id)
);

CREATE TABLE IF NOT EXISTS invoices (
    number           TEXT NOT NULL,
    run_id           INTEGER NOT NULL REFERENCES runs(id),
    kind             TEXT NOT NULL CHECK (kind IN ('emitida', 'recebida')),
    issue_date       TEXT NOT NULL,
    due_date         TEXT NOT NULL,
    counterparty     TEXT NOT NULL,
    counterparty_nif TEXT,
    total            REAL NOT NULL,
    PRIMARY KEY (run_id, number)
);

CREATE TABLE IF NOT EXISTS matches (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id         INTEGER NOT NULL REFERENCES runs(id),
    transaction_id TEXT NOT NULL,
    invoices       TEXT NOT NULL,          -- JSON list of invoice numbers
    score          INTEGER NOT NULL,
    kind           TEXT NOT NULL,          -- full | partial | multi | fee_tolerance
    status         TEXT NOT NULL,          -- auto | review | approved | rejected
    reasons        TEXT NOT NULL,          -- JSON list of sentences
    flags          TEXT NOT NULL,          -- JSON list
    allocated      REAL NOT NULL,
    decided_by     TEXT,
    decided_at     TEXT,
    note           TEXT
);

CREATE TABLE IF NOT EXISTS exceptions (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id    INTEGER NOT NULL REFERENCES runs(id),
    ref       TEXT NOT NULL,
    category  TEXT NOT NULL,   -- sem_fatura | recebimento_sem_fatura | fatura_em_aberto | despesa_bancaria
    amount    REAL NOT NULL,
    detail    TEXT NOT NULL,
    status    TEXT NOT NULL DEFAULT 'aberto'   -- aberto | classificado | documento_pedido | resolvido
);

CREATE TABLE IF NOT EXISTS audit_log (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    at        TEXT NOT NULL,
    actor     TEXT NOT NULL,
    action    TEXT NOT NULL,
    entity    TEXT NOT NULL,
    detail    TEXT
);

-- What still needs a human, newest run only
CREATE VIEW IF NOT EXISTS v_pending_review AS
SELECT m.id, m.score, m.kind, m.flags, m.reasons, m.invoices,
       t.date, t.description, t.amount
FROM matches m
JOIN transactions t ON t.id = m.transaction_id AND t.run_id = m.run_id
WHERE m.status = 'review' AND m.run_id = (SELECT MAX(id) FROM runs)
ORDER BY m.score DESC;

-- Payments with no supporting document: input for the document-request workflow
CREATE VIEW IF NOT EXISTS v_missing_documents AS
SELECT e.id, e.ref AS transaction_id, t.date, t.description, t.amount, e.status
FROM exceptions e
JOIN transactions t ON t.id = e.ref AND t.run_id = e.run_id
WHERE e.category = 'sem_fatura' AND e.run_id = (SELECT MAX(id) FROM runs);
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect(path: str | Path) -> sqlite3.Connection:
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    con.executescript(SCHEMA)
    return con


def log(con: sqlite3.Connection, actor: str, action: str, entity: str, detail: dict | str | None = None) -> None:
    con.execute(
        "INSERT INTO audit_log (at, actor, action, entity, detail) VALUES (?, ?, ?, ?, ?)",
        (now(), actor, action, entity, json.dumps(detail, ensure_ascii=False) if isinstance(detail, dict) else detail),
    )


def save_run(con: sqlite3.Connection, result: ReconciliationResult, client: str, period: str, sources: list[str]) -> int:
    with con:
        run_id = con.execute(
            "INSERT INTO runs (started_at, client, period, source_files) VALUES (?, ?, ?, ?)",
            (now(), client, period, json.dumps(sources)),
        ).lastrowid
        con.executemany(
            "INSERT INTO transactions VALUES (?, ?, ?, ?, ?)",
            [(t.id, run_id, t.date.isoformat(), t.description, t.amount) for t in result.transactions],
        )
        con.executemany(
            "INSERT INTO invoices VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (i.number, run_id, i.kind, i.issue_date.isoformat(), i.due_date.isoformat(), i.counterparty, i.counterparty_nif, i.total)
                for i in result.invoices
            ],
        )
        con.executemany(
            "INSERT INTO matches (run_id, transaction_id, invoices, score, kind, status, reasons, flags, allocated, decided_by, decided_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    run_id, m.transaction_id, json.dumps(m.invoice_numbers), m.score, m.kind, m.status,
                    json.dumps(m.reasons, ensure_ascii=False), json.dumps(m.flags), m.allocated,
                    "motor" if m.status == "auto" else None, now() if m.status == "auto" else None,
                )
                for m in result.matches
            ],
        )
        con.executemany(
            "INSERT INTO exceptions (run_id, ref, category, amount, detail, status) VALUES (?, ?, ?, ?, ?, ?)",
            [
                (run_id, e.ref, e.category, e.amount, e.detail, "classificado" if e.category == "despesa_bancaria" else "aberto")
                for e in result.exceptions
            ],
        )
        log(con, "motor", "conciliacao_executada", f"run:{run_id}", result.summary())
    return run_id


def decide(con: sqlite3.Connection, match_id: int, approve: bool, user: str, note: str = "") -> None:
    """Record the accountant's decision on a proposed match. Every decision is logged."""
    status = "approved" if approve else "rejected"
    with con:
        con.execute(
            "UPDATE matches SET status = ?, decided_by = ?, decided_at = ?, note = ? WHERE id = ?",
            (status, user, now(), note or None, match_id),
        )
        log(con, user, f"match_{status}", f"match:{match_id}", {"nota": note} if note else None)
        if not approve:
            # a rejected proposal sends the bank line back to the exceptions list
            row = con.execute(
                "SELECT m.run_id, t.id, t.amount, t.description FROM matches m "
                "JOIN transactions t ON t.id = m.transaction_id AND t.run_id = m.run_id WHERE m.id = ?",
                (match_id,),
            ).fetchone()
            cat = "sem_fatura" if row["amount"] < 0 else "recebimento_sem_fatura"
            con.execute(
                "INSERT INTO exceptions (run_id, ref, category, amount, detail) VALUES (?, ?, ?, ?, ?)",
                (row["run_id"], row["id"], cat, row["amount"], row["description"] + " · proposta rejeitada pelo contabilista"),
            )
