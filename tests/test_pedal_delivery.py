from rehearsal_demo import late_pedal_actions, project_events
from tests import RehearsalCase


class PedalDeliveryTests(RehearsalCase):
    def test_capture_boundary_pair_pending_and_independent_key(self):
        cases = [
            ('early', True, 'pending', 'sustained', 'ended', [
                ['start', 'K1', None], ['start', 'K2', None], ['start', 'E1', None],
                ['end', 'E1', 'key_release'], ['end', 'K2', 'key_release'], ['end', 'K1', 'pedal_up'],
            ]),
            ('late', False, 'ended', 'ended', 'sustained', [
                ['start', 'K1', None], ['end', 'K1', 'key_release'], ['start', 'K2', None],
                ['start', 'E1', None], ['end', 'E1', 'key_release'], ['end', 'K2', 'pedal_up'],
            ]),
        ]
        for round_id, early, before_status, k1_status, k2_status, final in cases:
            with self.subTest(round_id=round_id):
                self.room.prepare(round_id)
                for item in late_pedal_actions(early):
                    self.room.accept(item, round_id=round_id)
                self.room.dispatch('K1', 'R1', 'K2', 'E1', 'RE', round_id=round_id)
                original = self.room.snapshot(round_id, 'R1')
                self.assertEqual(original['receipt']['status'], before_status)
                self.assertEqual(original['voices'][0]['status'], before_status)
                self.assertEqual(project_events(original['events']), [event for event in final[:2]
                                                                     if event[1] == 'K1'])
                self.assertEqual(project_events(self.room.snapshot(round_id, 'RE')['events']), [
                    ['start', 'E1', None], ['end', 'E1', 'key_release'],
                ])
                self.room.dispatch('D', 'R2', round_id=round_id)
                self.assertEqual(self.room.snapshot(round_id, 'R1')['receipt']['status'], k1_status)
                self.assertEqual(self.room.snapshot(round_id, 'R2')['receipt']['status'], k2_status)
                capture = 'K1' if early else 'K2'
                self.assertEqual([voice['touch_id'] for voice in self.room.snapshot(round_id, 'D')['voices']],
                                 [capture])
                self.room.dispatch('P', round_id=round_id)
                self.assertEqual(project_events(self.room.snapshot(round_id)['events']), final)
                self.assertEqual(project_events(self.room.close(round_id, f'close-{round_id}')['timeline']), final)

    def test_lift_before_down_waits_across_restart_then_ends_once(self):
        self.room.prepare()
        for item in late_pedal_actions(True):
            self.room.accept(item)
        self.room.dispatch('K1', 'R1', 'P', 'K2', 'R2', 'E1', 'RE')
        self.assertEqual(self.room.snapshot(action_id='P')['receipt']['status'], 'waiting_capture')
        self.assertEqual(self.room.snapshot(action_id='R1')['receipt']['status'], 'pending')
        self.assertEqual(project_events(self.room.snapshot(action_id='K1')['events']), [['start', 'K1', None]])
        self.room.restart()
        self.room.dispatch('P', 'R1')
        self.assertEqual(self.room.snapshot(action_id='R1')['receipt']['status'], 'pending')
        self.room.dispatch('D')
        self.assertEqual(self.room.snapshot(action_id='P')['receipt']['status'], 'lifted')
        self.assertEqual(project_events(self.room.snapshot(action_id='K1')['events']), [
            ['start', 'K1', None], ['end', 'K1', 'pedal_up'],
        ])
        before = self.room.snapshot()
        self.room.dispatch('D', 'P', 'R1')
        self.assertEqual(self.room.snapshot(), before)
