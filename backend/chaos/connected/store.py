import json
import os
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[3] / "artifacts" / "connected"
LOCK = threading.RLock()


def now():
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def transaction():
    path = Path(os.getenv("FAULTLINE_CONNECTED_DB", str(ROOT / "control.sqlite3")))
    path.parent.mkdir(parents=True, exist_ok=True)
    with LOCK:
        db = sqlite3.connect(path, timeout=10)
        db.row_factory = sqlite3.Row
        db.executescript("""CREATE TABLE IF NOT EXISTS objects(kind TEXT,id TEXT,value TEXT,PRIMARY KEY(kind,id));
        CREATE TABLE IF NOT EXISTS audit(seq INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT, environment TEXT, action TEXT, subject TEXT);""")
        try:
            db.execute("BEGIN IMMEDIATE")
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()


def put(db, kind, id, value):
    value = {**value, "id": id}
    db.execute(
        "INSERT OR REPLACE INTO objects VALUES(?,?,?)", (kind, id, json.dumps(value))
    )
    return value


def get(db, kind, id):
    row = db.execute(
        "SELECT value FROM objects WHERE kind=? AND id=?", (kind, id)
    ).fetchone()
    if not row:
        raise KeyError(id)
    return json.loads(row["value"])


def listing(db, kind, *, environment=None, statuses=None, limit=100):
    clauses = ["kind=?"]
    parameters = [kind]
    if environment is not None:
        clauses.append("json_extract(value, '$.environment_id')=?")
        parameters.append(environment)
    if statuses:
        clauses.append(
            "json_extract(value, '$.status') IN ("
            + ",".join("?" for _ in statuses)
            + ")"
        )
        parameters.extend(sorted(statuses))
    query = (
        "SELECT value FROM objects WHERE "
        + " AND ".join(clauses)
        + " ORDER BY rowid DESC LIMIT ?"
    )
    return [json.loads(r["value"]) for r in db.execute(query, [*parameters, limit])]


def audit(db, environment, action, subject):
    db.execute(
        "INSERT INTO audit(at,environment,action,subject) VALUES(?,?,?,?)",
        (now(), environment, action, subject),
    )
