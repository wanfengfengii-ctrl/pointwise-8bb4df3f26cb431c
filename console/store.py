import sqlite3
from contextlib import closing, contextmanager


def open_console_store(path):
    db = sqlite3.connect(path, isolation_level=None, timeout=5)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA foreign_keys = ON')
    return db


@contextmanager
def console_transaction(path, *, write=False):
    with closing(open_console_store(path)) as db, db:
        db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
        yield db


def initialize_console_store(path, initializers):
    # Binding lookups from the sound service can read while close locks the input prefix.
    with closing(open_console_store(path)) as db:
        db.execute('PRAGMA journal_mode = WAL').fetchone()
    with console_transaction(path, write=True) as db:
        for initialize in initializers:
            initialize(db)
