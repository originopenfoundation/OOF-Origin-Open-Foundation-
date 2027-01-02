import os
import subprocess
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools import ai_incidents


ROOT = Path(__file__).resolve().parents[1]


class IncidentWorkflowPrivacyTests(unittest.TestCase):
    def test_processing_state_is_not_tracked_in_the_public_site(self):
        names = ('candidate-queue.json', 'sync-state.json', 'manual-inbox.json',
                 'human-review-queue.json', 'knowledge-reassessment-state.json',
                 'analysis-store.json',
                 'historical-reference-review.json', 'v3-backfill-report.json',
                 'methodological-accuracy-audit.json', 'v3-2-stage-a-capability-audit.json',
                 'v3-4-1-production-audit.json')
        paths = [f'data/ai-incidents/{name}' for name in names]
        paths.extend(('docs/AI_INCIDENT_KNOWLEDGE_LAYER_METHODOLOGICAL_ACCURACY.md',
                      'docs/AI_INCIDENT_V3_2_STAGE_A_IMPLEMENTATION_CAPABILITY_AUDIT.md',
                      'docs/AI_INCIDENT_V3_4_1_PRODUCTION_REMEDIATION_AUDIT.md'))
        result = subprocess.run(['git', 'ls-files', '--', *paths], cwd=ROOT,
                                check=True, capture_output=True, text=True)
        self.assertEqual(result.stdout.strip(), '', 'Private processing state is tracked publicly')

    def test_private_state_is_prepared_before_publication_and_promoted_after(self):
        workflow = (ROOT / '.github/workflows/ai-incident-daily-sync.yml').read_text(encoding='utf-8')
        self.assertIn('OOF_INCIDENT_PRIVATE_ROOT=$RUNNER_TEMP/oof-private-state/data/ai-incidents', workflow)
        self.assertIn("ls-remote --heads origin 'refs/heads/prepared/*'", workflow)
        publish = workflow.split('      - name: Commit changed public projections', 1)[1]
        publish = publish.split('      - name: Request Pages build', 1)[0]
        self.assertLess(publish.index('HEAD:refs/heads/prepared/$GITHUB_RUN_ID'), publish.index('git push\n'))
        self.assertGreater(publish.rindex('promote_private\n'), publish.rindex('git push\n'))

    def test_internal_sync_diagnostics_are_not_printed_to_public_logs(self):
        workflow = (ROOT / '.github/workflows/ai-incident-daily-sync.yml').read_text(encoding='utf-8')
        for output in ('oof-watch.log', 'oof-sync.log', 'oof-analysis.log',
                       'oof-incident-audits.log', 'oof-incident-tests.log'):
            self.assertIn(f'$RUNNER_TEMP/{output}', workflow)

    def test_publication_rebases_and_checks_release_before_each_push(self):
        workflow = (ROOT / '.github/workflows/ai-incident-daily-sync.yml').read_text(encoding='utf-8')
        publish = workflow.split('      - name: Commit changed public projections', 1)[1]
        publish = publish.split('      - name: Request Pages build', 1)[0]
        self.assertEqual(publish.count('git pull --rebase --autostash origin main1'), 2)
        self.assertEqual(publish.count('python tools/build_incident_release_manifest.py --verify'), 2)
        for segment in publish.split('git push')[:-1]:
            self.assertLess(segment.rfind('git pull --rebase --autostash origin main1'),
                            segment.rfind('python tools/build_incident_release_manifest.py --verify'))

    def test_analysis_changes_trigger_public_rebuild(self):
        workflow = (ROOT / '.github/workflows/ai-incident-daily-sync.yml').read_text(encoding='utf-8')
        push_config = workflow.split('  push:', 1)[1].split('  workflow_dispatch:', 1)[0]
        for path in ('tools/ai_incidents.py', 'tools/incident_intelligence_v2.py'):
            self.assertIn(f"'{path}'", push_config)

    def test_sync_refreshes_language_inventory_from_knowledge_registry(self):
        workflow = (ROOT / '.github/workflows/ai-incident-daily-sync.yml').read_text(encoding='utf-8')
        self.assertIn('actions/setup-node@v4', workflow)
        self.assertEqual(workflow.count('node tools/build_lara_language_inventory.cjs'), 2)
        self.assertIn('git add data/localization/lara-language-inventory.json', workflow)

    def test_public_summary_excludes_processing_and_review_diagnostics(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(ai_incidents, 'PUBLIC_ROOT', Path(directory)):
                ai_incidents.export_public([])
            summary = json.loads((Path(directory) / 'summary.json').read_text(encoding='utf-8'))
            for name in ('humanReviewPriorityQueue', 'humanReviewPriorityQueueDetail',
                         'unreviewedAssessments', 'completedAuthorizedReviews',
                         'sourceAcquisition', 'architectureCoverageReviewRequired'):
                self.assertNotIn(name, summary)
            self.assertNotIn('pendingCandidateCount', summary['operationalStatus'])
            self.assertNotIn('sourceErrors', summary['operationalStatus'])
            self.assertIn('generatedAt', summary)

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
