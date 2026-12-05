import argparse
from dataclasses import asdict

from console.delivery import deliver_action, load_delivery
from console.history import action, initialize_action_history
from console.keys import initialize_keys
from console.pedal import initialize_pedal
from console.store import console_transaction, initialize_console_store
from protocol import Problem, fields, json_call, local_url, make_server, text
from review.archive import initialize_archive, read_review
from score.catalog import get_revision, initialize_revisions
from score.drafts import initialize_drafts, load_draft, save_draft
from score.publication import publish
from session.binding import get_binding, initialize_bindings
from session.readiness import initialize_readiness, record_ready
from session.rounds import get_round_state, initialize_rounds, start
from session.settlement import close


def initialize_console(database):
    initialize_console_store(database, (
        initialize_drafts, initialize_revisions, initialize_bindings, initialize_readiness,
        initialize_rounds, initialize_keys, initialize_pedal, initialize_action_history,
        initialize_archive,
    ))


def query_sound_snapshot(sound_url, round_id):
    return json_call(sound_url, 'GET', '/query', params={'round_id': round_id})


def serve_console(database, port, sound_url):
    """Return the listening server. sound_url supplies the configured peer URL."""
    initialize_console(database)

    def drafts(method, data):
        if method == 'POST':
            fields(data, ('draft_id', 'rows'))
            with console_transaction(database, write=True) as db:
                return asdict(save_draft(db, **data))
        fields(data, ('draft_id',))
        with console_transaction(database) as db:
            return asdict(load_draft(db, text(data['draft_id'], 'draft_id')))

    def issue(data):
        fields(data, ('draft_id', 'revision_id'), ('rows',))
        if 'rows' in data and not isinstance(data['rows'], list):
            raise Problem(422, 'invalid_mapping', 'Draft rows must be an array')
        return asdict(publish(database, **data))

    def revision(data):
        fields(data, ('revision_id',))
        with console_transaction(database) as db:
            return asdict(get_revision(db, text(data['revision_id'], 'revision_id')))

    def ready(data):
        fields(data, ('console_id', 'revision_id'))
        with console_transaction(database, write=True) as db:
            return record_ready(db, **data)

    def begin(data):
        fields(data, ('round_id', 'console_id', 'revision_id'), ('solo_demo',))
        return start(database, **data)

    def binding(data):
        fields(data, ('round_id',))
        round_id = text(data['round_id'], 'round_id')
        with console_transaction(database) as db:
            fixed = get_binding(db, round_id)
            revision = get_revision(db, fixed.revision_id)
            body = {'round_id': fixed.round_id, 'console_id': fixed.console_id,
                    'revision_id': fixed.revision_id, 'state': get_round_state(db, round_id),
                    'mapping': asdict(revision)['mapping']}
            if fixed.solo_low_key is not None:
                body['solo_demo'] = {'low_key': fixed.solo_low_key,
                                     'demo_key': fixed.solo_demo_key}
            return body

    def accept(data):
        fields(data, ('round_id', 'action_id', 'kind'), ('key',))
        return action(database, **data)

    def finish(data):
        fields(data, ('round_id', 'close_id'))
        return close(database, **data, fetch_snapshot=lambda round_id: query_sound_snapshot(
            sound_url(), round_id,
        ))

    def review(data):
        fields(data, ('close_id',))
        with console_transaction(database) as db:
            return read_review(db, text(data['close_id'], 'close_id'))

    def load(data):
        fields(data, ('round_id', 'action_id'))
        return load_delivery(database, **data)

    def dispatch(data):
        fields(data, ('round_id', 'action_id'))
        return deliver_action(database, sound_url(), **data)

    routes = {
        ('GET', '/drafts'): lambda data: drafts('GET', data),
        ('POST', '/drafts'): lambda data: drafts('POST', data),
        ('POST', '/publish'): issue,
        ('GET', '/revisions'): revision,
        ('POST', '/ready'): ready,
        ('POST', '/start'): begin,
        ('GET', '/bindings'): binding,
        ('POST', '/action'): accept,
        ('GET', '/deliveries'): load,
        ('POST', '/dispatch'): dispatch,
        ('POST', '/close'): finish,
        ('GET', '/reviews'): review,
    }

    def route(method, path, data):
        handler = routes.get((method, path))
        if handler is None:
            raise Problem(404, 'route_not_found', 'Unknown console endpoint')
        return handler(data)

    return make_server(port, route)


def main():
    parser = argparse.ArgumentParser(description='Run the rehearsal console and review service')
    parser.add_argument('--db', required=True)
    parser.add_argument('--port', type=int, required=True)
    parser.add_argument('--sound-url', required=True, type=local_url)
    args = parser.parse_args()
    with serve_console(args.db, args.port, lambda: args.sound_url) as server:
        server.serve_forever()


if __name__ == '__main__':
    main()
