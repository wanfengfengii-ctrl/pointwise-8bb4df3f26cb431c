from dataclasses import asdict

from console.store import console_transaction
from protocol import Problem, text
from score.catalog import get_revision
from session.binding import RoundBinding, bind_round, get_binding
from session.readiness import check_ready


def initialize_rounds(db):
    db.execute('''CREATE TABLE IF NOT EXISTS rounds (
        round_id TEXT PRIMARY KEY REFERENCES round_bindings(round_id),
        state TEXT NOT NULL CHECK (state IN ('open', 'closed'))
    )''')


def get_round_state(db, round_id):
    row = db.execute('SELECT state FROM rounds WHERE round_id = ?', (round_id,)).fetchone()
    if row is None:
        raise Problem(404, 'round_not_found', 'Unknown practice round')
    return row['state']


def start(database, round_id, console_id, revision_id):
    binding = RoundBinding(text(round_id, 'round_id'), text(console_id, 'console_id'),
                           text(revision_id, 'revision_id'))
    with console_transaction(database, write=True) as db:
        previous = get_binding(db, round_id, required=False)
        if previous is None:
            get_revision(db, revision_id)
            check_ready(db, console_id, revision_id)
            bind_round(db, binding)
            db.execute("INSERT INTO rounds VALUES (?, 'open')", (round_id,))
        elif binding != previous:
            raise Problem(409, 'binding_conflict', 'Round already has a different binding')
        return {**asdict(binding), 'state': get_round_state(db, round_id)}


def require_open_round(db, round_id):
    if get_round_state(db, round_id) != 'open':
        raise Problem(409, 'round_closed', 'Practice round is closed')
    return get_binding(db, round_id)


def mark_closed(db, round_id):
    require_open_round(db, round_id)
    db.execute("UPDATE rounds SET state = 'closed' WHERE round_id = ?", (round_id,))
