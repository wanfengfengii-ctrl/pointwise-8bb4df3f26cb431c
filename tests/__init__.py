import unittest
from tempfile import TemporaryDirectory

from protocol import Problem
from rehearsal_demo import Rehearsal


class RehearsalCase(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory(prefix='yuyin-test-'))
        self.room = self.enterContext(Rehearsal(directory))

    def rejects(self, status, code, operation, *args, **kwargs):
        with self.assertRaises(Problem) as raised:
            operation(*args, **kwargs)
        error = raised.exception
        self.assertEqual((error.status, error.code), (status, code))
        return error.details
