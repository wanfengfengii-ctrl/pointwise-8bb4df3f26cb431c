from rehearsal_demo import project_events
from tests import RehearsalCase


class PerformanceTests(RehearsalCase):
    def test_ordinary_retouch_has_two_original_identities(self):
        self.room.prepare()
        actions = [('K1', 'press', 'C4'), ('R1', 'release', 'C4'),
                   ('K2', 'press', 'C4'), ('R2', 'release', 'C4')]
        self.assertEqual([self.room.accept(item)['touch_id'] for item in actions], ['K1', 'K1', 'K2', 'K2'])
        self.room.dispatch('K1', 'R1', 'K2', 'R2')
        self.assertEqual(project_events(self.room.snapshot()['events']), [
            ['start', 'K1', None], ['end', 'K1', 'key_release'],
            ['start', 'K2', None], ['end', 'K2', 'key_release'],
        ])
        self.assertEqual(self.room.snapshot(action_id='R2')['receipt']['touch_id'], 'K2')

    def test_retouch_release_can_arrive_before_its_press(self):
        self.room.prepare()
        for item in [('K1', 'press', 'C4'), ('R1', 'release', 'C4'),
                     ('K2', 'press', 'C4'), ('R2', 'release', 'C4')]:
            self.room.accept(item)
        self.room.dispatch('K1', 'R1', 'R2')
        early = self.room.snapshot(action_id='R2')
        self.assertEqual(early['receipt']['status'], 'waiting_press')
        self.assertEqual((early['voices'], early['events']), ([], []))
        self.room.dispatch('K2')
        self.assertEqual(project_events(self.room.snapshot(action_id='R2')['events']), [
            ['start', 'K2', None], ['end', 'K2', 'key_release'],
        ])
        self.assertEqual(self.room.snapshot(action_id='R2')['receipt']['status'], 'ended')

    def test_after_capture_new_key_ends_and_captured_key_waits_for_lift(self):
        self.room.prepare()
        for item in [('K1', 'press', 'C4'), ('D', 'pedal_down'), ('E1', 'press', 'E4'),
                     ('R1', 'release', 'C4'), ('RE', 'release', 'E4'), ('P', 'pedal_up')]:
            self.room.accept(item)
        self.room.dispatch('K1', 'D', 'E1', 'R1', 'RE')
        self.assertEqual(self.room.snapshot(action_id='R1')['receipt']['status'], 'sustained')
        self.assertEqual(project_events(self.room.snapshot()['events']), [
            ['start', 'K1', None], ['start', 'E1', None], ['end', 'E1', 'key_release'],
        ])
        self.room.dispatch('P')
        self.assertEqual(project_events(self.room.snapshot()['events'])[-1], ['end', 'K1', 'pedal_up'])

    def test_held_at_pedal_up_ends_only_at_its_own_release(self):
        self.room.prepare()
        actions = [('K1', 'press', 'C4'), ('G1', 'press', 'G4'), ('D', 'pedal_down'),
                   ('E1', 'press', 'E4'), ('R1', 'release', 'C4'), ('RE', 'release', 'E4'),
                   ('P', 'pedal_up'), ('RG', 'release', 'G4')]
        for item in actions:
            self.room.accept(item)
        self.room.dispatch(*(item[0] for item in actions[:-1]))
        held = self.room.snapshot(action_id='G1')
        self.assertEqual(held['voices'][0]['status'], 'sounding')
        self.assertEqual(project_events(held['events']), [['start', 'G1', None]])
        self.assertEqual(project_events(self.room.snapshot()['events'])[-2:], [
            ['end', 'E1', 'key_release'], ['end', 'K1', 'pedal_up'],
        ])
        self.room.dispatch('RG')
        self.assertEqual(project_events(self.room.snapshot(action_id='G1')['events']), [
            ['start', 'G1', None], ['end', 'G1', 'key_release'],
        ])

    def test_reopen_replays_original_payloads_and_rejects_changed_payload(self):
        self.room.prepare()
        press = ('K1', 'press', 'C4')
        accepted = self.room.accept(press)
        self.room.accept(('R1', 'release', 'C4'))
        original = self.room.dispatch('K1', 'R1')
        envelope = self.room.console('GET', '/deliveries', round_id='r', action_id='K1')
        before = self.room.snapshot()
        self.room.restart()
        self.assertEqual(self.room.accept(press), accepted)
        self.assertEqual(self.room.dispatch('K1', 'R1'), original)
        self.assertEqual(self.room.console('GET', '/deliveries', round_id='r', action_id='K1'), envelope)
        self.rejects(409, 'action_conflict', self.room.accept, ('K1', 'press', 'E4'))
        changed = {**envelope, 'fact': {**envelope['fact'], 'key': 'E4'}}
        self.rejects(409, 'delivery_conflict', self.room.sound, 'POST', '/deliver', round_id='r', delivery=changed)
        self.assertEqual(self.room.snapshot(), before)

    def test_foreign_round_and_console_facts_leave_both_ledgers_unchanged(self):
        self.room.prepare()
        self.room.prepare('other', 'other-desk')
        self.room.accept(('K1', 'press', 'C4'))
        message = self.room.console('GET', '/deliveries', round_id='r', action_id='K1')
        before = (self.room.snapshot(), self.room.snapshot('other'))
        self.rejects(409, 'foreign_delivery', self.room.sound, 'POST', '/deliver',
                     round_id='other', delivery=message)
        self.rejects(409, 'foreign_delivery', self.room.sound, 'POST', '/deliver', round_id='r',
                     delivery={**message, 'console_id': 'other-desk'})
        self.assertEqual((self.room.snapshot(), self.room.snapshot('other')), before)
        self.rejects(404, 'action_not_found', self.room.snapshot, 'r', 'K1')

    def test_illegal_physical_actions_leave_the_original_held_touch_usable(self):
        self.room.prepare()
        self.rejects(409, 'key_not_held', self.room.accept, ('R1', 'release', 'C4'))
        self.rejects(409, 'pedal_not_down', self.room.accept, ('P', 'pedal_up'))
        self.room.accept(('K1', 'press', 'C4'))
        self.rejects(409, 'key_already_held', self.room.accept, ('K2', 'press', 'C4'))
        self.room.accept(('D', 'pedal_down'))
        self.rejects(409, 'pedal_already_down', self.room.accept, ('D2', 'pedal_down'))
        self.assertEqual(self.room.accept(('R1', 'release', 'C4'))['touch_id'], 'K1')
        self.room.accept(('P', 'pedal_up'))
        self.room.dispatch('K1', 'D', 'R1', 'P')
        self.assertEqual(project_events(self.room.snapshot()['events']), [
            ['start', 'K1', None], ['end', 'K1', 'pedal_up'],
        ])
