import tempfile
import unittest
from pathlib import Path

from tools.incident_private_paths import private_state_root, require_private_state


class PrivateIncidentPathsTests(unittest.TestCase):
    def test_unconfigured_location_is_not_in_the_site_and_mutation_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory) / 'site'
            repo.mkdir()
            self.assertNotEqual(private_state_root(repo, {}).parent, repo)
            with self.assertRaises(RuntimeError):
                require_private_state(repo, {})

    def test_repository_subdirectory_and_relative_path_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory) / 'site'
            repo.mkdir()
            nested = repo / 'private'
            nested.mkdir()
            for value in (str(nested), 'relative/path'):
                with self.assertRaises(ValueError):
                    private_state_root(repo, {'OOF_INCIDENT_PRIVATE_ROOT': value})

    def test_complete_external_state_is_required(self):
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory) / 'site'
            state = Path(directory) / 'state'
            repo.mkdir()
            state.mkdir()
            settings = {'OOF_INCIDENT_PRIVATE_ROOT': str(state)}
            with self.assertRaises(RuntimeError):
                require_private_state(repo, settings)
            for name in ('candidate-queue.json', 'sync-state.json', 'manual-inbox.json',
                         'human-review-queue.json', 'knowledge-reassessment-state.json'):
                (state / name).write_text('{}', encoding='utf-8')
            self.assertEqual(require_private_state(repo, settings), state.resolve())


if __name__ == '__main__':
    unittest.main()
