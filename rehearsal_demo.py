from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

from protocol import decode, encode, json_call
from session.http import serve_console
from sound.http import serve_sound


def sample_score():
    return decode(Path(__file__).with_name('sample_score.json').read_text(encoding='utf-8'))


def _url(server):
    return f'http://127.0.0.1:{server.server_port}'


class Rehearsal:
    def __init__(self, directory):
        directory = Path(directory)
        self.console_db = directory / 'console.sqlite3'
        self.sound_db = directory / 'sound.sqlite3'
        self.running = []

    def __enter__(self):
        self.start_services()
        return self

    def __exit__(self, *exc):
        self.stop_services()

    def start_services(self):
        console = serve_console(self.console_db, 0, lambda: _url(sound))
        try:
            sound = serve_sound(self.sound_db, 0, _url(console))
        except BaseException:
            console.server_close()
            raise
        self.console_url, self.sound_url = _url(console), _url(sound)
        for server in (console, sound):
            thread = Thread(target=server.serve_forever, kwargs={'poll_interval': 0.02}, daemon=True)
            thread.start()
            self.running.append((server, thread))

    def stop_services(self):
        for server, thread in reversed(self.running):
            server.shutdown()
            thread.join()
            server.server_close()
        self.running.clear()

    def restart(self):
        self.stop_services()
        self.start_services()

    def console(self, method, path, **payload):
        return self._call(self.console_url, method, path, payload)

    def sound(self, method, path, **payload):
        return self._call(self.sound_url, method, path, payload)

    @staticmethod
    def _call(url, method, path, payload):
        if method == 'GET':
            return json_call(url, method, path, params=payload)
        return json_call(url, method, path, body=payload)

    def prepare(self, round_id='r', console_id='desk'):
        revision = self.console('POST', '/publish', **sample_score())
        self.console('POST', '/ready', console_id=console_id, revision_id=revision['revision_id'])
        return self.console('POST', '/start', round_id=round_id, console_id=console_id,
                            revision_id=revision['revision_id'])

    def accept(self, link, *, round_id='r'):
        action_id, kind, *keys = link
        data = {'round_id': round_id, 'action_id': action_id, 'kind': kind}
        if keys:
            data['key'] = keys[0]
        return self.console('POST', '/action', **data)

    def dispatch(self, *action_ids, round_id='r'):
        return [self.console('POST', '/dispatch', round_id=round_id, action_id=action_id)
                for action_id in action_ids]

    def snapshot(self, round_id='r', action_id=None):
        data = {'round_id': round_id}
        if action_id is not None:
            data['action_id'] = action_id
        return self.sound('GET', '/query', **data)

    def close(self, round_id='r', close_id='review'):
        return self.console('POST', '/close', round_id=round_id, close_id=close_id)


def late_pedal_actions(capture_first):
    before_retouch = [('R1', 'release', 'C4'), ('K2', 'press', 'C4')]
    down = [('D', 'pedal_down')]
    return ([('K1', 'press', 'C4')] + (down + before_retouch if capture_first else before_retouch + down)
            + [('E1', 'press', 'E4'), ('RE', 'release', 'E4'), ('R2', 'release', 'C4'),
               ('P', 'pedal_up')])


def project_events(events):
    return [[event['kind'], event['touch_id'], event['reason']] for event in events]


def demo():
    expected_before = [
        [['start', 'K1', None], ['start', 'K2', None], ['start', 'E1', None],
         ['end', 'E1', 'key_release']],
        [['start', 'K1', None], ['end', 'K1', 'key_release'], ['start', 'K2', None],
         ['start', 'E1', None], ['end', 'E1', 'key_release']],
    ]
    expected_after = [
        expected_before[0] + [['end', 'K2', 'key_release']],
        expected_before[1],
    ]
    expected_final = [expected_after[0] + [['end', 'K1', 'pedal_up']],
                      expected_after[1] + [['end', 'K2', 'pedal_up']]]
    expected_statuses = [{'K1': 'pending', 'K2': 'sounding', 'E1': 'ended'},
                         {'K1': 'ended', 'K2': 'sounding', 'E1': 'ended'}]
    expected_parts = [
        {'part': 'high', 'voices': 1, 'by_reason': {'key_release': 1, 'pedal_up': 0}},
        {'part': 'low', 'voices': 2, 'by_reason': {'key_release': 1, 'pedal_up': 1}},
    ]
    staged, observed, downstream = [], [], []
    with TemporaryDirectory(prefix='yuyin-demo-') as directory, Rehearsal(directory) as room:
        for index, (round_id, capture_first) in enumerate((('early', True), ('late', False))):
            room.prepare(round_id)
            actions = late_pedal_actions(capture_first)
            first = ['K1', 'R1', 'K2', 'E1', 'RE']
            second = ['D', 'R2']
            staged.append({'round_id': round_id, 'accept': actions, 'deliver': [first, second, ['P']]})
            for item in actions:
                room.accept(item, round_id=round_id)
            room.dispatch(*first, round_id=round_id)
            snapshot = room.snapshot(round_id)
            before = project_events(snapshot['events'])
            statuses = {voice['touch_id']: voice['status'] for voice in snapshot['voices']}
            room.dispatch(*second, round_id=round_id)
            after = project_events(room.snapshot(round_id)['events'])
            room.dispatch('P', round_id=round_id)
            review = room.close(round_id, f'close-{round_id}')
            timeline = project_events(review['timeline'])
            if (before, statuses, after, timeline, review['parts']) != (
                expected_before[index], expected_statuses[index], expected_after[index],
                expected_final[index], expected_parts,
            ):
                raise AssertionError(f'Unexpected rehearsal result for {round_id}: {review!r}')
            observed.append({'before': before, 'statuses': statuses, 'after': after})
            downstream.append({'timeline': timeline, 'parts': review['parts']})
    print('POINTWISE_SCENARIO ' + encode({
        'case_id': 'v6.captureBoundaryPair', 'input': {'score': sample_score(), 'rounds': staged},
        'expected': [{'before': expected_before[i], 'statuses': expected_statuses[i],
                      'after': expected_after[i]} for i in range(2)],
        'actual': observed,
        'downstream_expected': [{'timeline': timeline, 'parts': expected_parts} for timeline in expected_final],
        'downstream_actual': downstream,
        'code_paths': ['console/evidence.py', 'sound/sustain.py', 'sound/voices.py', 'session/settlement.py'],
        'oracle': 'Trace C4 at the source down action and tally the literal end events by the sample score.',
    }))


if __name__ == '__main__':
    demo()
