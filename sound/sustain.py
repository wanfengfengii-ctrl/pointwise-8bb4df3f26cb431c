from dataclasses import dataclass

from protocol import Problem, decode, encode, fields, position, text


@dataclass(frozen=True)
class ReleaseDecision:
    status: str
    reason: str | None = None
    action_id: str | None = None


def initialize_sustain(db):
    db.execute('''CREATE TABLE IF NOT EXISTS pedal_facts (
        round_id TEXT NOT NULL, action_id TEXT NOT NULL, kind TEXT NOT NULL,
        down_id TEXT NOT NULL, fact TEXT NOT NULL,
        PRIMARY KEY (round_id, action_id), UNIQUE (round_id, kind, down_id)
    )''')


def register_pedal_fact(db, round_id, message):
    fact, kind, action_id = message['fact'], message['kind'], message['action_id']
    if kind == 'pedal_down':
        fields(fact, (), ('at', 'captured'))
        down_id = action_id
        if 'captured' in fact:
            captured = fact['captured']
            if not isinstance(captured, list):
                raise Problem(400, 'invalid_capture', 'Capture members must be an array')
            for touch_id in captured:
                text(touch_id, 'touch_id')
            if len(set(captured)) != len(captured):
                raise Problem(400, 'invalid_capture', 'Duplicate capture member')
    else:
        fields(fact, ('down_id',), ('at',))
        down_id = text(fact['down_id'], 'down_id')
        if down_id == action_id:
            raise Problem(409, 'pedal_conflict', 'Lift must refer to a separate down action')
    if 'at' in fact:
        position(fact['at'], 'at')
    existing = _pedal(db, round_id, kind, down_id)
    if existing is not None:
        raise Problem(409, 'pedal_conflict', 'Pedal cycle already has this fact')
    db.execute('INSERT INTO pedal_facts VALUES (?, ?, ?, ?, ?)',
               (round_id, action_id, kind, down_id, encode(fact)))


def _pedal(db, round_id, kind, down_id):
    return db.execute('''SELECT action_id, fact FROM pedal_facts
        WHERE round_id = ? AND kind = ? AND down_id = ?''', (round_id, kind, down_id)).fetchone()


def _complete_capture(row):
    if row is None:
        return None
    fact = decode(row['fact'])
    if 'at' in fact and 'captured' in fact:
        return fact
    return None


def pedal_receipt_updates(db, round_id):
    rows = db.execute('''SELECT action_id, kind, down_id, fact FROM pedal_facts
        WHERE round_id = ? ORDER BY action_id''', (round_id,)).fetchall()
    for row in rows:
        if row['kind'] == 'pedal_down':
            status = 'captured' if _complete_capture(row) is not None else 'waiting_capture'
        else:
            down = _complete_capture(_pedal(db, round_id, 'pedal_down', row['down_id']))
            lift_at = decode(row['fact']).get('at')
            status = 'waiting_capture'
            if down is not None and lift_at is not None:
                if lift_at <= down['at']:
                    raise Problem(409, 'pedal_conflict', 'Lift must follow its capture')
                status = 'lifted'
        yield row['action_id'], row['kind'], status


def pedal_touch_ids(db, round_id, action_id):
    row = db.execute('SELECT down_id FROM pedal_facts WHERE round_id = ? AND action_id = ?',
                     (round_id, action_id)).fetchone()
    if row is None:
        return set()
    down = _complete_capture(_pedal(db, round_id, 'pedal_down', row['down_id']))
    return set() if down is None else set(down['captured'])


def assess_release(db, round_id, voice, release):
    fact = release['fact']
    release_at = fact.get('at')
    if fact['key'] != voice.key or (release_at is not None and release_at <= voice.press_at):
        raise Problem(409, 'touch_conflict', 'Release does not match its touch')
    eligibility = fact.get('eligibility')
    if release_at is None or eligibility is None:
        return ReleaseDecision('pending')
    if eligibility['mode'] == 'ordinary':
        return ReleaseDecision('ended', 'key_release', release['action_id'])

    down_id = eligibility['down_id']
    down = _complete_capture(_pedal(db, round_id, 'pedal_down', down_id))
    if down is None:
        return ReleaseDecision('pending')
    if voice.touch_id not in down['captured'] or not voice.press_at < down['at'] < release_at:
        raise Problem(409, 'capture_conflict', 'Capture evidence conflicts with the release')
    lift = _pedal(db, round_id, 'pedal_up', down_id)
    lift_at = None if lift is None else decode(lift['fact']).get('at')
    if lift_at is None:
        return ReleaseDecision('sustained')
    if lift_at <= release_at:
        raise Problem(409, 'capture_conflict', 'Lift must follow a sustained release')
    return ReleaseDecision('ended', 'pedal_up', lift['action_id'])
