from dataclasses import dataclass

from protocol import Problem


@dataclass(frozen=True)
class RoundBinding:
    round_id: str
    console_id: str
    revision_id: str


def initialize_bindings(db):
    db.execute('''CREATE TABLE IF NOT EXISTS round_bindings (
        round_id TEXT PRIMARY KEY, console_id TEXT NOT NULL,
        revision_id TEXT NOT NULL REFERENCES revisions(revision_id)
    )''')


def bind_round(db, binding):
    db.execute('INSERT INTO round_bindings VALUES (?, ?, ?)',
               (binding.round_id, binding.console_id, binding.revision_id))
    return binding


def get_binding(db, round_id, *, required=True):
    row = db.execute('SELECT * FROM round_bindings WHERE round_id = ?', (round_id,)).fetchone()
    if row is None:
        if required:
            raise Problem(404, 'round_not_found', 'Unknown practice round')
        return None
    return RoundBinding(**dict(row))
