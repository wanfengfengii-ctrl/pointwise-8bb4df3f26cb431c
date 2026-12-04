from rehearsal_demo import sample_score
from tests import RehearsalCase


class PreparationTests(RehearsalCase):
    def test_fixed_binding_uses_the_loaded_revision(self):
        issued = sample_score()
        fixed = self.room.console('POST', '/publish', **issued)
        ready = self.room.console('POST', '/ready', console_id='desk', revision_id='score-1')
        self.assertEqual(ready, {'console_id': 'desk', 'revision_id': 'score-1', 'state': 'ready'})
        bound = self.room.console('POST', '/start', round_id='r', console_id='desk', revision_id='score-1')
        expected = {'round_id': 'r', 'console_id': 'desk', 'revision_id': 'score-1', 'state': 'open'}
        self.assertEqual(bound, expected)
        self.assertEqual(self.room.console('GET', '/bindings', round_id='r'),
                         {**expected, 'mapping': fixed['mapping']})
        self.assertEqual(fixed['mapping']['C4'], {'key': 'C4', 'pitch': 60, 'part': 'low'})
        self.assertEqual(fixed['mapping']['C4-alt'], {'key': 'C4-alt', 'pitch': 60, 'part': 'high'})
        self.assertEqual(self.room.snapshot(), {'round_id': 'r', 'receipts': [], 'voices': [], 'events': []})

    def test_duplicate_key_does_not_change_previously_issued_score(self):
        sample = sample_score()
        fixed = self.room.console('POST', '/publish', **sample)
        duplicate = {'key': 'C4', 'pitch': 61, 'part': 'high'}
        self.rejects(422, 'duplicate_key', self.room.console, 'POST', '/publish',
                     draft_id='new', revision_id='score-2', rows=[*sample['rows'], duplicate])
        self.rejects(404, 'revision_not_found', self.room.console, 'GET', '/revisions', revision_id='score-2')
        self.assertEqual(self.room.console('GET', '/revisions', revision_id='score-1'), fixed)

    def test_reinitialization_preserves_the_edited_draft_and_fixed_score(self):
        sample = sample_score()
        fixed = self.room.console('POST', '/publish', **sample)
        rows = [{'key': 'C4', 'pitch': 62, 'part': 'low'}]
        self.room.console('POST', '/drafts', draft_id='lesson', rows=rows)
        self.room.restart()
        self.assertEqual(self.room.console('GET', '/drafts', draft_id='lesson')['rows'], rows)
        self.assertEqual(self.room.console('POST', '/publish', **sample), fixed)
        self.assertEqual(self.room.console('GET', '/drafts', draft_id='lesson')['rows'], rows)
        invalid = rows + [{'key': 'C4', 'pitch': 63, 'part': 'high'}]
        self.rejects(422, 'duplicate_key', self.room.console, 'POST', '/publish',
                     draft_id='lesson', revision_id='score-2', rows=invalid)
        self.assertEqual(self.room.console('GET', '/drafts', draft_id='lesson')['rows'], rows)
        self.assertEqual(self.room.console('GET', '/revisions', revision_id='score-1'), fixed)
        next_version = self.room.console('POST', '/publish', draft_id='lesson', revision_id='score-2')
        self.assertEqual(next_version['mapping']['C4']['pitch'], 62)

    def test_bad_semitone_or_missing_mapping_fields_are_rejected(self):
        row = {'key': 'C4', 'pitch': 60, 'part': 'low'}
        invalid = [{**row, 'pitch': value} for value in (True, None, 60.5, -1, 128)]
        invalid += [{'key': 'C4', 'part': 'low'}, {**row, 'key': ' '}, {**row, 'part': ''}]
        for bad_row in invalid:
            with self.subTest(row=bad_row):
                self.rejects(422, 'invalid_mapping', self.room.console, 'POST', '/publish',
                             draft_id='bad', revision_id='bad', rows=[bad_row])
        self.rejects(404, 'revision_not_found', self.room.console, 'GET', '/revisions', revision_id='bad')

    def test_unready_console_cannot_open_or_accept_input(self):
        self.room.console('POST', '/publish', **sample_score())
        self.rejects(404, 'revision_not_found', self.room.console, 'POST', '/start',
                     round_id='r', console_id='desk', revision_id='unknown')
        self.rejects(409, 'console_not_ready', self.room.console, 'POST', '/start',
                     round_id='r', console_id='desk', revision_id='score-1')
        first = ('K1', 'press', 'C4')
        self.rejects(404, 'round_not_found', self.room.accept, first)
        self.rejects(404, 'round_not_found', self.room.snapshot)
        self.rejects(404, 'action_not_found', self.room.console, 'GET', '/deliveries',
                     round_id='r', action_id='K1')
        self.room.prepare()
        self.assertEqual(self.room.snapshot()['events'], [])
        self.assertEqual(self.room.accept(first)['touch_id'], 'K1')
        self.room.dispatch('K1')
        self.assertEqual([event['touch_id'] for event in self.room.snapshot()['events']], ['K1'])
