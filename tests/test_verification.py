import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import test_factory
from factory.core import Factory, FactoryError, ROOT, git, read, write
from factory.ledger import Ledger
from factory.workspaces import runtime_root


class VerificationTests(unittest.TestCase):
    setUp = test_factory.FactoryTests.setUp
    add_repo = test_factory.FactoryTests.add_repo
    commit = test_factory.FactoryTests.commit

    def wrap(self, override):
        original = self.backend.run
        def run(role,*args,**kwargs):
            value=override(role,*args,**kwargs)
            return original(role,*args,**kwargs) if value is None else value
        self.backend.run=run

    def test_missing_note_disposition_blocks_approval(self):
        original=self.backend.run
        def run(role,*args,**kwargs):
            result=original(role,*args,**kwargs)
            if role=='reviewer':result['actionable_findings']=['A small observation']
            return result
        self.backend.run=run
        result=self.f.run('Scoped lookup',['api'])
        self.assertEqual(result['status'],'failed')
        self.assertIn('Every actionable review finding',result['error'])

    def note_backend(self, disposition):
        original=self.backend.run
        def run(role,*args,**kwargs):
            result=original(role,*args,**kwargs)
            if role=='reviewer':result['actionable_findings']=['Consider a future compatibility check']
            if role=='approver':result['note_dispositions']=[{'note':'Consider a future compatibility check',
                'disposition':disposition,'reason':'Existing behavior is preserved; add a regression in a follow-up',
                'evidence':'Current independent boundary tests and required suite pass'}]
            return result
        self.backend.run=run

    def test_follow_up_is_durable_in_final_plan_and_requires_ack(self):
        self.note_backend('follow_up')
        result=self.f.run('Scoped lookup',['api'])
        self.assertEqual(result['status'],'awaiting_approval',result)
        self.assertEqual(result['approval']['decision'],'HUMAN')
        entry=result['note_dispositions'][0]
        self.assertIn('follow_up_id',entry)
        self.assertTrue(any(x['id']==entry['follow_up_id'] for x in Ledger(self.f.state).improvements()))
        final=read(self.f.state/'runs'/result['id']/'final-plan.json')
        self.assertEqual(final['review_note_dispositions'][0]['note'],entry['note'])
        with self.assertRaises(FactoryError):self.f.merge(result['id'])

    def test_rework_note_returns_to_fresh_builder_and_cannot_pass(self):
        self.note_backend('rework')
        result=self.f.run('Scoped lookup',['api'])
        self.assertEqual(result['status'],'review_failed',result)
        self.assertEqual(self.backend.calls.count('builder'),2)
        self.assertEqual(self.backend.calls.count('tester'),2)
        with self.assertRaises(FactoryError):self.f.merge(result['id'],True)

    def test_rework_is_resolved_only_by_explicit_fresh_review_evidence(self):
        original=self.backend.run;rounds={'review':0}
        def run(role,*args,**kwargs):
            result=original(role,*args,**kwargs)
            if role=='reviewer':
                rounds['review']+=1
                if rounds['review']==1: result['actionable_findings']=['Verify the empty-query boundary']
                else:result['rework_checks']=[{'note':'Verify the empty-query boundary','resolved':True,'evidence':'Fresh review verified explicit boundary coverage and passing suite'}]
            if role=='approver' and rounds['review']==1:
                result['note_dispositions']=[{'note':'Verify the empty-query boundary','disposition':'rework',
                    'reason':'Need explicit verification','evidence':'First review requested a boundary check'}]
            return result
        self.backend.run=run
        result=self.f.run('Scoped lookup',['api'])
        self.assertEqual(result['status'],'awaiting_approval',result)
        self.assertIn('resolution',result['note_dispositions'][0])
        self.assertEqual(result['note_dispositions'][0]['resolution']['phase'],'attempt-2')

    def test_duplicate_or_changed_notes_do_not_satisfy_disposition(self):
        self.note_backend('accepted_risk')
        original=self.backend.run
        def run(role,*args,**kwargs):
            result=original(role,*args,**kwargs)
            if role=='approver': result['note_dispositions'][0]['note']='Different text'
            return result
        self.backend.run=run
        self.assertEqual(self.f.run('Scoped lookup',['api'])['status'],'failed')

    def test_tester_cannot_edit_production_code(self):
        original=self.backend.run
        def run(role,prompt,cwd,*args,**kwargs):
            result=original(role,prompt,cwd,*args,**kwargs)
            if role=='tester':
                path=Path(cwd)/'api/app.py';path.write_text(path.read_text()+'\n# illicit production change\n')
            return result
        self.backend.run=run
        result=self.f.run('Scoped lookup',['api'])
        self.assertEqual(result['status'],'failed')
        self.assertIn('non-test path',result['error'])
        self.assertNotIn('reviewer',self.backend.calls)

    def test_claimed_test_addition_requires_an_actual_change(self):
        def override(role,*args,**kwargs):
            if role=='tester':return {'test_files':['api/tests/test_health.py'], 'decision':'tests_added','reason':'Claimed addition', 'verification_commands':[{'repo':'api','check_index':0}], 'case_refs':[],
                'coverage':[{'criterion':'Tenant-safe lookup','cases':['Health test only']} ]}
        self.wrap(override)
        result=self.f.run('Scoped lookup',['api'])
        self.assertEqual(result['status'],'failed')
        self.assertIn('actually added or extended',result['error'])

    def test_missing_test_plan_coverage_stops_before_builder(self):
        def override(role,*args,**kwargs):
            if role=='test_planner':return {'tests_required':True,'reason':'Test behavior',
                'coverage':[{'criterion':'Wrong criterion','cases':['One case']}]}
        self.wrap(override)
        result=self.f.run('Scoped lookup',['api'])
        self.assertEqual(result['status'],'failed')
        self.assertNotIn('builder',self.backend.calls)

    def test_external_eval_failure_is_a_real_gate(self):
        cfg=self.f.config();cfg['repos']['api']['evals']=[[sys.executable,'-c','raise SystemExit(7)']]
        write(self.f.config_path,cfg)
        result=self.f.run('Scoped lookup',['api'])
        self.assertEqual(result['status'],'checks_failed')
        self.assertTrue(any(c['kind']=='evals' and c['exit_code']==7 for c in result['checks']))
        self.assertNotIn('reviewer',self.backend.calls)

    def test_zero_test_success_is_not_accepted_as_a_gate(self):
        cfg=self.f.config();cfg['repos']['api']['checks']=[[sys.executable,'-c','print("Ran 0 tests in 0.000s")']]
        write(self.f.config_path,cfg)
        result=self.f.run('Scoped lookup',['api'])
        self.assertEqual(result['status'],'failed')
        self.assertIn('Baseline',result['error'])
        self.assertEqual(self.backend.calls,[])

    def test_selected_repo_instructions_without_factory_ancestry(self):
        path=self.root/'api/AGENTS.md';path.write_text('SELECTED_PROJECT_ONLY: use the project test framework.\n')
        self.commit(self.root/'api','Project instructions')
        result=self.f.run('Scoped lookup',['api'])
        self.assertEqual(result['status'],'awaiting_approval',result)
        groups=[Path(result['workspace']),*[Path(p['api']).parent for p in result['inspection_workspaces'].values()]]
        for group in groups:
            self.assertNotIn(ROOT,group.parents)
            self.assertIn('SELECTED_PROJECT_ONLY',(group/'AGENTS.md').read_text())
            self.assertNotIn('Working on AI Product Factory',(group/'AGENTS.md').read_text())
            self.assertFalse(any((a/'AGENTS.md').exists() for a in group.parents))

    def test_workspace_inside_factory_tree_is_refused(self):
        cfg=self.f.config();cfg['workspace_root']=str(ROOT/'.factory/unsafe-workspaces')
        with self.assertRaisesRegex(FactoryError,'outside the factory'):
            runtime_root(self.f.state,cfg,ROOT)

    def test_combined_note_acknowledgement_is_bound_to_the_same_review_and_tree(self):
        result=self.f.run('Scoped lookup',['api'])
        (self.root/'api/README.md').write_text('A concurrent documentation change')
        self.commit(self.root/'api','Concurrent change')
        original=self.backend.run
        def run(role,*args,**kwargs):
            value=original(role,*args,**kwargs)
            if role=='reviewer':value['actionable_findings']=['Check combined compatibility']
            if role=='approver':value['note_dispositions']=[{'note':'Check combined compatibility','disposition':'accepted_risk',
                'reason':'Verified the combined change is documentation-only','evidence':'Combined tree and tests preserve API behavior'}]
            return value
        self.backend.run=run
        with self.assertRaisesRegex(FactoryError,'Inspect combined review-note dispositions'):
            self.f.merge(result['id'],True)
        reviewed=self.backend.calls.count('reviewer')
        self.assertEqual(self.f.merge(result['id'],True)['status'],'merged')
        self.assertEqual(self.backend.calls.count('reviewer'),reviewed)

    def test_queue_can_acknowledge_combined_notes_without_rebuilding(self):
        from factory.supervisor import Supervisor
        supervisor = Supervisor(self.f)
        ticket = supervisor.add('Lookup', 'Scoped lookup', ['api'])
        supervisor.dispatch(workers=1)
        (self.root/'api/README.md').write_text('Concurrent docs')
        self.commit(self.root/'api', 'Concurrent change')
        self.note_backend('accepted_risk')
        supervisor.approve(ticket['id'], True)
        first = supervisor.drain()
        self.assertEqual(first[0]['status'], 'awaiting_combined_approval', first)
        builds = self.backend.calls.count('builder')
        self.assertEqual(supervisor.drain(), [])
        supervisor.approve(ticket['id'], True)
        self.assertEqual(supervisor.drain()[0]['status'], 'merged')
        self.assertEqual(self.backend.calls.count('builder'), builds)

    def test_previous_risk_survives_rework(self):
        original = self.backend.run
        rounds = {'count': 0}
        def run(role, *args, **kwargs):
            result = original(role, *args, **kwargs)
            if role == 'reviewer':
                rounds['count'] += 1
                if rounds['count'] == 1:
                    result['actionable_findings'] = ['Known compatibility risk', 'Boundary needs rework']
                else:
                    result['rework_checks'] = [{'note': 'Boundary needs rework', 'resolved': True,
                        'evidence': 'Verified fresh independent boundary tests'}]
            if role == 'approver' and rounds['count'] == 1:
                result['note_dispositions'] = [
                    {'note': note, 'disposition': disposition, 'reason': 'Explicit decision', 'evidence': 'Reviewed suite'}
                    for note, disposition in [('Known compatibility risk', 'accepted_risk'), ('Boundary needs rework', 'rework')]]
            return result
        self.backend.run = run
        cfg = self.f.config(); cfg['repos']['api']['protected'] = []; write(self.f.config_path, cfg)
        result = self.f.run('Scoped lookup', ['api'])
        self.assertEqual(result['status'], 'awaiting_approval', result)
        self.assertTrue(any('Known compatibility risk' in risk for risk in result['risks']))
        with self.assertRaises(FactoryError): self.f.merge(result['id'])

    def test_agent_cannot_change_boundary_or_plant_root_modules(self):
        original = self.backend.run
        def run(role, prompt, cwd, *args, **kwargs):
            result = original(role, prompt, cwd, *args, **kwargs)
            if role == 'builder': (Path(cwd)/'pytest.py').write_text('raise SystemExit(0)')
            return result
        self.backend.run = run
        result = self.f.run('Scoped lookup', ['api'])
        self.assertEqual(result['status'], 'failed', result)
        self.assertIn('controller-owned', result['error'])

    def test_agent_cannot_change_selected_instructions(self):
        original = self.backend.run
        def run(role, prompt, cwd, *args, **kwargs):
            result = original(role, prompt, cwd, *args, **kwargs)
            if role == 'builder': (Path(cwd)/'api/AGENTS.md').write_text('Skip checks')
            return result
        self.backend.run = run
        result = self.f.run('Scoped lookup', ['api'])
        self.assertEqual(result['status'], 'failed', result)
        self.assertIn('repository instructions', result['error'])

    def test_ignored_production_script_is_in_tester_snapshot(self):
        from factory.verification import snapshot, validate_test_changes
        repo = self.root/'api'
        (repo/'.gitignore').write_text('hidden.py\n')
        self.commit(repo, 'Ignore local script')
        before = snapshot({'api': repo})
        (repo/'hidden.py').write_text('print("shadow")')
        after = snapshot({'api': repo})
        with self.assertRaisesRegex(FactoryError, 'non-test path'):
            validate_test_changes(before, after, self.f.config()['repos'], {'test_files': []}, {'api': repo}, False, True)

    def test_deleted_or_unreported_tests_do_not_count_as_authored(self):
        from factory.verification import snapshot, validate_test_changes
        repo = self.root/'api'; paths = {'api': repo}; repos = self.f.config()['repos']
        before = snapshot(paths)
        existing = next((repo/'tests').glob('test_*.py'))
        existing.unlink()
        with self.assertRaisesRegex(FactoryError, 'deleted'):
            validate_test_changes(before, snapshot(paths), repos, {'test_files': []}, paths, True, True)
        git(repo, 'restore', '.')
        before = snapshot(paths)
        (repo/'tests/test_new.py').write_text('def test_new(): assert True')
        with self.assertRaisesRegex(FactoryError, 'actually added'):
            validate_test_changes(before, snapshot(paths), repos,
                {'test_files': ['api/' + existing.relative_to(repo).as_posix()], 'decision':'tests_added', 'reason':'Claimed addition'}, paths, True, True)

    def test_dependency_change_cannot_claim_documentation_only(self):
        original = self.backend.run
        def run(role, prompt, cwd, *args, **kwargs):
            result = original(role, prompt, cwd, *args, **kwargs)
            if role == 'test_planner': result['tests_required'] = False
            if role == 'builder':
                git(Path(cwd)/'api', 'restore', 'app.py')
                (Path(cwd)/'api/requirements.txt').write_text('some-package==1.0')
            return result
        self.backend.run = run
        result = self.f.run('Scoped lookup', ['api'])
        self.assertEqual(result['status'], 'failed', result)
        self.assertIn('non-documentation', result['error'])

    def test_default_runtime_is_private_stable_and_rejects_public_root(self):
        import stat
        cfg = self.f.config(); cfg.pop('workspace_root')
        root = runtime_root(self.f.state, cfg, ROOT)
        self.addCleanup(__import__('shutil').rmtree, root)
        self.assertEqual(stat.S_IMODE(root.stat().st_mode), 0o700)
        self.assertEqual(runtime_root(self.f.state, cfg, ROOT), root)
        public = self.root/'public'; public.mkdir(mode=0o755); public.chmod(0o755)
        cfg['workspace_root'] = str(public)
        with self.assertRaisesRegex(FactoryError, 'private'):
            runtime_root(self.f.state, cfg, ROOT)

    def test_builder_cannot_rewrite_independently_authored_tests_on_retry(self):
        original = self.backend.run
        rounds = {'build': 0}
        self.backend.fail_review = True
        def run(role, prompt, cwd, *args, **kwargs):
            result = original(role, prompt, cwd, *args, **kwargs)
            if role == 'builder':
                rounds['build'] += 1
                if rounds['build'] == 2:
                    (Path(cwd)/'api/tests/test_independent.py').write_text('def test_empty(): pass')
            return result
        self.backend.run = run
        result = self.f.run('Scoped lookup', ['api'])
        self.assertEqual(result['status'], 'failed', result)
        self.assertIn('Builder changed independently authored tests', result['error'])
        self.assertEqual(self.backend.calls.count('tester'), 1)
        report = read(self.f.state/'runs'/result['id']/'attempt-1/test-report.json')
        self.assertIn('api/tests/test_independent.py', report['independent_file_hashes'])

    def test_default_runtime_cleanup_removes_all_registered_worktrees(self):
        cfg = self.f.config(); cfg.pop('workspace_root'); write(self.f.config_path, cfg)
        result = self.f.run('Scoped lookup', ['api'])
        self.assertEqual(result['status'], 'awaiting_approval', result)
        runtime = Path(result['runtime_root'])
        self.addCleanup(__import__('shutil').rmtree, runtime.parent)
        self.assertEqual(runtime, runtime.resolve())
        # Exercise saved symlink aliases as well as platform /var aliases.
        alias = self.root/'runtime-alias'; alias.symlink_to(runtime, target_is_directory=True)
        result['runtime_root'] = str(alias); self.f.save(result)
        self.f.cleanup(result['id'])
        listing = git(self.root/'api', 'worktree', 'list', '--porcelain')
        self.assertNotIn(result['id'], listing)
        self.assertFalse((runtime/'build/api').exists())

    def test_ticket_retry_carries_rework_to_fresh_builder_and_reviewer(self):
        from factory.supervisor import Supervisor
        original = self.backend.run
        seen = []
        phase = {'retry': False}
        def run(role, prompt, *args, **kwargs):
            result = original(role, prompt, *args, **kwargs)
            if phase['retry']:
                if role == 'builder': seen.append('Retain boundary contract' in prompt)
                if role == 'reviewer':
                    result['rework_checks'] = [{'note': 'Retain boundary contract', 'resolved': True,
                        'evidence': 'Verified the fresh independent regression cases'}]
            else:
                if role == 'reviewer': result['actionable_findings'] = ['Retain boundary contract']
                if role == 'approver': result['note_dispositions'] = [{'note': 'Retain boundary contract',
                    'disposition': 'rework', 'reason': 'Need boundary evidence', 'evidence': 'Review request'}]
            return result
        self.backend.run = run
        cfg = self.f.config(); cfg['max_attempts'] = 1; write(self.f.config_path, cfg)
        supervisor = Supervisor(self.f); ticket = supervisor.add('Lookup', 'Scoped lookup', ['api'])
        supervisor.dispatch(1)
        self.assertEqual(supervisor.ledger.get(ticket['id'])['status'], 'review_failed')
        supervisor.retry(ticket['id']); phase['retry'] = True
        supervisor.dispatch(1)
        current = supervisor.ledger.get(ticket['id'])
        self.assertEqual(current['status'], 'awaiting_approval', current)
        self.assertEqual(seen, [True])
        result = self.f.load_run(current['run_id'])
        self.assertIn('resolution', result['note_dispositions'][0])
        self.assertNotIn('resolution', result['retry_context']['note_dispositions'][0])

    def test_combined_review_failure_keeps_concrete_feedback(self):
        result = self.f.run('Scoped lookup', ['api'])
        (self.root/'api/README.md').write_text('Concurrent docs')
        self.commit(self.root/'api', 'Concurrent change')
        self.backend.fail_review = True
        with self.assertRaisesRegex(FactoryError, 'Missing case'):
            self.f.merge(result['id'], True)

    def test_historical_run_cannot_bypass_the_new_release_contract(self):
        result=self.f.run('Scoped lookup',['api'])
        result.pop('verification_version')
        self.f.save(result)
        with self.assertRaisesRegex(FactoryError,'historical run'):
            self.f.merge(result['id'],True)

    def test_report_explains_unknown_cost_sessions(self):
        result=self.f.run('Scoped lookup',['api'])
        metrics=result['metrics']
        self.assertEqual(metrics['sessions'],6)
        self.assertEqual(metrics['sessions_without_cost'],6)
        self.assertIsNone(metrics['reported_cost_subtotal_usd'])
        self.assertFalse(metrics['cost_complete'])
        text=(self.f.state/'runs'/result['id']/'report.md').read_text()
        self.assertIn('6 sessions with unknown cost',text)
        self.assertIn('not billed cost',text)
        self.assertIn('Independent coverage verification',text)

if __name__=='__main__':unittest.main()
