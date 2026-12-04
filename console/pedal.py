from dataclasses import dataclass

from console.keys import list_pressed_touches
from protocol import Problem, decode, encode


@dataclass(frozen=True)
class PedalCapture:
    down_id: str
    down_at: int
    touch_ids: tuple[str, ...]


def initialize_pedal(db):
    db.execute('''CREATE TABLE IF NOT EXISTS active_pedal (
        round_id TEXT PRIMARY KEY REFERENCES rounds(round_id), down_id TEXT NOT NULL,
        down_at INTEGER NOT NULL, touch_ids TEXT NOT NULL
    )''')


def get_active_capture(db, round_id):
    row = db.execute('SELECT * FROM active_pedal WHERE round_id = ?', (round_id,)).fetchone()
    if row is None:
        return None
    return PedalCapture(row['down_id'], row['down_at'], tuple(decode(row['touch_ids'])))


def press_pedal(db, round_id, action_id, ordinal):
    if get_active_capture(db, round_id) is not None:
        raise Problem(409, 'pedal_already_down', 'Pedal is already down')
    touch_ids = tuple(touch.touch_id for touch in list_pressed_touches(db, round_id))
    db.execute('INSERT INTO active_pedal VALUES (?, ?, ?, ?)',
               (round_id, action_id, ordinal, encode(touch_ids)))
    return PedalCapture(action_id, ordinal, touch_ids)


def release_pedal(db, round_id):
    capture = get_active_capture(db, round_id)
    if capture is None:
        raise Problem(409, 'pedal_not_down', 'Pedal is already up')
    db.execute('DELETE FROM active_pedal WHERE round_id = ?', (round_id,))
    return capture
