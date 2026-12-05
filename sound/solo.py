from protocol import decode
from sound.receipts import append_sound_event, record_receipt
from sound.voices import activate_voice, finish_voice, list_voices

SOLO_POLICY = 'original'

_STATE_COLUMNS = ('demo_touch', 'demo_start_no', 'demo_end_no', 'cut_touch',
                  'outcome', 'resume_touch', 'resume_action_id')


def initialize_solo(db):
    db.execute('''CREATE TABLE IF NOT EXISTS solo_rounds (
        round_id TEXT PRIMARY KEY, demo_touch TEXT, demo_start_no INTEGER,
        demo_end_no INTEGER, cut_touch TEXT, outcome TEXT, resume_touch TEXT,
        resume_action_id TEXT
    )''')


def solo_config(binding):
    pair = binding.get('solo_demo')
    if pair:
        return pair['low_key'], pair['demo_key']
    low, demo = binding.get('solo_low_key'), binding.get('solo_demo_key')
    return (low, demo) if low and demo else None


def _load_state(db, round_id):
    row = db.execute('SELECT * FROM solo_rounds WHERE round_id = ?', (round_id,)).fetchone()
    if row is None:
        db.execute('INSERT INTO solo_rounds (round_id) VALUES (?)', (round_id,))
        return {'round_id': round_id, **{name: None for name in _STATE_COLUMNS}}
    return dict(row)


def _save_state(db, state):
    db.execute('''UPDATE solo_rounds SET demo_touch = ?, demo_start_no = ?, demo_end_no = ?,
        cut_touch = ?, outcome = ?, resume_touch = ?, resume_action_id = ?
        WHERE round_id = ?''', (
        state['demo_touch'], state['demo_start_no'], state['demo_end_no'],
        state['cut_touch'], state['outcome'], state['resume_touch'],
        state['resume_action_id'], state['round_id'],
    ))


def _received(db, round_id):
    rows = db.execute('SELECT action_id, kind, envelope FROM received_actions WHERE round_id = ?',
                      (round_id,)).fetchall()
    items = []
    for row in rows:
        envelope = decode(row['envelope'])
        fact = envelope['fact']
        items.append({
            'action_id': row['action_id'], 'kind': row['kind'],
            'touch_id': (fact.get('touch_id') if row['kind'] in ('press', 'release') else None),
            'key': fact.get('key'), 'at': fact.get('at'), 'fact': fact,
        })
    return items


def _order(item):
    at = item['at']
    return (at is None, at or 0, item['action_id'])


def _voices(db, round_id):
    return list_voices(db, round_id)


def _voice_for(db, round_id, touch_id):
    return [voice for voice in _voices(db, round_id) if voice.touch_id == touch_id]


def _next_segment(db, round_id, touch_id):
    voices = _voice_for(db, round_id, touch_id)
    return 1 if not voices else max(voice.segment_no for voice in voices) + 1


def _release_for(db, round_id, touch_id):
    rows = db.execute('''SELECT action_id, envelope FROM received_actions
        WHERE round_id = ? AND kind = 'release' AND touch_id = ?''', (round_id, touch_id))
    row = rows.fetchone()
    if row is None:
        return None
    fact = decode(row['envelope'])['fact']
    return {'action_id': row['action_id'], 'at': fact.get('at'), 'fact': fact}


def _released_before(db, round_id, touch_id, at):
    release = _release_for(db, round_id, touch_id)
    return release is not None and release['at'] is not None and at is not None and \
        release['at'] < at


def _live_low_voices(db, round_id, low_key):
    return [voice for voice in _voices(db, round_id)
            if voice.key == low_key and voice.end_no is None]


def _end_actions(db, round_id):
    rows = db.execute('''SELECT action_id FROM sound_events
        WHERE round_id = ? AND kind = 'end' ''', (round_id,))
    return {row['action_id'] for row in rows}


def _start_resume(db, round_id, touch_id, entrance, press_at, action_id):
    segment = _next_segment(db, round_id, touch_id)
    return activate_voice(db, round_id, touch_id, entrance, press_at, segment, action_id)


def evaluate_solo(db, round_id, binding):
    low_key, demo_key = binding['solo_low_key'], binding['solo_demo_key']
    mapping = binding['mapping']
    state = _load_state(db, round_id)
    items = _received(db, round_id)
    presses = sorted((item for item in items if item['kind'] == 'press'), key=_order)
    releases = sorted((item for item in items if item['kind'] == 'release'), key=_order)
    demo_presses = [item for item in presses if item['key'] == demo_key]
    demo_press = min(demo_presses, key=_order) if demo_presses else None
    demo_releases = [item for item in releases if item['key'] == demo_key]
    demo_release = min(demo_releases, key=_order) if demo_releases else None
    low_presses = [item for item in presses if item['key'] == low_key]

    # 1. Sound the low while the demonstration has not begun. Re-presses during
    #    the demonstration (or after it) never start on their own.
    if state['demo_start_no'] is None:
        for press in low_presses:
            touch = press['touch_id']
            if _voice_for(db, round_id, touch):
                continue
            if _release_for(db, round_id, touch) is not None:
                continue
            if _live_low_voices(db, round_id, low_key):
                continue
            activate_voice(db, round_id, touch, mapping[low_key], press['at'],
                           _next_segment(db, round_id, touch))

    # 2. Begin the demonstration once a low press has been heard. Any low voice
    #    actually sounding at that instant is cut first and recorded first.
    if state['demo_start_no'] is None and demo_press is not None and low_presses:
        live = [voice for voice in _live_low_voices(db, round_id, low_key)
                if not _released_before(db, round_id, voice.touch_id, demo_press['at'])]
        if live:
            voice = live[0]
            finish_voice(db, round_id, voice, demo_press['action_id'], 'demo_cut')
            state['cut_touch'] = voice.touch_id
        start = activate_voice(db, round_id, demo_press['touch_id'], mapping[demo_key],
                               demo_press['at'], 1)
        state['demo_touch'] = demo_press['touch_id']
        state['demo_start_no'] = start.event_no

    # 3. A waiting demonstration release ends the demonstration as soon as it starts.
    if (state['demo_start_no'] is not None and state['demo_end_no'] is None
            and demo_release is not None):
        for voice in _voice_for(db, round_id, state['demo_touch']):
            if voice.end_no is None:
                end = finish_voice(db, round_id, voice, demo_release['action_id'], 'key_release')
                state['demo_end_no'] = end.event_no
                break

    # 4. Decide the hand-back from the demonstration release evidence, once.
    if state['demo_end_no'] is not None and state['outcome'] is None and demo_release is not None:
        held = (demo_release['fact'].get('solo') or {}).get('held_low')
        resume = None
        if held is not None and _release_for(db, round_id, held) is None:
            if SOLO_POLICY == 'current' or held == state['cut_touch']:
                resume = held
        if resume is None:
            state['outcome'] = 'skipped'
        else:
            press = next((item for item in presses if item['touch_id'] == resume), None)
            state['resume_touch'] = resume
            state['resume_action_id'] = demo_release['action_id']
            if press is None:
                state['outcome'] = 'pending'
            else:
                _start_resume(db, round_id, resume, mapping[low_key], press['at'],
                              demo_release['action_id'])
                state['outcome'] = 'played'

    # 5. A pending hand-back is settled the moment its original press arrives.
    if state['outcome'] == 'pending':
        touch = state['resume_touch']
        if _release_for(db, round_id, touch) is not None:
            state['outcome'] = 'skipped'
        else:
            press = next((item for item in presses if item['touch_id'] == touch), None)
            if press is not None:
                _start_resume(db, round_id, touch, mapping[low_key], press['at'],
                              state['resume_action_id'])
                state['outcome'] = 'played'

    # 6. Any low release already heard ends the low voice it belongs to.
    for voice in _live_low_voices(db, round_id, low_key):
        release = _release_for(db, round_id, voice.touch_id)
        if release is None or release['at'] is None:
            continue
        if release['at'] <= (voice.press_at or 0):
            continue
        finish_voice(db, round_id, voice, release['action_id'], 'key_release')

    _save_state(db, state)

    ends = _end_actions(db, round_id)
    for item in items:
        if item['kind'] == 'press':
            status = 'started' if _voice_for(db, round_id, item['touch_id']) else 'unheard'
        elif item['key'] == demo_key:
            if state['demo_end_no'] is not None and item['action_id'] in ends:
                status = 'ended'
            else:
                status = 'pending'
        else:
            status = 'ended' if item['action_id'] in ends else 'unheard'
        record_receipt(db, round_id, item['action_id'], item['kind'], item['touch_id'], status)


def solo_status(db, round_id, binding):
    row = db.execute('SELECT * FROM solo_rounds WHERE round_id = ?', (round_id,)).fetchone()
    state = {'demo_end_no': None, 'outcome': None} if row is None else dict(row)
    if state['demo_end_no'] is None:
        resume = 'before_release'
    else:
        resume = state['outcome'] or 'pending'
    return {'solo_policy': SOLO_POLICY, 'resume_status': resume}
