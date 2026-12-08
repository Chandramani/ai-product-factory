from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from factory.agents import FactoryError, validate, REVIEW
from factory.core import Factory, ROOT, git, lock, read, write

IMPL = '''
    if not tenant_id or not query.strip():
        return []
    query = query.strip().casefold()
    return [dict(d) for d in DOCUMENTS if d['tenant_id'] == tenant_id
            and (query in d['title'].casefold() or query in d['body'].casefold())]
'''

class ScriptedBackend:
    """Offline protocol test double, not a live-model demonstration."""
    def __init__(self):
        self.calls = []
        self.fail_review = self.fail_build = self.clarify = self.omit = self.mutate = False
    def run(self, role, prompt, cwd, artifacts, schema=None):
        self.calls.append(role)
        if role == 'planner':
            return {'summary':'Scoped lookup', 'criteria':['Tenant-safe lookup'], 'risks':[], 'needs_clarification':self.clarify}
        if role == 'test_planner':
            return {'tests_required':True, 'reason':'Verify tool boundaries independently',
                    'coverage':[{'criterion':'Tenant-safe lookup','cases':['Matches within tenant','Cannot read other tenants']}]}
        if role == 'tester':
            files=[]
            for path in Path(cwd).glob('*/app.py'):
                test=path.parent/'tests/test_independent.py'
                unchanged = test.exists()
                test.write_text('import unittest\nfrom app import search_documents\nclass Boundary(unittest.TestCase):\n def test_isolation(self): self.assertEqual(search_documents("acme", "secret"), [])\n def test_match(self): self.assertEqual([d["id"] for d in search_documents("acme", "renewal")], ["d1"])\n')
                files.append(path.parent.name+'/tests/test_independent.py')
            return {'test_files':files, 'decision':'existing_coverage_sufficient' if unchanged else 'tests_added', 'reason':'Independent boundary coverage verified',
                    'verification_commands':[{'repo':name.split('/')[0],'check_index':0} for name in files],
                    'case_refs':[{'criterion':'Tenant-safe lookup','repo':name.split('/')[0],'file':'tests/test_independent.py','test_id':'test_independent.Boundary.test_isolation'} for name in files], 'coverage':[{'criterion':'Tenant-safe lookup','cases':['Boundary.test_isolation','Boundary.test_match']}]}
        if role == 'approver':
            return {'decision':'MERGE','reason':'Within scope; no blocking findings','note_dispositions':[]}
        if role == 'builder':
            for path in Path(cwd).glob('*/app.py'):
                path.write_text(path.read_text().replace('    raise NotImplementedError', IMPL.rstrip()))
                if self.fail_build:
                    path.write_text(path.read_text() + '\nraise RuntimeError("broken")\n')
            return 'Built'
        if self.mutate:
            next(Path(cwd).glob('*/app.py')).write_text('changed')
        return {'verdict':'FAIL' if self.fail_review else 'PASS',
                'criteria':[{'criterion':'Wrong' if self.omit else 'Tenant-safe lookup', 'met':True, 'evidence':'Inspected predicate and copies'}],
                'blocking_findings':['Missing case'] if self.fail_review else [], 'actionable_findings':[], 'information':[], 'rework_checks':[]}

class FactoryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.backend = ScriptedBackend()
        self.f = Factory(self.root / 'state', lambda *args: self.backend)
        self.add_repo('api')
        cfg=self.f.config();cfg['workspace_root']=str(self.root/'native-workspaces');write(self.f.config_path,cfg)
    def add_repo(self, name):
        path = self.root / name
        shutil.copytree(ROOT / 'examples/support-agent', path, ignore=shutil.ignore_patterns('__pycache__'))
        git(path, 'init', '-b', 'main')
        self.commit(path, 'Initial')
        self.f.register(name, path, ['{python} -m unittest discover -s tests -v'], ['{python} {factory_root}/evaluations/support_agent.py'])
        return path
    def commit(self, path, msg):
        git(path, 'add', '.')
        git(path, '-c', 'user.name=Test', '-c', 'user.email=test@localhost', 'commit', '-m', msg)
    def run_ticket(self, repos=None):
        return self.f.run('Implement tenant-safe lookup', repos)
    def test_multi_repo_end_to_end_with_advanced_target(self):
        web = self.add_repo('web')
        api = self.root / 'api'
        initial = git(api, 'rev-parse', 'HEAD')
        run = self.run_ticket(['api','web'])
        self.assertEqual(run['status'], 'awaiting_approval', run)
        self.assertEqual(git(api, 'rev-parse', 'HEAD'), initial)
        self.assertEqual(self.backend.calls, ['planner','test_planner','builder','tester','reviewer','approver'])
        (api / 'README.md').write_text('Concurrent unrelated change')
        self.commit(api, 'Concurrent')
        result = self.f.merge(run['id'], accept_risk=True)
        self.assertEqual(result['status'], 'merged')
        self.assertEqual(result['merged_repos'], ['api','web'])
        self.assertTrue((api / 'README.md').exists())
        self.assertNotIn('raise NotImplementedError', (web / 'app.py').read_text())
        with self.assertRaises(FactoryError): self.f.merge(run['id'], accept_risk=True)
    def test_failed_checks_retry_but_never_review_or_merge(self):
        self.backend.fail_build = True
        run = self.run_ticket()
        self.assertEqual(run['status'], 'checks_failed', run)
        self.assertEqual(self.backend.calls.count('builder'), 2)
        self.assertNotIn('reviewer', self.backend.calls)
        with self.assertRaises(FactoryError): self.f.merge(run['id'], accept_risk=True)
    def test_clarification_stops_before_build(self):
        self.backend.clarify = True
        self.assertEqual(self.run_ticket()['status'], 'needs_clarification')
        self.assertEqual(self.backend.calls, ['planner'])
    def test_reviewer_failure_is_not_overridden(self):
        self.backend.fail_review = True
        self.assertEqual(self.run_ticket()['status'], 'review_failed')
    def test_missing_criterion_is_not_pass(self):
        self.backend.omit = True
        self.assertEqual(self.run_ticket()['status'], 'review_failed')
    def test_reviewer_mutation_is_detected(self):
        self.backend.mutate = True
        self.assertEqual(self.run_ticket()['status'], 'failed')
    def test_dirty_target_is_untouched(self):
        (self.root / 'api/local.txt').write_text('Keep')
        self.assertEqual(self.run_ticket()['status'], 'failed')
        self.assertEqual(self.backend.calls, [])
        self.assertEqual((self.root / 'api/local.txt').read_text(), 'Keep')
    def test_config_change_invalidates_approval(self):
        run = self.run_ticket()
        cfg = self.f.config(); cfg['max_diff_lines'] = 1
        write(self.f.config_path, cfg)
        with self.assertRaisesRegex(FactoryError, 'Configuration changed'): self.f.merge(run['id'], accept_risk=True)
    def test_candidate_tamper_blocks_merge(self):
        run = self.run_ticket()
        Path(run['repos']['api']['worktree'], 'app.py').write_text('tampered')
        with self.assertRaises(FactoryError): self.f.merge(run['id'], accept_risk=True)
    def test_escalation_requires_acknowledgement(self):
        cfg = self.f.config(); cfg['max_diff_lines'] = 1
        write(self.f.config_path, cfg)
        run = self.run_ticket()
        self.assertTrue(run['risks'])
        with self.assertRaisesRegex(FactoryError, 'accept-risk'): self.f.merge(run['id'])
        self.assertEqual(self.f.merge(run['id'], True)['status'], 'merged')
    def test_baseline_failure_prevents_agent_calls(self):
        cfg = self.f.config(); cfg['repos']['api']['checks'] = [[sys.executable,'-c','raise SystemExit(1)']]
        write(self.f.config_path, cfg)
        run = self.run_ticket()
        self.assertIn('Baseline', run['error'])
        self.assertEqual(self.backend.calls, [])
    def test_combined_regression_blocks_merge(self):
        run = self.run_ticket()
        api = self.root / 'api'
        (api / 'tests/test_regression.py').write_text('import unittest\nclass Fail(unittest.TestCase):\n def test_fail(self): self.fail("regression")\n')
        self.commit(api, 'New regression')
        head = git(api, 'rev-parse', 'HEAD')
        with self.assertRaisesRegex(FactoryError, 'Combined-code checks failed'): self.f.merge(run['id'], accept_risk=True)
        self.assertEqual(git(api, 'rev-parse', 'HEAD'), head)
    def test_cross_repo_checks_run_on_combined_siblings(self):
        self.add_repo('web')
        cfg = self.f.config()
        cfg['cross_checks'] = [[sys.executable,'-c',"from pathlib import Path; assert Path('api/app.py').exists(); assert Path('web/app.py').exists()"]]
        write(self.f.config_path, cfg)
        run = self.run_ticket(['api','web'])
        self.assertEqual(run['status'], 'awaiting_approval', run)
        self.assertEqual(self.f.merge(run['id'], accept_risk=True)['status'], 'merged')
    def test_duplicate_and_invalid_repo_names_rejected(self):
        with self.assertRaises(FactoryError): self.f.register('duplicate', self.root / 'api', ['true'])
        with self.assertRaises(FactoryError): self.f.register('../escape', self.root / 'api', ['true'])
    def test_controller_lock(self):
        with lock(self.f.state):
            with self.assertRaises(FactoryError):
                with lock(self.f.state): pass
    def test_setup_failure_stops_before_agents(self):
        cfg = self.f.config(); cfg['repos']['api']['setup'] = [[sys.executable,'-c','raise SystemExit(1)']]
        write(self.f.config_path, cfg)
        run = self.run_ticket()
        self.assertIn('setup failed', run['error'])
        self.assertEqual(self.backend.calls, [])
    def test_disabled_repo_is_not_silently_run(self):
        cfg = self.f.config(); cfg['repos']['api']['enabled'] = False
        cfg['repos']['api']['disabled_reason'] = 'Needs verified checks'
        write(self.f.config_path, cfg)
        with self.assertRaisesRegex(FactoryError, 'Needs verified checks'): self.run_ticket()
    def test_cleanup_retains_branch_and_evidence(self):
        run = self.run_ticket()
        self.f.merge(run['id'], accept_risk=True)
        self.f.cleanup(run['id'])
        self.assertFalse(Path(run['repos']['api']['worktree']).exists())
        self.assertTrue((self.f.state/'runs'/run['id']/'run.json').exists())
        self.assertEqual(git(self.root/'api','rev-parse',run['repos']['api']['candidate_branch']),run['repos']['api']['head'])
    def test_schema_fails_closed(self):
        with self.assertRaises(ValueError): validate({'verdict':'PASS','criteria':[],'blocking_findings':[],'actionable_findings':[], 'information':[], 'rework_checks':[]}, REVIEW)

if __name__ == '__main__': unittest.main()
