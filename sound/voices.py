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


def initialize_voices(db):
    db.execute('''CREATE TABLE IF NOT EXISTS voices (
        round_id TEXT NOT NULL, touch_id TEXT NOT NULL, key TEXT NOT NULL,
        pitch INTEGER NOT NULL, part TEXT NOT NULL, press_at INTEGER NOT NULL,
        start_no INTEGER NOT NULL, status TEXT NOT NULL, end_no INTEGER, end_reason TEXT,
        PRIMARY KEY (round_id, touch_id)
    )''')


def activate_voice(db, round_id, touch_id, binding, press_at):
    start = append_sound_event(db, round_id, 'start', touch_id, binding, touch_id)
    db.execute('''INSERT INTO voices (round_id, touch_id, key, pitch, part, press_at, start_no, status)
        VALUES (?, ?, ?, ?, ?, ?, ?, 'sounding')''', (
        round_id, touch_id, binding['key'], binding['pitch'], binding['part'], press_at,
        start.event_no,
    ))


def set_voice_status(db, round_id, touch_id, status):
    if status not in ('pending', 'sustained'):
        raise ValueError('Expected a live release status')
    db.execute('''UPDATE voices SET status = ?
        WHERE round_id = ? AND touch_id = ? AND end_no IS NULL''', (status, round_id, touch_id))


def finish_voice(db, round_id, voice, action_id, reason):
    if voice.end_no is not None:
        raise Problem(409, 'touch_conflict', 'Touch already ended')
    binding = {'key': voice.key, 'pitch': voice.pitch, 'part': voice.part}
    event = append_sound_event(db, round_id, 'end', voice.touch_id, binding, action_id, reason)
    db.execute('''UPDATE voices SET status = 'ended', end_no = ?, end_reason = ?
        WHERE round_id = ? AND touch_id = ?''', (event.event_no, reason, round_id, voice.touch_id))
    return event


def list_voices(db, round_id):
    rows = db.execute('''SELECT touch_id, key, pitch, part, press_at, start_no, status, end_no, end_reason
        FROM voices WHERE round_id = ? ORDER BY start_no''', (round_id,))
    return [Voice(**dict(row)) for row in rows]
