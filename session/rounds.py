from console.store import console_transaction
from protocol import Problem, fields, text
from score.catalog import get_revision
from session.binding import RoundBinding, bind_round, get_binding
from session.readiness import check_ready


def initialize_rounds(db):
    db.execute('''CREATE TABLE IF NOT EXISTS rounds (
        round_id TEXT PRIMARY KEY REFERENCES round_bindings(round_id),
        state TEXT NOT NULL CHECK (state IN ('open', 'closed'))
    )''')


def get_round_state(db, round_id):
    row = db.execute('SELECT state FROM rounds WHERE round_id = ?', (round_id,)).fetchone()
    if row is None:
        raise Problem(404, 'round_not_found', 'Unknown practice round')
    return row['state']


def _solo_pair(db, revision_id, solo_demo):
    fields(solo_demo, ('low_key', 'demo_key'))
    low_key = text(solo_demo['low_key'], 'low_key')
    demo_key = text(solo_demo['demo_key'], 'demo_key')
    mapping = get_revision(db, revision_id).mapping
    if low_key not in mapping:
        raise Problem(422, 'unknown_key', f'Low key {low_key} is absent from the fixed score')
    if demo_key not in mapping:
        raise Problem(422, 'unknown_key', f'Demo key {demo_key} is absent from the fixed score')
    if mapping[low_key].part == mapping[demo_key].part:
        raise Problem(422, 'solo_parts', 'Solo demo keys must come from different parts')
    return low_key, demo_key


def start(database, round_id, console_id, revision_id, solo_demo=None):
    round_id = text(round_id, 'round_id')
    console_id = text(console_id, 'console_id')
    revision_id = text(revision_id, 'revision_id')
    with console_transaction(database, write=True) as db:
        previous = get_binding(db, round_id, required=False)
        if solo_demo is not None and not isinstance(solo_demo, dict):
            raise Problem(400, 'invalid_solo', 'solo_demo must be an object')
        if previous is None:
            low_key = demo_key = None
            if solo_demo is not None:
                low_key, demo_key = _solo_pair(db, revision_id, solo_demo)
            binding = RoundBinding(round_id, console_id, revision_id, low_key, demo_key)
            get_revision(db, revision_id)
            check_ready(db, console_id, revision_id)
            bind_round(db, binding)
            db.execute("INSERT INTO rounds VALUES (?, 'open')", (round_id,))
        else:
            binding = RoundBinding(round_id, console_id, revision_id,
                                   previous.solo_low_key, previous.solo_demo_key)
            if solo_demo is not None:
                low_key, demo_key = _solo_pair(db, revision_id, solo_demo)
                if (low_key, demo_key) != (binding.solo_low_key, binding.solo_demo_key):
                    raise Problem(409, 'binding_conflict',
                                  'Round already has a different solo demo pair')
            elif binding.solo_low_key is not None:
                raise Problem(409, 'binding_conflict',
                              'Round already has a different binding')
            if (binding.console_id, binding.revision_id) != (console_id, revision_id):
                raise Problem(409, 'binding_conflict', 'Round already has a different binding')
        state = {'round_id': round_id, 'console_id': console_id, 'revision_id': revision_id,
                 'state': get_round_state(db, round_id)}
        if solo_demo is not None or binding.solo_low_key is not None:
            state['solo_demo'] = {'low_key': binding.solo_low_key,
                                  'demo_key': binding.solo_demo_key}
        return state


def require_open_round(db, round_id):
    if get_round_state(db, round_id) != 'open':
        raise Problem(409, 'round_closed', 'Practice round is closed')
    return get_binding(db, round_id)


def mark_closed(db, round_id):
    require_open_round(db, round_id)
    db.execute("UPDATE rounds SET state = 'closed' WHERE round_id = ?", (round_id,))
