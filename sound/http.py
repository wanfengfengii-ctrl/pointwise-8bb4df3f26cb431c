import argparse

from protocol import Problem, fields, json_call, local_url, make_server, text
from sound.intake import deliver, initialize_intake, query
from sound.receipts import initialize_receipts
from sound.solo import initialize_solo
from sound.store import initialize_sound_store
from sound.sustain import initialize_sustain
from sound.voices import initialize_voices


def initialize_sound(database):
    initialize_sound_store(database, (initialize_intake, initialize_receipts,
                                      initialize_voices, initialize_sustain, initialize_solo))


def resolve_round_binding(console_url, round_id):
    return json_call(console_url, 'GET', '/bindings', params={'round_id': round_id})


def serve_sound(database, port, console_url):
    console_url = local_url(console_url)
    initialize_sound(database)

    def route(method, path, data):
        if (method, path) == ('POST', '/deliver'):
            fields(data, ('round_id', 'delivery'))
            round_id = text(data['round_id'], 'round_id')
            delivery = data['delivery']
            fields(delivery, ('round_id', 'console_id', 'revision_id', 'action_id', 'kind', 'fact'))
            if delivery['round_id'] != round_id:
                raise Problem(409, 'foreign_delivery', 'Delivery belongs to another round')
            binding = resolve_round_binding(console_url, round_id)
            return deliver(database, round_id, delivery, binding)
        if (method, path) == ('GET', '/query'):
            fields(data, ('round_id',), ('action_id',))
            round_id = text(data['round_id'], 'round_id')
            if 'action_id' in data:
                text(data['action_id'], 'action_id')
            binding = resolve_round_binding(console_url, round_id)
            return query(database, round_id, data.get('action_id'), binding)
        raise Problem(404, 'route_not_found', 'Unknown sound endpoint')

    return make_server(port, route)


def main():
    parser = argparse.ArgumentParser(description='Run the rehearsal sound ledger service')
    parser.add_argument('--db', required=True)
    parser.add_argument('--port', type=int, required=True)
    parser.add_argument('--console-url', required=True, type=local_url)
    args = parser.parse_args()
    with serve_sound(args.db, args.port, args.console_url) as server:
        server.serve_forever()


if __name__ == '__main__':
    main()
