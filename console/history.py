from dataclasses import asdict

from console.evidence import encode_capture_fact, encode_lift_fact, encode_release_fact
from console.keys import list_pressed_touches, press_key, release_key
from console.pedal import get_active_capture, press_pedal, release_pedal
from console.store import console_transaction
from protocol import Problem, decode, encode, text
from score.catalog import get_revision
from score.mapping import lookup_key
from session.rounds import require_open_round


def initialize_action_history(db):
    db.execute('''CREATE TABLE IF NOT EXISTS console_actions (
        round_id TEXT NOT NULL REFERENCES rounds(round_id), action_id TEXT NOT NULL,
        ordinal INTEGER NOT NULL, request TEXT NOT NULL, result TEXT NOT NULL, delivery TEXT NOT NULL,
        PRIMARY KEY (round_id, action_id), UNIQUE (round_id, ordinal)
    )''')


def read_action(db, round_id, action_id, *, required=True):
    row = db.execute('''SELECT ordinal, request, result, delivery FROM console_actions
        WHERE round_id = ? AND action_id = ?''', (round_id, action_id)).fetchone()
    if row is None:
        if required:
            raise Problem(404, 'action_not_found', 'Unknown console action')
        return None
    return {'ordinal': row['ordinal'], 'request': decode(row['request']),
            'result': decode(row['result']), 'delivery': decode(row['delivery'])}


def list_actions(db, round_id):
    rows = db.execute('''SELECT result FROM console_actions
        WHERE round_id = ? ORDER BY ordinal''', (round_id,))
    return [decode(row['result']) for row in rows]


def _next_position(db, round_id):
    return db.execute('''SELECT COALESCE(MAX(ordinal), 0) + 1 FROM console_actions
        WHERE round_id = ?''', (round_id,)).fetchone()[0]


def _solo_gate(db, binding, kind, key):
    if binding.solo_low_key is None:
        return
    rows = db.execute('''SELECT request FROM console_actions WHERE round_id = ?''',
                      (binding.round_id,))
    kinds = [decode(row['request']) for row in rows]
    demo_released = any(item['kind'] == 'release' and item['key'] == binding.solo_demo_key
                        for item in kinds)
    if kind == 'press' and demo_released:
        raise Problem(409, 'solo_closed', 'Only a held low key may be released after the demo')
    if kind == 'press' and key == binding.solo_demo_key and any(
            item['kind'] == 'press' and item['key'] == binding.solo_demo_key for item in kinds):
        raise Problem(409, 'solo_conflict', 'The demonstration key is pressed only once')


def _accept(db, binding, action_id, kind, key, ordinal):
    round_id = binding.round_id
    solo = binding.solo_low_key is not None
    if kind == 'press':
        revision = get_revision(db, binding.revision_id)
        lookup_key(revision.mapping, key)
        _solo_gate(db, binding, kind, key)
        touch = press_key(db, round_id, revision.mapping, key, action_id, ordinal)
        return {'touch_id': touch.touch_id, 'key': key}, {
            'touch_id': touch.touch_id, 'key': key, 'at': touch.press_at,
        }
    if kind == 'release':
        touch = release_key(db, round_id, key)
        capture = get_active_capture(db, round_id)
        held_low = None
        if solo and key == binding.solo_demo_key:
            held = [item.touch_id for item in list_pressed_touches(db, round_id)
                    if item.key == binding.solo_low_key]
            held_low = held[-1] if held else None
        return {'touch_id': touch.touch_id, 'key': key}, encode_release_fact(
            touch, ordinal, capture, held_low=held_low)
    if kind == 'pedal_down':
        capture = press_pedal(db, round_id, action_id, ordinal)
        return {}, encode_capture_fact(capture)
    capture = release_pedal(db, round_id)
    return {'down_id': capture.down_id}, encode_lift_fact(capture, ordinal)


def action(database, round_id, action_id, kind, key=None):
    text(round_id, 'round_id')
    text(action_id, 'action_id')
    text(kind, 'kind')
    if kind in ('press', 'release'):
        text(key, 'key')
    elif kind not in ('pedal_down', 'pedal_up') or key is not None:
        raise Problem(400, 'invalid_action', 'Invalid action kind or key')
    request = {'kind': kind, 'key': key}
    with console_transaction(database, write=True) as db:
        existing = read_action(db, round_id, action_id, required=False)
        if existing is not None:
            if existing['request'] != request:
                raise Problem(409, 'action_conflict', 'Action already has a different request')
            return existing['result']
        binding = require_open_round(db, round_id)
        ordinal = _next_position(db, round_id)
        metadata, fact = _accept(db, binding, action_id, kind, key, ordinal)
        result = {'round_id': round_id, 'action_id': action_id, 'kind': kind, **metadata}
        delivery = {'round_id': round_id, 'console_id': binding.console_id,
                    'revision_id': binding.revision_id, 'action_id': action_id,
                    'kind': kind, 'fact': fact}
        db.execute('INSERT INTO console_actions VALUES (?, ?, ?, ?, ?, ?)', (
            round_id, action_id, ordinal, encode(request), encode(result), encode(delivery),
        ))
        return result
