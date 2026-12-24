"""Private storage in SQLite.

A blockchain is public and can never be erased, so passwords, locked private keys,
company profiles, sealed bids and long texts stay here. The blockchain stores only
their hashes. If someone edits this database, the hash no longer matches.
"""
import json
import sqlite3
from contextlib import closing
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts (
    username TEXT PRIMARY KEY, password_hash TEXT NOT NULL, private_key TEXT NOT NULL, profile TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS documents (
    name TEXT PRIMARY KEY, content TEXT NOT NULL);
"""


class Store:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as db, db:
            db.executescript(SCHEMA)

    def _connect(self):
        db = sqlite3.connect(self.path)
        db.row_factory = sqlite3.Row
        return db

    def add_account(self, username, password_hash, private_key, profile):
        with closing(self._connect()) as db, db:
            db.execute("INSERT INTO accounts VALUES (?, ?, ?, ?)",
                       (username, password_hash, private_key, json.dumps(profile)))

    def remove_account(self, username):
        with closing(self._connect()) as db, db:
            db.execute("DELETE FROM accounts WHERE username = ?", (username,))

    def account(self, username):
        with closing(self._connect()) as db:
            row = db.execute("SELECT * FROM accounts WHERE username = ?", (username,)).fetchone()
        return {**dict(row), "profile": json.loads(row["profile"])} if row else None

    def save(self, name, content):
        """Documents are named like 'sealed:BID-1', 'proposal:BID-1' or 'report:TND-1'."""
        with closing(self._connect()) as db, db:
            db.execute("INSERT OR REPLACE INTO documents VALUES (?, ?)", (name, content))

    def load(self, name):
        with closing(self._connect()) as db:
            row = db.execute("SELECT content FROM documents WHERE name = ?", (name,)).fetchone()
        return row["content"] if row else None
