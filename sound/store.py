import sqlite3
from contextlib import closing, contextmanager


def open_sound_store(path):
    db = sqlite3.connect(path, isolation_level=None, timeout=5)
    db.row_factory = sqlite3.Row
    return db


@contextmanager
def sound_transaction(path, *, write=False):
    with closing(open_sound_store(path)) as db, db:
        db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
        yield db


def initialize_sound_store(path, initializers):
    # A query reads a single snapshot while deliveries append in their own transactions.
    with closing(open_sound_store(path)) as db:
        db.execute('PRAGMA journal_mode = WAL').fetchone()
    with sound_transaction(path, write=True) as db:
        for initialize in initializers:
            initialize(db)
