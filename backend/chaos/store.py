import json
import sqlite3
from pathlib import Path


class Store:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        with self.connect() as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS runs (id TEXT PRIMARY KEY, data TEXT NOT NULL)"
            )

    def connect(self):
        return sqlite3.connect(self.path)

    def save(self, run):
        with self.connect() as db:
            db.execute(
                "INSERT OR REPLACE INTO runs VALUES (?, ?)",
                (run["id"], json.dumps(run)),
            )

    def list(self):
        with self.connect() as db:
            return [
                json.loads(row[0])
                for row in db.execute("SELECT data FROM runs ORDER BY rowid DESC")
            ]

    def get(self, id):
        return next((run for run in self.list() if run["id"] == id), None)
