from dataclasses import dataclass

from protocol import Problem


@dataclass(frozen=True)
class Reconciliation:
    events: tuple[dict, ...]
    unheard_touches: tuple[str, ...]


_PRESS_FINAL = {'started', 'unheard'}
_RELEASE_FINAL = {'ended', 'unheard'}


def _mismatch(message):
    raise Problem(409, 'sound_mismatch', message)


def _check_events(events, actions, voices, mapping):
    starts, ends = {}, {}
    for expected_no, event in enumerate(events, start=1):
        touch_id = event['touch_id']
        segment = event.get('segment_no', 1)
        press = actions.get(touch_id)
        if event['event_no'] != expected_no or press is None or press['kind'] != 'press':
            _mismatch('Sound event does not identify an ordered original touch')
        key = mapping[press['key']]
        if (event['key'], event['pitch'], event['part']) != (key.key, key.pitch, key.part):
            _mismatch('Sound event differs from the fixed score')
        cause = actions.get(event['action_id'])
        slot = (touch_id, segment)
        sounded = {name for name, _ in starts}
        if event['kind'] == 'start':
            if slot in starts or event['reason'] is not None:
                _mismatch('Invalid start event')
            if segment == 1:
                if event['action_id'] != touch_id:
                    # A hand-back may open a never-sounded original touch, cited
                    # by the demonstration release that granted it.
                    if not (cause is not None and cause['kind'] == 'release'
                            and touch_id not in sounded):
                        _mismatch('Invalid start event')
            else:
                if cause is None or cause['kind'] != 'release':
                    _mismatch('Continuation start must cite a release action')
                previous = (touch_id, segment - 1)
                if previous not in starts:
                    _mismatch('Continuation start requires its original segment')
                if ends.get(previous, (None, None))[1] != 'demo_cut':
                    _mismatch('Continuation start requires a cut original segment')
            starts[slot] = event['event_no']
        elif event['kind'] == 'end':
            reason = event['reason']
            if slot not in starts or slot in ends or cause is None:
                _mismatch('Unpaired end event')
            if reason == 'key_release':
                if cause['kind'] != 'release' or cause['touch_id'] != touch_id:
                    _mismatch('End event uses a different release')
            elif reason == 'demo_cut':
                if cause['kind'] != 'press' or cause['touch_id'] == touch_id:
                    _mismatch('Cut event must cite another press')
            elif reason != 'pedal_up' or cause['kind'] != 'pedal_up':
                _mismatch('End event uses a different cause')
            ends[slot] = (event['event_no'], reason)
        else:
            _mismatch('Unknown sound event kind')

    if set(starts) != set(ends) or set(starts) != set(voices):
        _mismatch('The voice ledger does not pair every sounded segment')
    for slot, voice in voices.items():
        if starts[slot] != voice['start_no'] or ends[slot] != (voice['end_no'], voice['end_reason']):
            _mismatch('Voice state differs from its sound events')

    unheard = set()
    for touch_id, action in actions.items():
        if action['kind'] != 'press':
            continue
        if not any(slot[0] == touch_id for slot in starts):
            unheard.add(touch_id)
    return tuple(sorted(unheard))


def reconcile_round(round_id, actions, snapshot, mapping):
    if snapshot['round_id'] != round_id:
        _mismatch('Snapshot belongs to a different round')
    accepted = {action['action_id']: action for action in actions}
    receipts = {receipt['action_id']: receipt for receipt in snapshot['receipts']}
    voices = {(voice['touch_id'], voice.get('segment_no', 1)): voice
              for voice in snapshot['voices']}
    if receipts.keys() - accepted.keys():
        _mismatch('Unexpected action in the sound ledger')
    unresolved = []
    for action_id, receipt in receipts.items():
        action = accepted[action_id]
        if (receipt['round_id'] != round_id or receipt['kind'] != action['kind']
                or receipt['touch_id'] != action.get('touch_id')):
            _mismatch('Receipt does not match the original action')
        allowed = {'press': {'started', 'unheard'}, 'release': {'ended', 'unheard'},
                   'pedal_down': {'captured'}, 'pedal_up': {'lifted'}}[action['kind']]
        if receipt['status'] not in allowed:
            unresolved.append(action_id)
    missing = sorted(accepted.keys() - receipts.keys())
    active = [touch_id for (touch_id, _), voice in voices.items() if voice['status'] != 'ended']
    if missing or unresolved or active:
        raise Problem(409, 'unfinished_round', 'Practice still has unfinished work', {
            'missing_actions': missing, 'unresolved_actions': sorted(unresolved),
            'active_touches': active,
        })
    events = tuple(snapshot['events'])
    unheard = _check_events(events, accepted, voices, mapping)
    return Reconciliation(events, unheard)
