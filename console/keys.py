from dataclasses import dataclass

from protocol import Problem
from score.mapping import lookup_key


@dataclass(frozen=True)
class Touch:
    touch_id: str
    key: str
    press_at: int


def initialize_keys(db):
    db.execute('''CREATE TABLE IF NOT EXISTS pressed_keys (
        round_id TEXT NOT NULL REFERENCES rounds(round_id), key TEXT NOT NULL,
        touch_id TEXT NOT NULL, press_at INTEGER NOT NULL,
        PRIMARY KEY (round_id, key), UNIQUE (round_id, touch_id)
    )''')


def press_key(db, round_id, mapping, key, action_id, ordinal):
    lookup_key(mapping, key)
    if db.execute('SELECT 1 FROM pressed_keys WHERE round_id = ? AND key = ?',
                  (round_id, key)).fetchone():
        raise Problem(409, 'key_already_held', 'This key is already held')
    db.execute('INSERT INTO pressed_keys VALUES (?, ?, ?, ?)', (round_id, key, action_id, ordinal))
    return Touch(action_id, key, ordinal)


def release_key(db, round_id, key):
    row = db.execute('''SELECT touch_id, key, press_at FROM pressed_keys
        WHERE round_id = ? AND key = ?''', (round_id, key)).fetchone()
    if row is None:
        raise Problem(409, 'key_not_held', 'This key is not held')
    db.execute('DELETE FROM pressed_keys WHERE round_id = ? AND key = ?', (round_id, key))
    return Touch(**dict(row))


def list_pressed_touches(db, round_id):
    rows = db.execute('''SELECT touch_id, key, press_at FROM pressed_keys
        WHERE round_id = ? ORDER BY press_at''', (round_id,))
    return [Touch(**dict(row)) for row in rows]
