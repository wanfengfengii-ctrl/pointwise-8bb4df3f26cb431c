from dataclasses import asdict

from protocol import Problem, decode, encode, fields, position, text
from sound.receipts import (event_view, get_receipt, list_receipts, list_sound_events,
                            record_receipt)
from sound.solo import evaluate_solo, solo_config, solo_status
from sound.store import sound_transaction
from sound.sustain import assess_release, pedal_receipt_updates, pedal_touch_ids, register_pedal_fact
from sound.voices import activate_voice, finish_voice, list_voices, set_voice_status


def initialize_intake(db):
    db.execute('''CREATE TABLE IF NOT EXISTS received_actions (
        round_id TEXT NOT NULL, action_id TEXT NOT NULL, kind TEXT NOT NULL,
        touch_id TEXT, envelope TEXT NOT NULL, PRIMARY KEY (round_id, action_id)
    )''')
    db.execute('''CREATE UNIQUE INDEX IF NOT EXISTS one_release_per_touch
        ON received_actions(round_id, touch_id) WHERE kind = 'release' ''')


def _envelope_kind(round_id, message, binding):
    fields(message, ('round_id', 'console_id', 'revision_id', 'action_id', 'kind', 'fact'))
    if message['round_id'] != round_id or any(
        message[name] != binding.get(name) for name in ('round_id', 'console_id', 'revision_id')
    ):
        raise Problem(409, 'foreign_delivery', 'Delivery does not belong to the fixed binding')
    text(message['action_id'], 'action_id')
    kind = text(message['kind'], 'kind')
    if kind not in ('press', 'release', 'pedal_down', 'pedal_up'):
        raise Problem(400, 'invalid_action', 'Unknown delivery kind')
    return kind


def _key_fact(message, binding):
    fact = message['fact']
    if message['kind'] == 'press':
        fields(fact, ('key', 'touch_id', 'at'))
        if fact['touch_id'] != message['action_id']:
            raise Problem(409, 'touch_conflict', 'Press must use its original action ID')
    else:
        fields(fact, ('key', 'touch_id'), ('at', 'eligibility', 'solo'))
        if fact['touch_id'] == message['action_id']:
            raise Problem(409, 'touch_conflict', 'Release must refer to its original press')
    text(fact['touch_id'], 'touch_id')
    key = text(fact['key'], 'key')
    if key not in binding['mapping']:
        raise Problem(422, 'unknown_key', 'Delivery key is absent from the fixed score')
    if 'at' in fact:
        position(fact['at'], 'at')
    if 'solo' in fact:
        solo = fact['solo']
        fields(solo, ('held_low',))
        if solo['held_low'] is not None:
            text(solo['held_low'], 'held_low')
    if 'eligibility' in fact:
        warrant = fact['eligibility']
        fields(warrant, ('mode',), ('down_id',))
        if warrant['mode'] == 'capture':
            text(warrant.get('down_id'), 'down_id')
        elif warrant['mode'] != 'ordinary' or 'down_id' in warrant:
            raise Problem(400, 'invalid_eligibility', 'Invalid release eligibility')
    return fact


def _refresh_releases(db, round_id):
    rows = db.execute('''SELECT touch_id, envelope FROM received_actions
        WHERE round_id = ? AND kind = 'release' ''', (round_id,))
    releases = {row['touch_id']: decode(row['envelope']) for row in rows}
    for voice in list_voices(db, round_id):
        release = releases.get(voice.touch_id)
        if release is None or voice.end_no is not None:
            continue
        decision = assess_release(db, round_id, voice, release)
        if decision.status == 'ended':
            finish_voice(db, round_id, voice, decision.action_id, decision.reason)
        else:
            set_voice_status(db, round_id, voice.touch_id, decision.status, voice.segment_no)
        record_receipt(db, round_id, release['action_id'], 'release', voice.touch_id, decision.status)


def _apply_ordinary(db, round_id, kind, action_id, fact, touch_id, binding):
    if kind == 'press':
        activate_voice(db, round_id, touch_id, binding['mapping'][fact['key']], fact['at'])
        record_receipt(db, round_id, action_id, kind, touch_id, 'started')
    else:
        duplicate = db.execute('''SELECT 1 FROM received_actions
            WHERE round_id = ? AND touch_id = ? AND kind = 'release' AND action_id != ?''',
                               (round_id, touch_id, action_id)).fetchone()
        if duplicate is not None:
            raise Problem(409, 'touch_conflict', 'Touch already has a different release')
        record_receipt(db, round_id, action_id, kind, touch_id, 'waiting_press')
    _refresh_releases(db, round_id)


def deliver(database, round_id, message, binding):
    text(round_id, 'round_id')
    kind = _envelope_kind(round_id, message, binding)
    action_id = message['action_id']
    payload = encode(message)
    solo = solo_config(binding)
    with sound_transaction(database, write=True) as db:
        previous = db.execute('''SELECT envelope FROM received_actions
            WHERE round_id = ? AND action_id = ?''', (round_id, action_id)).fetchone()
        if previous is not None:
            if previous['envelope'] != payload:
                raise Problem(409, 'delivery_conflict', 'Received ID already has a different envelope')
            return get_receipt(db, round_id, action_id)
        if binding['state'] != 'open':
            raise Problem(409, 'round_closed', 'Closed round accepts original deliveries only')

        touch_id = None
        fact = None
        if kind in ('press', 'release'):
            fact = _key_fact(message, binding)
            touch_id = fact['touch_id']
        else:
            register_pedal_fact(db, round_id, message)
            for pedal_id, pedal_kind, status in pedal_receipt_updates(db, round_id):
                record_receipt(db, round_id, pedal_id, pedal_kind, None, status)

        db.execute('INSERT INTO received_actions VALUES (?, ?, ?, ?, ?)',
                   (round_id, action_id, kind, touch_id, payload))
        if fact is not None:
            if solo is None:
                _apply_ordinary(db, round_id, kind, action_id, fact, touch_id, binding)
            else:
                record_receipt(db, round_id, action_id, kind, touch_id, 'unheard')
                evaluate_solo(db, round_id, {**binding, 'solo_low_key': solo[0],
                                             'solo_demo_key': solo[1]})
        elif solo is None:
            _refresh_releases(db, round_id)
        else:
            evaluate_solo(db, round_id, {**binding, 'solo_low_key': solo[0],
                                         'solo_demo_key': solo[1]})
        return get_receipt(db, round_id, action_id)


def query(database, round_id, action_id=None, binding=None):
    with sound_transaction(database) as db:
        events = list_sound_events(db, round_id)
        voices = list_voices(db, round_id)
        solo = None if binding is None else solo_config(binding)
        solo = None if solo is None else {**binding, 'solo_low_key': solo[0],
                                          'solo_demo_key': solo[1]}
        result = {'round_id': round_id}
        if action_id is None:
            result['receipts'] = list_receipts(db, round_id)
            public_events = events
        else:
            receipt = get_receipt(db, round_id, action_id)
            result['receipt'] = receipt
            touch_ids = ({receipt['touch_id']} if receipt['touch_id'] is not None
                         else pedal_touch_ids(db, round_id, action_id))
            public_events = [event for event in events if event.touch_id in touch_ids
                             or event.action_id == action_id]
            related = {event.touch_id for event in public_events}
            voices = [voice for voice in voices
                      if voice.touch_id in touch_ids or voice.touch_id in related]
        result['events'] = [event_view(event, solo=solo is not None) for event in public_events]
        public_voices = [asdict(voice) for voice in voices]
        if solo is None:
            for voice in public_voices:
                voice.pop('segment_no', None)
        result['voices'] = public_voices
        if solo is not None:
            result.update(solo_status(db, round_id, solo))
        return result
