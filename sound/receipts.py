from dataclasses import astuple, dataclass

from protocol import Problem


@dataclass(frozen=True)
class SoundEvent:
    event_no: int
    kind: str
    touch_id: str
    key: str
    pitch: int
    part: str
    action_id: str
    reason: str | None
    segment_no: int = 1


EVENT_FIELDS = ('event_no', 'kind', 'touch_id', 'key', 'pitch', 'part', 'action_id', 'reason')


def event_view(event, *, solo):
    view = {name: getattr(event, name) for name in EVENT_FIELDS}
    if solo:
        view['segment_no'] = event.segment_no
    return view


def _columns(db, table):
    return {row[1] for row in db.execute(f'PRAGMA table_info({table})')}


_EVENTS_DDL = '''CREATE TABLE IF NOT EXISTS sound_events (
    round_id TEXT NOT NULL, event_no INTEGER NOT NULL, kind TEXT NOT NULL,
    touch_id TEXT NOT NULL, key TEXT NOT NULL, pitch INTEGER NOT NULL,
    part TEXT NOT NULL, action_id TEXT NOT NULL, reason TEXT,
    segment_no INTEGER NOT NULL DEFAULT 1,
    PRIMARY KEY (round_id, event_no),
    UNIQUE (round_id, touch_id, segment_no, kind)
)'''


def initialize_receipts(db):
    db.execute('''CREATE TABLE IF NOT EXISTS sound_receipts (
        round_id TEXT NOT NULL, action_id TEXT NOT NULL, kind TEXT NOT NULL,
        touch_id TEXT, status TEXT NOT NULL, PRIMARY KEY (round_id, action_id)
    )''')
    columns = _columns(db, 'sound_events')
    if 'segment_no' in columns or not columns:
        db.execute(_EVENTS_DDL)
        return
    rows = db.execute('''SELECT round_id, event_no, kind, touch_id, key, pitch, part,
        action_id, reason FROM sound_events''').fetchall()
    db.execute('DROP TABLE sound_events')
    db.execute(_EVENTS_DDL)
    for row in rows:
        db.execute('''INSERT INTO sound_events
            (round_id, event_no, kind, touch_id, key, pitch, part, action_id, reason, segment_no)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1)''', tuple(row))


def record_receipt(db, round_id, action_id, kind, touch_id, status):
    db.execute('''INSERT INTO sound_receipts VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(round_id, action_id) DO UPDATE SET status = excluded.status''',
               (round_id, action_id, kind, touch_id, status))


def get_receipt(db, round_id, action_id):
    row = db.execute('SELECT * FROM sound_receipts WHERE round_id = ? AND action_id = ?',
                     (round_id, action_id)).fetchone()
    if row is None:
        raise Problem(404, 'action_not_found', 'No sound receipt for this action')
    return dict(row)


def list_receipts(db, round_id):
    rows = db.execute('SELECT * FROM sound_receipts WHERE round_id = ? ORDER BY action_id',
                      (round_id,))
    return [dict(row) for row in rows]


def append_sound_event(db, round_id, kind, touch_id, binding, action_id, reason=None, segment_no=1):
    number = db.execute('''SELECT COALESCE(MAX(event_no), 0) + 1 FROM sound_events
        WHERE round_id = ?''', (round_id,)).fetchone()[0]
    event = SoundEvent(number, kind, touch_id, binding['key'], binding['pitch'], binding['part'],
                       action_id, reason, segment_no)
    db.execute('''INSERT INTO sound_events VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''',
               (round_id, *astuple(event)))
    return event


def list_sound_events(db, round_id):
    rows = db.execute('''SELECT event_no, kind, touch_id, key, pitch, part, action_id, reason,
        segment_no FROM sound_events WHERE round_id = ? ORDER BY event_no''', (round_id,))
    return [SoundEvent(**dict(row)) for row in rows]
