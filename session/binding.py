from dataclasses import dataclass, field

from protocol import Problem


@dataclass(frozen=True)
class RoundBinding:
    round_id: str
    console_id: str
    revision_id: str
    solo_low_key: str | None = field(default=None)
    solo_demo_key: str | None = field(default=None)


def initialize_bindings(db):
    db.execute('''CREATE TABLE IF NOT EXISTS round_bindings (
        round_id TEXT PRIMARY KEY, console_id TEXT NOT NULL,
        revision_id TEXT NOT NULL REFERENCES revisions(revision_id),
        solo_low_key TEXT, solo_demo_key TEXT
    )''')
    columns = {row[1] for row in db.execute('PRAGMA table_info(round_bindings)')}
    for name in ('solo_low_key', 'solo_demo_key'):
        if name not in columns:
            db.execute(f'ALTER TABLE round_bindings ADD COLUMN {name} TEXT')


def bind_round(db, binding):
    db.execute('''INSERT INTO round_bindings
        (round_id, console_id, revision_id, solo_low_key, solo_demo_key)
        VALUES (?, ?, ?, ?, ?)''',
               (binding.round_id, binding.console_id, binding.revision_id,
                binding.solo_low_key, binding.solo_demo_key))
    return binding


def get_binding(db, round_id, *, required=True):
    row = db.execute('SELECT * FROM round_bindings WHERE round_id = ?', (round_id,)).fetchone()
    if row is None:
        if required:
            raise Problem(404, 'round_not_found', 'Unknown practice round')
        return None
    return RoundBinding(**dict(row))
