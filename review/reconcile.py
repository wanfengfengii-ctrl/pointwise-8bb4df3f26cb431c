from dataclasses import dataclass

from protocol import Problem


@dataclass(frozen=True)
class Reconciliation:
    events: tuple[dict, ...]


_FINAL_RECEIPTS = {'press': 'started', 'release': 'ended',
                   'pedal_down': 'captured', 'pedal_up': 'lifted'}


def _mismatch(message):
    raise Problem(409, 'sound_mismatch', message)


def _check_events(events, actions, voices, mapping):
    starts, ends = {}, {}
    for expected_no, event in enumerate(events, start=1):
        touch_id = event['touch_id']
        press = actions.get(touch_id)
        if event['event_no'] != expected_no or press is None or press['kind'] != 'press':
            _mismatch('Sound event does not identify an ordered original touch')
        key = mapping[press['key']]
        if (event['key'], event['pitch'], event['part']) != (key.key, key.pitch, key.part):
            _mismatch('Sound event differs from the fixed score')
        cause = actions.get(event['action_id'])
        if event['kind'] == 'start':
            if touch_id in starts or event['action_id'] != touch_id or event['reason'] is not None:
                _mismatch('Invalid start event')
            starts[touch_id] = event['event_no']
        elif event['kind'] == 'end':
            reason = event['reason']
            if touch_id not in starts or touch_id in ends or cause is None:
                _mismatch('Unpaired end event')
            if reason == 'key_release':
                if cause['kind'] != 'release' or cause['touch_id'] != touch_id:
                    _mismatch('End event uses a different release')
            elif reason != 'pedal_up' or cause['kind'] != 'pedal_up':
                _mismatch('End event uses a different cause')
            ends[touch_id] = (event['event_no'], reason)
        else:
            _mismatch('Unknown sound event kind')

    expected_touches = {action_id for action_id, action in actions.items() if action['kind'] == 'press'}
    if set(starts) != expected_touches or set(ends) != expected_touches or set(voices) != expected_touches:
        _mismatch('The voice ledger does not pair every original press')
    for touch_id, voice in voices.items():
        if starts[touch_id] != voice['start_no'] or ends[touch_id] != (voice['end_no'], voice['end_reason']):
            _mismatch('Voice state differs from its sound events')


def reconcile_round(round_id, actions, snapshot, mapping):
    if snapshot['round_id'] != round_id:
        _mismatch('Snapshot belongs to a different round')
    accepted = {action['action_id']: action for action in actions}
    receipts = {receipt['action_id']: receipt for receipt in snapshot['receipts']}
    voices = {voice['touch_id']: voice for voice in snapshot['voices']}
    if receipts.keys() - accepted.keys():
        _mismatch('Unexpected action in the sound ledger')
    unresolved = []
    for action_id, receipt in receipts.items():
        action = accepted[action_id]
        if (receipt['round_id'] != round_id or receipt['kind'] != action['kind']
                or receipt['touch_id'] != action.get('touch_id')):
            _mismatch('Receipt does not match the original action')
        if receipt['status'] != _FINAL_RECEIPTS[action['kind']]:
            unresolved.append(action_id)
    missing = sorted(accepted.keys() - receipts.keys())
    active = [touch_id for touch_id, voice in voices.items() if voice['status'] != 'ended']
    if missing or unresolved or active:
        raise Problem(409, 'unfinished_round', 'Practice still has unfinished work', {
            'missing_actions': missing, 'unresolved_actions': sorted(unresolved),
            'active_touches': active,
        })
    events = tuple(snapshot['events'])
    _check_events(events, accepted, voices, mapping)
    return Reconciliation(events)
