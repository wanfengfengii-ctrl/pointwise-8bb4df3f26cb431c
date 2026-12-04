from console.history import read_action
from console.store import console_transaction
from protocol import json_call, text


def load_delivery(database, round_id, action_id):
    text(round_id, 'round_id')
    text(action_id, 'action_id')
    with console_transaction(database) as db:
        return read_action(db, round_id, action_id)['delivery']


def deliver_action(database, sound_url, round_id, action_id):
    delivery = load_delivery(database, round_id, action_id)
    return json_call(sound_url, 'POST', '/deliver', body={
        'round_id': round_id, 'delivery': delivery,
    })
