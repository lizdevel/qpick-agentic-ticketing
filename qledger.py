"""Record reported API usage without storing prompts, responses, or credentials."""
from pathlib import Path
import sqlite3
import time
import uuid

SCHEMA = """CREATE TABLE IF NOT EXISTS runs (
    id TEXT PRIMARY KEY, provider TEXT, model TEXT, ticket TEXT, started REAL, finished REAL,
    state TEXT, budget TEXT, estimate TEXT, input_tokens INTEGER, output_tokens INTEGER,
    spend_usd REAL, credits REAL
)"""

def connect(out):
    db = sqlite3.connect(Path(out) / "api-spend.sqlite", timeout=10)
    db.row_factory = sqlite3.Row
    db.execute(SCHEMA)
    db.execute("CREATE TABLE IF NOT EXISTS run_types (id TEXT PRIMARY KEY, kind TEXT)")
    return db

def start(out, provider, model, ticket, budget, estimate, kind="RESEARCH"):
    key = uuid.uuid4().hex
    db = connect(out)
    try:
        with db:
            db.execute("INSERT INTO runs VALUES (?,?,?,?,?,NULL,'running',?,?,NULL,NULL,NULL,NULL)",
                       (key, provider, model, ticket, time.time(), str(budget), str(estimate)))
            db.execute("INSERT INTO run_types VALUES (?,?)", (key, kind))
    finally:
        db.close()
    return key

def usage(data):
    values = data.get("usage") or {}
    def number(*candidates):
        return next((value for value in candidates if isinstance(value, (int, float)) and not isinstance(value, bool)), None)
    return (number(values.get("input_tokens"), values.get("prompt_tokens")),
            number(values.get("output_tokens"), values.get("completion_tokens")),
            number(data.get("total_cost_usd"), values.get("total_cost_usd")),
            number(values.get("credits_used"), data.get("credits_used")))

def finish(out, key, state, data=None):
    values = usage(data or {})
    db = connect(out)
    try:
        with db:
            db.execute("""UPDATE runs SET finished=?,state=?,input_tokens=?,output_tokens=?,spend_usd=?,credits=?
                          WHERE id=?""", (time.time(), state, *values, key))
    finally:
        db.close()

def read(out):
    if not (Path(out) / "api-spend.sqlite").is_file():
        return []
    db = connect(out)
    try:
        return [dict(row) for row in db.execute("SELECT runs.*, COALESCE(kind,'RESEARCH') AS kind FROM runs LEFT JOIN run_types USING(id) ORDER BY started DESC")]
    finally:
        db.close()
