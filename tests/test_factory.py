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
            return {'summary':'Scoped lookup', 'change_summary':'Users can search within their tenant. This keeps other tenants private.', 'criteria':['Tenant-safe lookup'], 'risks':[], 'needs_clarification':self.clarify}
        if role == 'test_planner':
            return {'tests_required':True, 'reason':'Verify tool boundaries independently',
                    'coverage':[{'criterion_id':'C1','cases':['Matches within tenant','Cannot read other tenants']}]}
        if role == 'tester':
            files=[]
            for path in Path(cwd).glob('*/app.py'):
                test=path.parent/'tests/test_independent.py'
                unchanged = test.exists()
                test.write_text('import unittest\nfrom app import search_documents\nclass Boundary(unittest.TestCase):\n def test_isolation(self): self.assertEqual(search_documents("acme", "secret"), [])\n def test_match(self): self.assertEqual([d["id"] for d in search_documents("acme", "renewal")], ["d1"])\n')
                files.append(path.parent.name+'/tests/test_independent.py')
            return {'test_files':files, 'decision':'existing_coverage_sufficient' if unchanged else 'tests_added', 'reason':'Independent boundary coverage verified',
                    'verification_commands':[{'repo':name.split('/')[0],'check_index':0} for name in files],
                    'case_refs':[{'criterion_id':'C1','repo':name.split('/')[0],'file':'tests/test_independent.py','test_id':'test_independent.Boundary.test_isolation'} for name in files], 'coverage':[{'criterion_id':'C1','cases':['Boundary.test_isolation','Boundary.test_match']}]}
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
                'criteria':[{'criterion_id':'C2' if self.omit else 'C1', 'met':True, 'evidence':'Inspected predicate and copies'}],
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
    def test_candidate_commit_message(self):
        scripted_run = self.backend.run
        prompts = {}

        def capture_prompt(role, prompt, *args, **kwargs):
            prompts[role] = prompt
            return scripted_run(role, prompt, *args, **kwargs)

        self.backend.run = capture_prompt
        cfg = self.f.config()
        cfg['providers'] = {'builder': 'claude', 'reviewer': 'codex'}
        write(self.f.config_path, cfg)
        run = self.run_ticket()
        self.assertEqual(run['status'], 'awaiting_approval', run)
        message = git(self.root / 'api', 'log', '-1', '--format=%B', run['repos']['api']['head'])
        self.assertTrue(message.startswith('Implement tenant-safe lookup\n\nUsers can search within their tenant. This keeps other tenants private.\n\n'))
        self.assertNotIn('Scoped lookup', message)
        self.assertIn(f"Factory-Run: {run['id']}\nFactory-Attempt: 1\nFactory-Builder: claude\nFactory-Reviewer: codex", message)
        self.assertNotIn(f"factory: {run['id']} attempt", message)
        for role in ('test_planner', 'builder'):
            self.assertIn('"summary": "Scoped lookup"', prompts[role])

    def test_missing_or_blank_change_summary_stops_before_test_planning(self):
        scripted_run = self.backend.run
        for value in (None, '', '   '):
            with self.subTest(value=value):
                self.backend.calls.clear()

                def invalid_plan(role, prompt, cwd, artifacts, schema=None):
                    result = scripted_run(role, prompt, cwd, artifacts, schema)
                    if role == 'planner':
                        self.assertIn('change_summary', prompt)
                        self.assertIn('2–3 plain sentences', prompt)
                        self.assertIn('at most 400 characters', prompt)
                        self.assertIn('no file paths, line numbers', prompt)
                        self.assertIn('function or field names', prompt)
                        if value is None:
                            del result['change_summary']
                        else:
                            result['change_summary'] = value
                    return result

                self.backend.run = invalid_plan
                run = self.run_ticket()
                self.assertEqual(run['status'], 'failed', run)
                self.assertTrue(run['error'])
                self.assertEqual(self.backend.calls, ['planner'])
                self.assertFalse((self.f.state / 'runs' / run['id'] / 'plan.json').exists())

    def scripted_summaries(self, *summaries):
        """The planner returns these change_summary values in turn; other roles are unchanged."""
        scripted_run, queue, prompts = self.backend.run, list(summaries), []

        def run(role, prompt, cwd, artifacts, schema=None):
            result = scripted_run(role, prompt, cwd, artifacts, schema)
            if role == 'planner':
                prompts.append(prompt)
                result['change_summary'] = queue.pop(0)
            return result
        self.backend.run = run
        return prompts

    def test_rejected_change_summary_is_asked_again_once(self):
        prompts = self.scripted_summaries('Update factory/messages.py for readers.',
                                          'Pull requests read better for reviewers.')
        run = self.run_ticket()
        self.assertNotEqual(run['status'], 'failed', run)
        self.assertEqual(self.backend.calls[:3], ['planner', 'planner', 'test_planner'])
        self.assertIn("code reference ('factory/messages.py')", prompts[1])
        plan = read(self.f.state / 'runs' / run['id'] / 'plan.json')
        self.assertEqual(plan['change_summary'], 'Pull requests read better for reviewers.')
        self.assertNotIn('change_summary_note', run)

    def test_twice_rejected_change_summary_falls_back_without_failing_the_run(self):
        self.scripted_summaries('Update `change_text`.', 'Edit messages.py now.')
        run = self.run_ticket()
        self.assertNotEqual(run['status'], 'failed', run)
        self.assertEqual(self.backend.calls.count('planner'), 2)
        plan = read(self.f.state / 'runs' / run['id'] / 'plan.json')
        self.assertEqual(plan['change_summary'], 'Scoped lookup')  # first sentence of the spec
        self.assertIn('rejected twice', run['change_summary_note'])
        report = (self.f.state / 'runs' / run['id'] / 'report.md').read_text()
        self.assertIn('## Change summary', report)

    def test_change_summary_validator_allows_prose_and_catches_code_references(self):
        from factory.core import validate_change_summary
        for text in ('x' * 401, '', '  ', 'Update factory/messages.py.',
                     r'Update factory\messages.py.', 'Update messages.py:23.',
                     'Edit messages.py now.', 'Update `change_text`.', 'Touches src/atrm/tools today.'):
            with self.subTest(text=text):
                self.assertTrue(validate_change_summary(text))
        for text in ('x' * 400, 'Users see clearer changes. Operators can review them faster.',
                     'Each check shows a pass/fail line, e.g. for operators.',
                     'Works with Node.js and/or Python; the CI/CD notice is unchanged.',
                     'Runs at 10:30, as line 23 of the contract requires.'):
            with self.subTest(text=text):
                self.assertEqual(validate_change_summary(text), '')

    def test_builder_cannot_commit_candidate(self):
        scripted_run = self.backend.run

        def builder_commits(role, prompt, cwd, artifacts, schema=None):
            result = scripted_run(role, prompt, cwd, artifacts, schema)
            if role == 'builder':
                self.commit(next(Path(cwd).glob('*/app.py')).parent, 'Unauthorized builder commit')
            return result

        self.backend.run = builder_commits
        run = self.run_ticket()
        self.assertEqual(run['status'], 'failed', run)
        self.assertIn('Builder changed HEAD', run['error'])
        self.assertNotIn('reviewer', self.backend.calls)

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

class CriterionIDTests(unittest.TestCase):
    def setUp(self):
        self.plan = {'criteria': ['A long criterion describing tenant isolation precisely.',
                                  'A second criterion describing successful matches.']}

    def review(self, ids):
        return {'verdict': 'PASS', 'criteria': [
            {'criterion_id': cid, 'met': True, 'evidence': 'Inspected behavior'} for cid in ids],
            'blocking_findings': [], 'actionable_findings': [], 'information': [], 'rework_checks': []}

    def test_controller_ids_are_stable_in_plan_order(self):
        from factory.verification import criterion_ids, format_criteria
        plan = {'criteria': [f'Behavior {i}.' for i in range(1, 14)]}
        self.assertEqual(criterion_ids(plan), [f'C{i}' for i in range(1, 14)])
        self.assertEqual(format_criteria(plan).splitlines(),
                         [f'C{i}: Behavior {i}.' for i in range(1, 14)])

    def test_ids_replace_word_for_word_matching(self):
        from factory.verification import validate_coverage, enrich_criteria
        entries = [{'criterion_id': 'C1', 'criterion': 'Isolation', 'cases': ['Boundary']},
                   {'criterion_id': 'C2', 'criterion': 'Matches', 'cases': ['Success']}]
        validate_coverage(entries, self.plan)
        enrich_criteria(entries, self.plan)
        self.assertEqual([e['criterion'] for e in entries], self.plan['criteria'])
        review = self.review(['C1', 'C2'])
        review['criteria'][0]['criterion'] = 'Paraphrased isolation'
        self.assertTrue(Factory.review_passes(review, self.plan))
        self.assertEqual([e['criterion'] for e in review['criteria']], self.plan['criteria'])

    def test_invalid_coverage_and_review_ids_name_the_bad_id(self):
        from factory.verification import validate_coverage
        for ids, message in [(['C1', 'C99'], 'Unknown criterion ID.*C99'),
                             (['C1'], 'Missing criterion ID C2'),
                             ([], 'Missing criterion ID C1'),
                             (['C1', 'C1'], 'Duplicate criterion ID C1'),
                             (['C2', 'C1'], 'Out-of-order criterion ID C2'),
                             (['C0'], 'Unknown criterion ID.*C0')]:
            with self.subTest(ids=ids):
                with self.assertRaisesRegex(FactoryError, message):
                    validate_coverage([{'criterion_id': cid, 'cases': ['Boundary']} for cid in ids], self.plan)
                review = self.review(ids)
                self.assertFalse(Factory.review_passes(review, self.plan))
                self.assertRegex(review['information'][-1], message)

    def test_case_refs_allow_multiple_cases_and_require_every_known_id(self):
        from factory.verification import validate_case_receipts
        case = {'repo': 'api', 'file': 'tests/test_boundary.py', 'test_id': 'test_boundary.Boundary.test_isolation'}
        report = {'test_files': ['api/tests/test_boundary.py'],
                  'verification_commands': [{'repo': 'api', 'check_index': 0}]}
        receipt = {'exit_code': 0, 'cases': [case]}
        evidence = [{'repo': 'api', 'check_index': 0, 'candidate': receipt, 'inspection': receipt}]
        for ids, message in [(['C1'], 'Missing criterion ID C2'),
                             (['C1', 'C99'], 'Unknown criterion ID.*C99')]:
            report['case_refs'] = [{**case, 'criterion_id': cid} for cid in ids]
            with self.assertRaisesRegex(FactoryError, message):
                validate_case_receipts(report, evidence, self.plan['criteria'])
        report['case_refs'] = [{**case, 'criterion_id': cid} for cid in ['C2', 'C1', 'C1']]
        validate_case_receipts(report, evidence, self.plan['criteria'])

    def test_legacy_review_keeps_exact_text_rules(self):
        review = self.review(['C1', 'C2'])
        for entry, text in zip(review['criteria'], self.plan['criteria']):
            del entry['criterion_id']
            entry['criterion'] = text
        self.assertTrue(Factory.review_passes(review, self.plan, stored=True))
        review['criteria'][0]['criterion'] = 'Shortened'
        self.assertFalse(Factory.review_passes(review, self.plan, stored=True))


class CriterionPersistenceTests(unittest.TestCase):
    setUp = FactoryTests.setUp
    add_repo = FactoryTests.add_repo
    commit = FactoryTests.commit
    run_ticket = FactoryTests.run_ticket

    def test_new_records_prompts_and_release_contract(self):
        original = self.backend.run
        criteria = ['Tenant-safe lookup', 'Matching documents are returned.',
                    'Returned documents are independent copies.']
        prompts = []
        def run(role, prompt, *args, **kwargs):
            prompts.append((role, prompt))
            if role in ('test_planner', 'tester', 'reviewer'):
                self.assertIn('\n'.join(f'C{i}: {text}' for i, text in enumerate(criteria, 1)), prompt)
                self.assertIn('criterion_id', prompt)
            value = original(role, prompt, *args, **kwargs)
            if role == 'planner':
                value['criteria'] = criteria
            elif role in ('test_planner', 'tester', 'reviewer'):
                field = 'criteria' if role == 'reviewer' else 'coverage'
                template = value[field][0]
                value[field] = [{**template, 'criterion_id': f'C{i}'} for i in range(1, 4)]
                if role == 'tester':
                    value['case_refs'] = [{**value['case_refs'][0], 'criterion_id': f'C{i}'}
                                          for i in range(1, 4)]
            return value
        self.backend.run = run
        result = self.run_ticket()
        self.assertEqual(result['status'], 'awaiting_approval', result)
        directory = self.f.state/'runs'/result['id']
        records = [result['test_plan']['coverage'], result['test_report']['coverage'],
                   result['test_report']['case_refs'], result['review']['criteria'],
                   read(directory/'test-plan.json')['coverage'],
                   read(directory/'attempt-1/test-report.json')['coverage'],
                   read(directory/'attempt-1/test-report.json')['case_refs'],
                   read(directory/'final-plan.json')['testing_plan']['coverage']]
        for entries in records:
            self.assertEqual([e['criterion_id'] for e in entries], ['C1', 'C2', 'C3'])
            self.assertEqual([e['criterion'] for e in entries], criteria)
        self.f.verify_release_contract(self.f.load_run(result['id']))
        for entries in records[:4]:
            entries[0]['criterion'] = 'Shortened'
            with self.assertRaisesRegex(FactoryError, 'text.*C1'):
                self.f.verify_release_contract(result)
            entries[0]['criterion'] = 'Tenant-safe lookup'
        review_entries = result['review']['criteria']
        review_entries[0], review_entries[1] = review_entries[1], review_entries[0]
        with self.assertRaisesRegex(FactoryError, 'Out-of-order criterion ID C2'):
            self.f.verify_release_contract(result)
        review_entries[0], review_entries[1] = review_entries[1], review_entries[0]
        (self.root/'api/README.md').write_text('Concurrent docs')
        self.commit(self.root/'api', 'Concurrent')
        merged = self.f.merge(result['id'], True)
        self.assertEqual(merged['status'], 'merged')
        for review in merged['combined_reviews'].values():
            self.assertEqual([e['criterion_id'] for e in review['criteria']], ['C1', 'C2', 'C3'])
            self.assertEqual([e['criterion'] for e in review['criteria']], criteria)
        self.assertEqual(sum(role == 'reviewer' for role, _ in prompts), 2)
        persisted = read(directory/'run.json')
        self.assertEqual(persisted['combined_reviews'], merged['combined_reviews'])

    def test_combined_review_bad_ids_block_merge_without_moving_target(self):
        original = self.backend.run
        combined_ids = None
        def run(role, prompt, *args, **kwargs):
            value = original(role, prompt, *args, **kwargs)
            if role == 'planner':
                value['criteria'] = ['Tenant isolation.', 'Matching lookup.', 'Independent copies.']
            elif role in ('test_planner', 'tester', 'reviewer'):
                ids = combined_ids if role == 'reviewer' and 'Combined diffs:' in prompt else ['C1', 'C2', 'C3']
                field = 'criteria' if role == 'reviewer' else 'coverage'
                value[field] = [{**value[field][0], 'criterion_id': cid} for cid in ids]
                if role == 'tester':
                    value['case_refs'] = [{**value['case_refs'][0], 'criterion_id': cid}
                                          for cid in ['C1', 'C2', 'C3']]
            return value
        self.backend.run = run
        for ids, message in [(['C1', 'C2', 'C9'], 'Unknown criterion ID.*C9'),
                             (['C1', 'C2'], 'Missing criterion ID C3'),
                             (['C1', 'C1', 'C3'], 'Duplicate criterion ID C1'),
                             (['C2', 'C1', 'C3'], 'Out-of-order criterion ID C2')]:
            with self.subTest(ids=ids):
                result = self.run_ticket()
                self.assertEqual(result['status'], 'awaiting_approval', result)
                (self.root/'api/README.md').write_text(str(ids))
                self.commit(self.root/'api', 'Concurrent docs')
                head = git(self.root/'api', 'rev-parse', 'HEAD')
                combined_ids = ids
                with self.assertRaisesRegex(FactoryError, message):
                    self.f.merge(result['id'], True)
                self.assertEqual(git(self.root/'api', 'rev-parse', 'HEAD'), head)

    def test_legacy_run_and_cached_combined_review_still_load_and_merge(self):
        original = self.backend.run
        def run(role, *args, **kwargs):
            value = original(role, *args, **kwargs)
            if role == 'reviewer':
                value['actionable_findings'] = ['Consider extra examples']
            if role == 'approver':
                value['note_dispositions'] = [{'note': 'Consider extra examples',
                    'disposition': 'accepted_risk', 'reason': 'Optional examples', 'evidence': 'Behavior verified'}]
            return value
        self.backend.run = run
        result = self.run_ticket()
        self.assertEqual(result['status'], 'awaiting_approval', result)
        directory = self.f.state/'runs'/result['id']
        (self.root/'api/README.md').write_text('Concurrent docs')
        self.commit(self.root/'api', 'Concurrent')
        with self.assertRaisesRegex(FactoryError, 'Inspect combined review-note dispositions'):
            self.f.merge(result['id'], True)
        def legacy(value):
            if isinstance(value, dict):
                value.pop('criterion_id', None)
                for item in value.values(): legacy(item)
            elif isinstance(value, list):
                for item in value: legacy(item)
        result = self.f.load_run(result['id'])
        legacy(result)
        self.f.save(result)
        for path in directory.glob('combined-dispositions-*.json'):
            cached = read(path); legacy(cached); write(path, cached)
        loaded = self.f.load_run(result['id'])
        self.assertNotIn('criterion_id', loaded['review']['criteria'][0])
        self.assertIn('Tenant-safe lookup', (directory/'report.md').read_text())
        self.f.verify_release_contract(loaded)
        self.assertEqual(loaded['verification_version'], 4)
        for entries in [loaded['test_plan']['coverage'], loaded['test_report']['coverage'],
                        loaded['test_report']['case_refs'], loaded['review']['criteria']]:
            entries[0]['criterion'] = 'Shortened'
            with self.assertRaises(FactoryError):
                self.f.verify_release_contract(loaded)
            entries[0]['criterion'] = 'Tenant-safe lookup'
        reviews = self.backend.calls.count('reviewer')
        self.assertEqual(self.f.merge(result['id'], True)['status'], 'merged')
        self.assertEqual(self.backend.calls.count('reviewer'), reviews)


if __name__ == '__main__': unittest.main()
