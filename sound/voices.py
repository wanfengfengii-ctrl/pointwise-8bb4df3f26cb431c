from dataclasses import dataclass

from protocol import Problem
from sound.receipts import append_sound_event


@dataclass(frozen=True)
class Voice:
    touch_id: str
    key: str
    pitch: int
    part: str
    press_at: int
    start_no: int
    status: str
    end_no: int | None
    end_reason: str | None
    segment_no: int = 1


_VOICES_DDL = '''CREATE TABLE IF NOT EXISTS voices (
    round_id TEXT NOT NULL, touch_id TEXT NOT NULL, key TEXT NOT NULL,
    pitch INTEGER NOT NULL, part TEXT NOT NULL, press_at INTEGER NOT NULL,
    start_no INTEGER NOT NULL, status TEXT NOT NULL, end_no INTEGER, end_reason TEXT,
    segment_no INTEGER NOT NULL DEFAULT 1,
    PRIMARY KEY (round_id, touch_id, segment_no)
)'''


def _columns(db, table):
    return {row[1] for row in db.execute(f'PRAGMA table_info({table})')}


def initialize_voices(db):
    columns = _columns(db, 'voices')
    if 'segment_no' in columns or not columns:
        db.execute(_VOICES_DDL)
        return
    rows = db.execute('''SELECT round_id, touch_id, key, pitch, part, press_at, start_no,
        status, end_no, end_reason FROM voices''').fetchall()
    db.execute('DROP TABLE voices')
    db.execute(_VOICES_DDL)
    for row in rows:
        db.execute('''INSERT INTO voices (round_id, touch_id, key, pitch, part, press_at,
            start_no, status, end_no, end_reason, segment_no) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1)''',
                   tuple(row))


def activate_voice(db, round_id, touch_id, binding, press_at, segment_no=1, action_id=None):
    start = append_sound_event(db, round_id, 'start', touch_id, binding,
                               touch_id if action_id is None else action_id,
                               segment_no=segment_no)
    db.execute('''INSERT INTO voices (round_id, touch_id, key, pitch, part, press_at, start_no,
        status, segment_no) VALUES (?, ?, ?, ?, ?, ?, ?, 'sounding', ?)''', (
        round_id, touch_id, binding['key'], binding['pitch'], binding['part'], press_at,
        start.event_no, segment_no,
    ))
    return start


def set_voice_status(db, round_id, touch_id, status, segment_no=None):
    if status not in ('pending', 'sustained'):
        raise ValueError('Expected a live release status')
    if segment_no is None:
        db.execute('''UPDATE voices SET status = ?
            WHERE round_id = ? AND touch_id = ? AND end_no IS NULL''',
                   (status, round_id, touch_id))
    else:
        db.execute('''UPDATE voices SET status = ?
            WHERE round_id = ? AND touch_id = ? AND segment_no = ? AND end_no IS NULL''',
                   (status, round_id, touch_id, segment_no))


def finish_voice(db, round_id, voice, action_id, reason):
    if voice.end_no is not None:
        raise Problem(409, 'touch_conflict', 'Touch already ended')
    binding = {'key': voice.key, 'pitch': voice.pitch, 'part': voice.part}
    event = append_sound_event(db, round_id, 'end', voice.touch_id, binding, action_id, reason,
                               segment_no=voice.segment_no)
    db.execute('''UPDATE voices SET status = 'ended', end_no = ?, end_reason = ?
        WHERE round_id = ? AND touch_id = ? AND segment_no = ?''',
               (event.event_no, reason, round_id, voice.touch_id, voice.segment_no))
    return event


def list_voices(db, round_id):
    rows = db.execute('''SELECT touch_id, key, pitch, part, press_at, start_no, status, end_no,
        end_reason, segment_no FROM voices WHERE round_id = ? ORDER BY start_no''', (round_id,))
    return [Voice(**dict(row)) for row in rows]


def live_voice(db, round_id, touch_id):
    row = db.execute('''SELECT touch_id, key, pitch, part, press_at, start_no, status, end_no,
        end_reason, segment_no FROM voices
        WHERE round_id = ? AND touch_id = ? AND end_no IS NULL
        ORDER BY segment_no DESC LIMIT 1''', (round_id, touch_id)).fetchone()
    return None if row is None else Voice(**dict(row))


def last_voice(db, round_id, touch_id):
    row = db.execute('''SELECT touch_id, key, pitch, part, press_at, start_no, status, end_no,
        end_reason, segment_no FROM voices WHERE round_id = ? AND touch_id = ?
        ORDER BY segment_no DESC LIMIT 1''', (round_id, touch_id)).fetchone()
    return None if row is None else Voice(**dict(row))
