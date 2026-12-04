from protocol import encode
from rehearsal_demo import project_events, sample_score
from tests import RehearsalCase


class ReviewTests(RehearsalCase):
    def test_reconcile_pending_and_unreceived_tail_then_archive_actual_part_order(self):
        self.room.prepare()
        actions = [('K1', 'press', 'C4'), ('D', 'pedal_down'), ('R1', 'release', 'C4'),
                   ('K2', 'press', 'C4'), ('E1', 'press', 'E4'), ('RE', 'release', 'E4'),
                   ('A1', 'press', 'C4-alt'), ('RA', 'release', 'C4-alt'),
                   ('R2', 'release', 'C4'), ('P', 'pedal_up')]
        for item in actions:
            self.room.accept(item)
        first_batch = ['K1', 'R1', 'E1', 'K2', 'RE', 'A1', 'RA']
        self.room.dispatch(*first_batch)
        pending = self.rejects(409, 'unfinished_round', self.room.close)
        self.assertIn('K1', pending['active_touches'])
        self.assertIn('R1', pending['unresolved_actions'])
        self.rejects(404, 'review_not_found', self.room.console, 'GET', '/reviews', close_id='review')
        self.room.dispatch('D', 'R2', 'P')
        self.assertTrue(all(voice['status'] == 'ended' for voice in self.room.snapshot()['voices']))

        tail_action = ('T1', 'press', 'G4')
        tail_release = ('RT', 'release', 'G4')
        self.room.accept(tail_action)
        blocked_tail = self.rejects(409, 'unfinished_round', self.room.close)
        self.assertEqual(blocked_tail, {'missing_actions': ['T1'], 'unresolved_actions': [], 'active_touches': []})
        self.assertEqual(self.room.console('GET', '/bindings', round_id='r')['state'], 'open')
        self.rejects(404, 'review_not_found', self.room.console, 'GET', '/reviews', close_id='review')
        self.room.dispatch('T1')
        self.room.accept(tail_release)
        self.room.dispatch('RT')
        before_close = self.room.snapshot()
        sealed = self.room.close()
        expected_timeline = [
            ['start', 'K1', None], ['start', 'E1', None], ['start', 'K2', None],
            ['end', 'E1', 'key_release'], ['start', 'A1', None], ['end', 'A1', 'key_release'],
            ['end', 'K2', 'key_release'], ['end', 'K1', 'pedal_up'],
            ['start', 'T1', None], ['end', 'T1', 'key_release'],
        ]
        expected_parts = [
            {'part': 'high', 'voices': 2, 'by_reason': {'key_release': 2, 'pedal_up': 0}},
            {'part': 'low', 'voices': 3, 'by_reason': {'key_release': 2, 'pedal_up': 1}},
        ]
        self.assertEqual(sealed['timeline'], before_close['events'])
        self.assertEqual(project_events(sealed['timeline']), expected_timeline)
        self.assertEqual(sealed['parts'], expected_parts)
        ends = {entry['touch_id']: (entry['pitch'], entry['part'], entry['reason'])
                for entry in sealed['timeline'] if entry['kind'] == 'end'}
        self.assertEqual(ends['K1'], (60, 'low', 'pedal_up'))
        self.assertEqual(ends['A1'], (60, 'high', 'key_release'))
        self.assertEqual((sealed['close_id'], sealed['round_id'], sealed['revision_id']),
                         ('review', 'r', 'score-1'))
        self.room.restart()
        self.assertEqual(self.room.console('GET', '/reviews', close_id='review'), sealed)
        self.assertEqual(self.room.close(), sealed)
        self.assertEqual(self.room.console('GET', '/bindings', round_id='r')['state'], 'closed')
        self.assertEqual(self.room.dispatch('P')[0]['status'], 'lifted')
        self.rejects(409, 'round_closed', self.room.accept, ('N1', 'press', 'E4'))
        self.assertEqual(self.room.snapshot(), before_close)
        print('POINTWISE_SCENARIO ' + encode({
            'case_id': 'v8',
            'input': {'score': sample_score(), 'actions': actions + [tail_action, tail_release],
                      'deliver': [first_batch, ['D', 'R2', 'P'], ['T1'], ['RT']],
                      'close_id': 'review'},
            'expected': {'missing_actions': ['T1'], 'unresolved_actions': [], 'active_touches': []},
            'actual': blocked_tail,
            'downstream_expected': {'timeline': expected_timeline, 'parts': expected_parts},
            'downstream_actual': {'timeline': project_events(sealed['timeline']), 'parts': sealed['parts']},
            'code_paths': ['session/settlement.py', 'review/reconcile.py', 'review/timeline.py', 'review/summary.py'],
            'oracle': 'List actual start/end actions in delivery order, then tally ends by the fixed sample parts.',
        }))

    def test_multiple_ends_in_one_lift_follow_actual_start_order(self):
        self.room.prepare()
        for item in [('K1', 'press', 'C4'), ('G1', 'press', 'G4'), ('D', 'pedal_down'),
                     ('R1', 'release', 'C4'), ('RG', 'release', 'G4'), ('P', 'pedal_up')]:
            self.room.accept(item)
        self.room.dispatch('G1', 'K1', 'D', 'R1', 'RG', 'P')
        self.assertEqual(project_events(self.room.close()['timeline']), [
            ['start', 'G1', None], ['start', 'K1', None], ['end', 'G1', 'pedal_up'], ['end', 'K1', 'pedal_up'],
        ])

    def test_empty_rehearsal_lists_zero_counts_and_sealed_id_cannot_change_round(self):
        self.room.prepare()
        self.room.prepare('other', 'other-desk')
        sealed = self.room.close()
        self.assertEqual(sealed['timeline'], [])
        self.assertEqual(sealed['parts'], [
            {'part': 'high', 'voices': 0, 'by_reason': {'key_release': 0, 'pedal_up': 0}},
            {'part': 'low', 'voices': 0, 'by_reason': {'key_release': 0, 'pedal_up': 0}},
        ])
        self.rejects(409, 'close_id_conflict', self.room.close, 'other', 'review')
        self.assertEqual(self.room.console('GET', '/bindings', round_id='other')['state'], 'open')
        self.assertEqual(self.room.console('GET', '/reviews', close_id='review'), sealed)
