"""The UnderCover database: SQLite, seeded from the business data in data/."""

import json
import os
import sqlite3
from collections.abc import Iterator
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"

SCHEMA = """
CREATE TABLE records (kind TEXT, id TEXT, data TEXT, PRIMARY KEY (kind, id));
CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE claims (
    claim_id TEXT PRIMARY KEY, position INTEGER, status TEXT, data TEXT
);
CREATE TABLE decisions (
    claim_id TEXT PRIMARY KEY, decision TEXT, payout REAL, reasons TEXT,
    policy_section TEXT, signed_off_by TEXT
);
CREATE TABLE payments (claim_id TEXT PRIMARY KEY, amount REAL, paid_by TEXT);
CREATE TABLE steps (
    step_id INTEGER PRIMARY KEY AUTOINCREMENT, claim_id TEXT, kind TEXT, content TEXT
);
"""


def db_path() -> Path:
    """Return the database file, from UNDERCOVER_DB or undercover.db by default."""
    return Path(os.getenv("UNDERCOVER_DB", "undercover.db"))


def load(name: str) -> list[dict]:
    """Read one JSON file from data/."""
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def seed() -> int:
    """Rebuild the database from data/ and return the number of claims."""
    db_path().unlink(missing_ok=True)
    plans = json.loads((DATA / "plans.json").read_text(encoding="utf-8"))
    records = [
        *[("policy", p["policy_id"], p) for p in load("policies.json")],
        *[("customer", c["customer_id"], c) for c in load("customers.json")],
        *[("handler", h["handler_id"], h) for h in load("handlers.json")],
        *[("plan", p["plan"], p) for p in plans["plans"]],
    ]
    claims = load("claims.json")
    wording = (DATA / "policy_wording.md").read_text(encoding="utf-8")
    company = (DATA / "company.json").read_text(encoding="utf-8")
    conn = connect()
    with conn:
        conn.executescript(SCHEMA)
        conn.executemany(
            "INSERT INTO records VALUES (?, ?, ?)",
            [(kind, key, json.dumps(data)) for kind, key, data in records],
        )
        conn.executemany(
            "INSERT INTO settings VALUES (?, ?)",
            [("policy_wording", wording), ("company", company)],
        )
        conn.executemany(
            "INSERT INTO claims VALUES (?, ?, 'waiting', ?)",
            [(c["claim_id"], i, json.dumps(c)) for i, c in enumerate(claims)],
        )
    conn.close()
    return len(claims)


def connect() -> sqlite3.Connection:
    """Open a connection to the database."""
    conn = sqlite3.connect(db_path(), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def get_db() -> Iterator[sqlite3.Connection]:
    """Give a request its own connection, committing when it succeeds."""
    conn = connect()
    try:
        with conn:
            yield conn
    finally:
        conn.close()
