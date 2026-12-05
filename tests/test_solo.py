from rehearsal_demo import project_events, sample_score
from tests import RehearsalCase


PAIR = {'low_key': 'C4', 'demo_key': 'E4'}


class SoloDemoTests(RehearsalCase):
    def trial(self, round_id='trial'):
        self.room.console('POST', '/publish', **sample_score())
        self.room.console('POST', '/ready', console_id='desk', revision_id='score-1')
        return self.room.console('POST', '/start', round_id=round_id, console_id='desk',
                                 revision_id='score-1', solo_demo=PAIR)

    def edges(self, events):
        return [(event['kind'], event['touch_id'], event['segment_no'], event['action_id'],
                 event['reason']) for event in events]

    def test_cut_and_hand_back_preserve_the_original_touch(self):
        self.trial()
        for item in [('L', 'press', 'C4'), ('H', 'press', 'E4'),
                     ('RH', 'release', 'E4'), ('RL', 'release', 'C4')]:
            self.room.accept(item, round_id='trial')
        self.room.dispatch('L', 'H', round_id='trial')
        cut = self.room.snapshot('trial')
        self.assertEqual(self.edges(cut['events']), [
            ('start', 'L', 1, 'L', None), ('end', 'L', 1, 'H', 'demo_cut'),
            ('start', 'H', 1, 'H', None),
        ])
        self.assertEqual(cut['resume_status'], 'before_release')
        self.assertEqual(cut['solo_policy'], 'original')
        self.room.dispatch('RH', round_id='trial')
        after = self.room.snapshot('trial')
        self.assertEqual(after['resume_status'], 'played')
        self.assertEqual(self.edges(after['events'])[-2:], [
            ('end', 'H', 1, 'RH', 'key_release'), ('start', 'L', 2, 'RH', None),
        ])
        self.room.dispatch('RL', round_id='trial')
        final = self.room.snapshot('trial')
        self.assertEqual(self.edges(final['events'])[-1], ('end', 'L', 2, 'RL', 'key_release'))
        review = self.room.close('trial', 'trial-review')
        self.assertEqual(review['timeline'], final['events'])
        self.assertEqual(review['unheard_touches'], [])

    def test_demo_waits_for_first_low_press_then_cuts_it(self):
        self.trial()
        for item in [('L', 'press', 'C4'), ('H', 'press', 'E4'),
                     ('RH', 'release', 'E4'), ('RL', 'release', 'C4')]:
            self.room.accept(item, round_id='trial')
        self.room.dispatch('H', round_id='trial')
        self.assertEqual(self.room.snapshot('trial')['events'], [])
        self.room.dispatch('L', round_id='trial')
        self.assertEqual(self.edges(self.room.snapshot('trial')['events']), [
            ('start', 'L', 1, 'L', None), ('end', 'L', 1, 'H', 'demo_cut'),
            ('start', 'H', 1, 'H', None),
        ])
        self.assertEqual(self.room.snapshot('trial')['resume_status'], 'before_release')

    def test_demo_release_waits_for_its_start_and_does_not_hold_up_the_hand_back(self):
        self.trial()
        for item in [('L', 'press', 'C4'), ('H', 'press', 'E4'),
                     ('RH', 'release', 'E4'), ('RL', 'release', 'C4')]:
            self.room.accept(item, round_id='trial')
        self.room.dispatch('RH', round_id='trial')
        self.assertEqual(self.room.snapshot('trial', 'RH')['receipt']['status'], 'pending')
        self.assertEqual(self.room.snapshot('trial')['events'], [])
        self.room.dispatch('L', round_id='trial')
        self.assertEqual(self.edges(self.room.snapshot('trial')['events']), [
            ('start', 'L', 1, 'L', None),
        ])
        self.room.dispatch('H', round_id='trial')
        after = self.room.snapshot('trial')
        self.assertEqual(self.edges(after['events']), [
            ('start', 'L', 1, 'L', None), ('end', 'L', 1, 'H', 'demo_cut'),
            ('start', 'H', 1, 'H', None), ('end', 'H', 1, 'RH', 'key_release'),
            ('start', 'L', 2, 'RH', None),
        ])
        self.assertEqual(after['resume_status'], 'played')

    def test_retouch_during_demo_is_not_sounded_and_late_low_fails(self):
        self.trial('retouch')
        for item in [('L', 'press', 'C4'), ('H', 'press', 'E4'), ('R1', 'release', 'C4'),
                     ('L2', 'press', 'C4'), ('RH', 'release', 'E4'), ('RL', 'release', 'C4')]:
            self.room.accept(item, round_id='retouch')
        self.room.dispatch('L', 'H', round_id='retouch')
        self.assertEqual(len(self.room.snapshot('retouch')['events']), 3)
        self.room.dispatch('RH', round_id='retouch')
        after = self.room.snapshot('retouch')
        self.assertEqual(after['resume_status'], 'skipped')
        self.assertEqual(self.edges(after['events'])[-1], ('end', 'H', 1, 'RH', 'key_release'))
        self.room.dispatch('L2', 'R1', round_id='retouch')
        still = self.room.snapshot('retouch')
        self.assertEqual(still['events'], after['events'])
        self.assertIn({'action_id': 'L2', 'kind': 'press', 'round_id': 'retouch',
                       'status': 'unheard', 'touch_id': 'L2'}, still['receipts'])
        self.room.dispatch('RL', round_id='retouch')
        review = self.room.close('retouch', 'retouch-review')
        self.assertEqual(review['timeline'], after['events'])
        self.assertEqual(review['unheard_touches'], ['L2'])

    def test_solo_pair_must_cross_parts_and_is_fixed_at_start(self):
        self.room.prepare('plain')
        self.rejects(422, 'solo_parts', self.room.console, 'POST', '/start', round_id='bad',
                     console_id='desk', revision_id='score-1',
                     solo_demo={'low_key': 'C4', 'demo_key': 'G4'})
        self.rejects(422, 'unknown_key', self.room.console, 'POST', '/start', round_id='bad',
                     console_id='desk', revision_id='score-1',
                     solo_demo={'low_key': 'C4', 'demo_key': 'X9'})
        bound = self.trial('fixed')
        self.assertEqual(bound['solo_demo'], PAIR)
        self.assertEqual(self.room.console('POST', '/start', round_id='fixed', console_id='desk',
                                           revision_id='score-1', solo_demo=PAIR), bound)
        self.rejects(409, 'binding_conflict', self.room.console, 'POST', '/start',
                     round_id='fixed', console_id='desk', revision_id='score-1',
                     solo_demo={'low_key': 'G4', 'demo_key': 'E4'})
        self.rejects(409, 'binding_conflict', self.room.console, 'POST', '/start',
                     round_id='fixed', console_id='desk', revision_id='score-1')

    def test_ordinary_round_keeps_its_shape_without_trial_fields(self):
        self.room.prepare()
        self.room.accept(('K1', 'press', 'C4'))
        self.room.dispatch('K1')
        snapshot = self.room.snapshot()
        self.assertEqual(set(snapshot), {'round_id', 'receipts', 'voices', 'events'})
        self.assertEqual(snapshot['events'], [
            {'event_no': 1, 'kind': 'start', 'touch_id': 'K1', 'key': 'C4', 'pitch': 60,
             'part': 'low', 'action_id': 'K1', 'reason': None},
        ])
        self.assertEqual(set(snapshot['voices'][0]),
                         {'touch_id', 'key', 'pitch', 'part', 'press_at', 'start_no', 'status',
                          'end_no', 'end_reason'})
        self.assertEqual(project_events(snapshot['events']), [['start', 'K1', None]])
