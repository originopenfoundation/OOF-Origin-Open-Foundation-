import os
import subprocess
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class IncidentWorkflowPrivacyTests(unittest.TestCase):
    def test_daily_staging_excludes_audit_reports(self):
        workflow = (ROOT / '.github/workflows/ai-incident-daily-sync.yml').read_text(encoding='utf-8')
        add_lines = [line.strip() for line in workflow.splitlines() if line.strip().startswith('git add ')]
        incident_add = next(line for line in add_lines if line.startswith('git add data/ai-incidents '))
        self.assertIn(':(exclude)data/ai-incidents/*audit*', incident_add)
        self.assertFalse(any('audit.json' in line.lower() or 'audit.md' in line.lower() for line in add_lines))
        self.assertIn('git diff --cached --quiet', workflow)
        result = subprocess.run(
            ['git', 'ls-files', '--', 'data/ai-incidents', ':(exclude)data/ai-incidents/*audit*'],
            cwd=ROOT, check=False, capture_output=True, text=True,
            env={key: value for key, value in os.environ.items() if not key.upper().startswith('GIT_CONFIG_')},
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(any('audit' in path.lower() for path in result.stdout.splitlines()))


if __name__ == '__main__':
    unittest.main()
