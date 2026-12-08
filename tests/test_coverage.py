"""Coverage sufficiency and review categorization with real controller executions."""
from pathlib import Path
import unittest

import test_factory
from factory.core import FactoryError, git, read, write

BOUNDARY = '''import unittest
from app import search_documents
class Boundary(unittest.TestCase):
 def test_isolation(self): self.assertEqual(search_documents("acme", "secret"), [])
 def test_match(self): self.assertEqual([d["id"] for d in search_documents("acme", "renewal")], ["d1"])
'''


class CoverageTests(unittest.TestCase):
    setUp = test_factory.FactoryTests.setUp
    commit = test_factory.FactoryTests.commit
    add_repo = test_factory.FactoryTests.add_repo

    def existing_coverage(self, change=None):
        original = self.backend.run
        def run(role, prompt, cwd, *args, **kwargs):
            if role == 'tester':
                self.assertIn('Controller-configured verification commands', prompt)
                self.assertIn('check_index', prompt)
                self.assertIn('unittest', prompt)
                self.backend.calls.append(role)
                if change: change(Path(cwd))
                return {'decision': 'existing_coverage_sufficient', 'reason': 'Existing independent boundary cases cover every criterion',
                        'test_files': ['api/tests/test_boundary.py'],
                        'verification_commands': [{'repo': 'api', 'check_index': 0}],
                        'case_refs':[{'criterion':'Tenant-safe lookup','repo':'api','file':'tests/test_boundary.py','test_id':'test_boundary.Boundary.test_isolation'}],
                        'coverage': [{'criterion': 'Tenant-safe lookup', 'cases': ['tests/test_boundary.py::Boundary.test_isolation', 'tests/test_boundary.py::Boundary.test_match']}]}
            result = original(role, prompt, cwd, *args, **kwargs)
            if role == 'builder':
                (Path(cwd)/'api/tests/test_boundary.py').write_text(BOUNDARY)
            return result
        self.backend.run = run

    def test_existing_coverage_passes_without_forced_test_edits(self):
        self.existing_coverage()
        result = self.f.run('Scoped lookup', ['api'])
        self.assertEqual(result['status'], 'awaiting_approval', result)
        report = result['test_report']
        self.assertEqual(report['decision'], 'existing_coverage_sufficient')
        self.assertEqual(len(report['execution_evidence']), 1)
        self.assertEqual(report['execution_evidence'][0]['inspection']['exit_code'], 0)
        recorded = read(self.f.state/'runs'/result['id']/'attempt-1/test-report.json')
        self.assertEqual(recorded['changed_paths'], [])
        self.assertIn('api/tests/test_boundary.py', recorded['independent_file_hashes'])
        self.assertFalse((Path(result['workspace'])/'api/tests/test_independent.py').exists())
        self.assertEqual(self.f.merge(result['id'], True)['status'], 'merged')

    def test_existing_coverage_cannot_hide_a_test_edit(self):
        def edit(cwd): (cwd/'api/tests/test_boundary.py').write_text(BOUNDARY+'\n# changed\n')
        self.existing_coverage(edit)
        result = self.f.run('Scoped lookup', ['api'])
        self.assertEqual(result['status'], 'failed', result)
        self.assertIn('must leave test files unchanged', result['error'])

    def test_existing_coverage_needs_valid_configured_commands(self):
        self.existing_coverage(); original = self.backend.run
        def run(role, *args, **kwargs):
            value = original(role, *args, **kwargs)
            if role == 'tester': value['verification_commands'][0]['check_index'] = 99
            return value
        self.backend.run = run
        result = self.f.run('Scoped lookup', ['api'])
        self.assertEqual(result['status'], 'failed', result)
        self.assertIn('controller-configured checks', result['error'])

    def test_existing_coverage_still_cannot_bypass_failed_evals(self):
        self.existing_coverage()
        cfg = self.f.config(); cfg['repos']['api']['evals'] = [['{python}', '-c', 'raise SystemExit(8)']]; write(self.f.config_path, cfg)
        result = self.f.run('Scoped lookup', ['api'])
        self.assertEqual(result['status'], 'checks_failed', result)
        self.assertNotIn('reviewer', self.backend.calls)

    def test_failed_native_receipt_blocks_release(self):
        self.existing_coverage(); result = self.f.run('Scoped lookup', ['api'])
        result['test_report']['native_test_evidence'][0]['inspection']['exit_code'] = 1
        self.f.save(result)
        with self.assertRaisesRegex(FactoryError, 'not passing'):
            self.f.merge(result['id'], True)

    def test_tampered_execution_evidence_blocks_release(self):
        self.existing_coverage()
        result = self.f.run('Scoped lookup', ['api'])
        result['test_report']['execution_evidence'] = []; self.f.save(result)
        with self.assertRaisesRegex(FactoryError, 'execution evidence'):
            self.f.merge(result['id'], True)

    def test_verified_existing_tests_are_frozen_on_builder_retry(self):
        self.existing_coverage(); original = self.backend.run; rounds = {'build': 0}
        self.backend.fail_review = True
        def run(role, prompt, cwd, *args, **kwargs):
            result = original(role, prompt, cwd, *args, **kwargs)
            if role == 'builder':
                rounds['build'] += 1
                if rounds['build'] == 2: (Path(cwd)/'api/tests/test_boundary.py').write_text('def test_empty(): pass')
            return result
        self.backend.run = run
        result = self.f.run('Scoped lookup', ['api'])
        self.assertEqual(result['status'], 'failed', result)
        self.assertIn('Builder changed independently authored tests', result['error'])
        self.assertEqual(self.backend.calls.count('tester'), 1)

    def test_duplicate_review_categories_fail_closed(self):
        original = self.backend.run
        def run(role, *args, **kwargs):
            value = original(role, *args, **kwargs)
            if role == 'reviewer':
                value['actionable_findings'] = ['Compatibility issue']
                value['information'] = ['Compatibility issue']
            return value
        self.backend.run = run
        result = self.f.run('Scoped lookup', ['api'])
        self.assertEqual(result['status'], 'failed', result)
        self.assertIn('distinct, nonempty', result['error'])

    def test_fabricated_case_reference_cannot_satisfy_coverage(self):
        self.existing_coverage(); original = self.backend.run
        def run(role, *args, **kwargs):
            result = original(role, *args, **kwargs)
            if role == 'tester': result['case_refs'][0]['test_id'] = 'test_boundary.Nope.test_missing'
            return result
        self.backend.run = run
        result = self.f.run('Scoped lookup', ['api'])
        self.assertEqual(result['status'], 'failed', result)
        self.assertIn('not executed successfully', result['error'])

    def test_plain_file_cannot_claim_native_test_execution(self):
        self.existing_coverage(); original = self.backend.run
        def run(role, prompt, cwd, *args, **kwargs):
            result = original(role, prompt, cwd, *args, **kwargs)
            if role == 'builder': (Path(cwd)/'api/tests/NOTES.txt').write_text('')
            if role == 'tester':
                result['test_files'] = ['api/tests/NOTES.txt']
                result['case_refs'][0]['file'] = 'tests/NOTES.txt'
            return result
        self.backend.run = run
        result = self.f.run('Scoped lookup', ['api'])
        self.assertEqual(result['status'], 'failed', result)
        self.assertIn('not executed successfully', result['error'])

    def test_noop_check_cannot_claim_native_test_execution(self):
        self.existing_coverage(); original = self.backend.run
        cfg = self.f.config(); cfg['repos']['api']['checks'].append(['{python}', '-c', 'pass']); write(self.f.config_path, cfg)
        def run(role, *args, **kwargs):
            result = original(role, *args, **kwargs)
            if role == 'tester': result['verification_commands'][0]['check_index'] = 1
            return result
        self.backend.run = run
        result = self.f.run('Scoped lookup', ['api'])
        self.assertEqual(result['status'], 'failed', result)
        self.assertIn('Coverage receipts require', result['error'])

    def test_allow_empty_tests_cannot_waive_coverage_receipts(self):
        cfg = self.f.config(); cfg['repos']['api']['allow_empty_tests'] = True
        cfg['repos']['api']['checks'] = [['{python}', '-m', 'unittest', 'discover', '-s', 'empty']]
        (self.root/'api/empty').mkdir()
        with self.assertRaisesRegex(FactoryError, 'collected no tests'):
            self.f.coverage_receipts(cfg, cfg['repos'], {'api': self.root/'api'}, self.f.state/'coverage-empty',
                                     {'verification_commands':[{'repo':'api','check_index':0}]})

    def test_tester_rewrite_escalation_survives_later_attempt(self):
        self.existing_coverage(); original = self.backend.run; rounds = {'review': 0}
        cfg = self.f.config(); cfg['repos']['api']['protected'] = []; cfg['max_attempts'] = 3; write(self.f.config_path, cfg)
        weak = 'import unittest\nclass Weak(unittest.TestCase):\n def test_empty(self): pass\n'
        def run(role, prompt, cwd, *args, **kwargs):
            result = original(role, prompt, cwd, *args, **kwargs)
            if role == 'builder' and rounds['review'] == 2:
                (Path(cwd)/'api/tests/test_boundary.py').write_text(weak)
            if role == 'reviewer':
                rounds['review'] += 1
                if rounds['review'] <= 2: result['verdict'] = 'FAIL'; result['blocking_findings'] = ['Request a fresh check']
            if role == 'tester' and rounds['review'] >= 1:
                if rounds['review'] == 1:
                    (Path(cwd)/'api/tests/test_boundary.py').write_text(weak)
                    result['decision'] = 'tests_added'
                result['case_refs'][0]['test_id'] = 'test_boundary.Weak.test_empty'
            return result
        self.backend.run = run
        result = self.f.run('Scoped lookup', ['api'])
        self.assertEqual(result['status'], 'awaiting_approval', result)
        self.assertEqual(result['attempt'], 3)
        self.assertTrue(any('previously verified file' in risk for risk in result['policy_escalations']))
        with self.assertRaises(FactoryError): self.f.merge(result['id'])

    def test_malformed_custom_adapter_configuration_fails_before_agents(self):
        cfg = self.f.config(); cfg['repos']['api']['coverage_commands'] = []; write(self.f.config_path, cfg)
        with self.assertRaisesRegex(FactoryError, 'index-to-command'):
            self.f.run('Scoped lookup', ['api'])
        self.assertEqual(self.backend.calls, [])

    def test_missing_adapter_is_reported_before_implementation(self):
        cfg = self.f.config(); cfg['repos']['api']['checks'] = [['{python}', '-c', 'pass']]; write(self.f.config_path, cfg)
        result = self.f.run('Scoped lookup', ['api'])
        self.assertEqual(result['status'], 'failed', result)
        self.assertIn('Configure native coverage_commands', result['error'])
        self.assertNotIn('builder', self.backend.calls)
        self.assertNotIn('tester', self.backend.calls)

    def info_review(self):
        original = self.backend.run
        def run(role, *args, **kwargs):
            value = original(role, *args, **kwargs)
            if role == 'reviewer': value['information'] = ['Controller snapshot inspected; external eval passed']
            return value
        self.backend.run = run

    def test_information_is_reported_without_dispositions_or_ack(self):
        cfg = self.f.config(); cfg['repos']['api']['protected'] = []; write(self.f.config_path, cfg)
        self.info_review()
        result = self.f.run('Scoped lookup', ['api'])
        self.assertEqual(result['status'], 'awaiting_approval', result)
        self.assertEqual(result['risks'], [])
        self.assertEqual(result['approval']['decision'], 'MERGE')
        self.assertEqual(result['note_dispositions'], [])
        self.assertEqual(result['review_summary']['information'], 1)
        self.assertIn('Controller snapshot inspected', (self.f.state/'runs'/result['id']/'report.md').read_text())
        self.assertEqual(self.f.merge(result['id'])['status'], 'merged')

    def test_information_cannot_downgrade_controller_policy(self):
        self.info_review()
        result = self.f.run('Scoped lookup', ['api'])
        self.assertTrue(result['policy_escalations'])
        self.assertEqual(result['approval']['decision'], 'HUMAN')
        with self.assertRaises(FactoryError): self.f.merge(result['id'])

    def test_integration_cannot_drop_previously_verified_cases(self):
        repo = self.root/'api'
        (repo/'app.py').write_text((repo/'app.py').read_text().replace('    raise NotImplementedError', test_factory.IMPL.rstrip()))
        (repo/'tests/test_boundary.py').write_text(BOUNDARY)
        self.commit(repo, 'Covered behavior baseline')
        self.existing_coverage(); original = self.backend.run
        def run(role, prompt, cwd, *args, **kwargs):
            value = original(role, prompt, cwd, *args, **kwargs)
            if role == 'builder':
                path = Path(cwd)/'api/app.py'; path.write_text(path.read_text()+'\n# clarified implementation\n')
            return value
        self.backend.run = run
        result = self.f.run('Scoped lookup', ['api'])
        self.assertEqual(result['status'], 'awaiting_approval', result)
        (repo/'tests/test_boundary.py').unlink(); self.commit(repo, 'Concurrent removal')
        target = git(repo, 'rev-parse', 'HEAD')
        with self.assertRaisesRegex(FactoryError, 'not executed successfully'):
            self.f.merge(result['id'], True)
        self.assertEqual(git(repo, 'rev-parse', 'HEAD'), target)

    def test_combined_information_does_not_create_an_approval_round(self):
        cfg = self.f.config(); cfg['repos']['api']['protected'] = []; write(self.f.config_path, cfg)
        self.info_review(); result = self.f.run('Scoped lookup', ['api'])
        (self.root/'api/README.md').write_text('Concurrent docs'); self.commit(self.root/'api', 'Concurrent')
        approvals = self.backend.calls.count('approver')
        merged = self.f.merge(result['id'])
        self.assertEqual(merged['status'], 'merged')
        self.assertEqual(self.backend.calls.count('approver'), approvals)
        self.assertTrue(merged['combined_reviews'])
        self.assertIn('Controller snapshot inspected', (self.f.state/'runs'/result['id']/'report.md').read_text())

    def test_actionable_finding_cannot_be_dispositioned_as_information(self):
        original = self.backend.run
        def run(role, *args, **kwargs):
            value = original(role, *args, **kwargs)
            if role == 'reviewer':
                value['actionable_findings'] = ['Add compatibility coverage']
                value['information'] = ['The controller has passing logs']
            return value
        self.backend.run = run
        result = self.f.run('Scoped lookup', ['api'])
        self.assertEqual(result['status'], 'failed', result)
        self.assertIn('Every actionable', result['error'])


if __name__ == '__main__': unittest.main()
