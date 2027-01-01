import subprocess
import tempfile
import unittest
from pathlib import Path


def git(*args, cwd):
    result = subprocess.run(['git', *args], cwd=cwd, text=True, capture_output=True, check=True)
    return result.stdout.strip()


class PrivateStateTransactionTests(unittest.TestCase):
    def test_prepared_state_is_recoverable_before_main_is_promoted(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            remote = root / 'remote.git'
            work = root / 'work'
            git('init', '--bare', '--initial-branch=main', str(remote), cwd=root)
            git('clone', str(remote), str(work), cwd=root)
            git('config', 'user.name', 'Incident test', cwd=work)
            git('config', 'user.email', 'incident-test@example.invalid', cwd=work)
            (work / 'state.json').write_text('{"queue":1}\n', encoding='utf-8')
            git('add', 'state.json', cwd=work)
            git('commit', '-m', 'Initial state', cwd=work)
            git('push', 'origin', 'HEAD:refs/heads/main', cwd=work)
            previous = git('rev-parse', 'HEAD', cwd=work)

            (work / 'state.json').write_text('{"queue":2}\n', encoding='utf-8')
            git('add', 'state.json', cwd=work)
            git('commit', '-m', 'Prepared state', cwd=work)
            prepared = git('rev-parse', 'HEAD', cwd=work)
            git('push', 'origin', 'HEAD:refs/heads/prepared/123', cwd=work)

            self.assertEqual(git('rev-parse', 'refs/heads/main', cwd=remote), previous)
            self.assertEqual(git('rev-parse', 'refs/heads/prepared/123', cwd=remote), prepared)
            git('push', 'origin', 'HEAD:refs/heads/main', cwd=work)
            git('push', 'origin', ':refs/heads/prepared/123', cwd=work)
            self.assertEqual(git('rev-parse', 'refs/heads/main', cwd=remote), prepared)
            self.assertEqual(git('ls-remote', '--heads', 'origin', 'refs/heads/prepared/*', cwd=work), '')


if __name__ == '__main__':
    unittest.main()
