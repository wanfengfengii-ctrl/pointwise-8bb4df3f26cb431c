from protocol import Problem, text
from score.catalog import get_revision


def initialize_readiness(db):
    db.execute('''CREATE TABLE IF NOT EXISTS console_readiness (
        console_id TEXT PRIMARY KEY, revision_id TEXT NOT NULL REFERENCES revisions(revision_id)
    )''')


def record_ready(db, console_id, revision_id):
    text(console_id, 'console_id')
    text(revision_id, 'revision_id')
    get_revision(db, revision_id)
    db.execute('''INSERT INTO console_readiness VALUES (?, ?)
        ON CONFLICT(console_id) DO UPDATE SET revision_id = excluded.revision_id''',
               (console_id, revision_id))
    return {'console_id': console_id, 'revision_id': revision_id, 'state': 'ready'}


def check_ready(db, console_id, revision_id):
    row = db.execute('SELECT revision_id FROM console_readiness WHERE console_id = ?',
                     (console_id,)).fetchone()
    if row is None or row['revision_id'] != revision_id:
        raise Problem(409, 'console_not_ready', 'Console has not loaded this revision')
