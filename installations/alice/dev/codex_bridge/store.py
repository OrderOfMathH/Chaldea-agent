"""Single SQLite journal for CLI/MCP. No device ownership is acquired here."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import sqlite3
import time


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)


class Store:
    def __init__(self, directory):
        self.directory = Path(directory).resolve()
        self.directory.mkdir(parents=True, exist_ok=True)
        self.path = self.directory / 'bridge.sqlite3'
        self.stop_file = self.directory / 'STOP'
        with self.connect() as db:
            db.executescript('''
                CREATE TABLE IF NOT EXISTS state (id INTEGER PRIMARY KEY CHECK(id=1), body TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS operations (id TEXT PRIMARY KEY, idem TEXT UNIQUE NOT NULL, body TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS events (seq INTEGER PRIMARY KEY AUTOINCREMENT, stamp REAL NOT NULL, body TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS frames (id TEXT PRIMARY KEY);
            ''')

    @contextmanager
    def connect(self):
        db = sqlite3.connect(str(self.path), timeout=2)
        db.execute('PRAGMA synchronous=FULL')
        try:
            with db:
                yield db
        finally:
            db.close()

    @contextmanager
    def transaction(self):
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            yield db

    def state(self, db):
        row = db.execute('SELECT body FROM state WHERE id=1').fetchone()
        if row is None:
            raise ValueError('session_not_initialized: use init first')
        return json.loads(row[0])

    def save(self, db, state):
        db.execute('INSERT OR REPLACE INTO state VALUES(1,?)', (encode(state),))

    def event(self, db, name, **data):
        db.execute('INSERT INTO events(stamp,body) VALUES(?,?)',
                   (time.time(), encode(dict(event=name, device_dispatch=False, **data))))

    def operation(self, db, operation_id=None, idem=None):
        row = db.execute('SELECT body FROM operations WHERE ' + ('id=?' if operation_id else 'idem=?'),
                         (operation_id or idem,)).fetchone()
        return json.loads(row[0]) if row else None

    def save_operation(self, db, op):
        db.execute('INSERT OR REPLACE INTO operations VALUES(?,?,?)', (op['operation_id'], op['idempotency_key'], encode(op)))

    def stop(self):
        # Independent channel: works even while a worker holds SQLite/native work.
        from stop import signal_stop
        signal_stop(self.directory)

    @contextmanager
    def owner(self):
        """OS-held exclusive fake worker lock, released on crash, shared by all front ends.

        This is NOT the BBC device lock. Live adapters are absent and cannot be enabled.
        """
        stream = (self.directory / 'worker.lock').open('a+b')
        acquired = False
        try:
            stream.seek(0, 2)
            if not stream.tell():
                stream.write(b'0'); stream.flush()
            stream.seek(0)
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
            acquired = True
            yield
        finally:
            if acquired:
                stream.seek(0)
                if os.name == 'nt':
                    import msvcrt
                    msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(stream, fcntl.LOCK_UN)
            stream.close()
