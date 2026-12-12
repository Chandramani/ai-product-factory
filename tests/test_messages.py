import subprocess
import ast
import inspect
import sys
import tempfile
import unittest
from unittest.mock import patch

import factory.messages as messages
from factory.messages import commit_message, pr_body, subject


class MessageTests(unittest.TestCase):
    def test_subject_extraction(self):
        for ticket in ('## Add X', '###### Add X', 'factory: Add X', '\n\n# FACTORY: Add   X\nDetails'):
            self.assertEqual(subject(ticket), 'Add X')
        self.assertEqual(subject(''), 'Update project')
        self.assertEqual(subject('\n \n'), 'Update project')
        self.assertEqual(subject('## factory:'), 'Update project')
        self.assertEqual(subject('##'), 'Update project')
        self.assertEqual(subject('factory:'), 'Update project')
        self.assertEqual(subject('a' * 67 + ' word'), 'a' * 67 + ' word')
        self.assertEqual(subject('a' * 100), 'a' * 72)
        self.assertEqual(subject('Implement ' + 'word ' * 30), 'Implement ' + 'word ' * 11 + 'word')
        self.assertLessEqual(len(subject('word ' * 30)), 72)

    def test_commit_message_and_git_trailers(self):
        summary = '# Preserve heading\n\n' + 'A wrapped summary with details. ' * 10
        message = commit_message('# factory: Add X', summary, 'run1', 1, 'claude', 'codex')
        self.assertTrue(message.startswith('Add X\n\n# Preserve heading\n\n'))
        self.assertTrue(all(len(line) <= 72 for line in message.splitlines()))
        trailers = subprocess.run(['git', 'interpret-trailers', '--parse'], input=message,
                                  text=True, capture_output=True, check=True).stdout
        self.assertEqual(trailers, 'Factory-Run: run1\nFactory-Attempt: 1\nFactory-Builder: claude\nFactory-Reviewer: codex\n')
        self.assertEqual(message.splitlines()[0], commit_message('# factory: Add X', '', 'run1', 2, 'claude', 'codex').splitlines()[0])
        self.assertEqual(commit_message('Add X', '', 'run1', 1, 'claude', 'codex'), 'Add X\n\n' + trailers)
        self.assertEqual(commit_message('Add X', ' \n\n ', 'run1', 1, 'claude', 'codex'), 'Add X\n\n' + trailers)

    def body(self, **kwargs):
        run = {'id': 'run1', 'attempt': 2, 'review': {'criteria': [
            {'criterion_id': 'C1', 'met': True, 'evidence': 'Inspected behavior\nExtra detail'},
            {'criterion_id': 'C2', 'met': False, 'evidence': 'x' * 300}]},
            'checks': [
                {'repo': 'api', 'kind': 'checks', 'exit_code': 0, 'seconds': 1.25, 'command': ['/tmp/private/python'], 'log': '/tmp/private/log'},
                {'repo': 'api', 'kind': 'evals', 'exit_code': 1, 'seconds': 0.5},
                {'repo': 'other', 'kind': 'checks', 'exit_code': 1, 'seconds': 999}],
            'inspection_checks': [{'repo': 'api', 'exit_code': 0}],
            'test_report': {'decision': 'existing_coverage_sufficient', 'native_test_evidence': [
                {'repo': 'api', 'candidate': {'cases': [{'file': 'tests/test_x.py', 'test_id': 'X.test_a'}]}}]}}
        options = dict(ticket='Add X', plan={'summary': 'Summary', 'criteria': ['First', 'Second']},
                       run=run, repo='api', repo_config={'checks': [['{python}', '-m', 'unittest']], 'evals': [['python', 'eval.py']]},
                       base='main', default_branch=None, has_ci=False, builder='claude', reviewer='codex')
        options.update(kwargs)
        return pr_body(**options)

    def test_sections_verdicts_checks_and_footer(self):
        body = self.body(base='feature/x')
        headings = ['## What changes', '## Acceptance criteria', '## How it was verified',
                    '## Needs human attention', '## Stacked PR', '## No CI', '<details>', 'Run: run1']
        indices = [body.index(h) for h in headings]
        self.assertEqual(indices, sorted(indices))
        for expected in ['First — met: Inspected behavior', 'Second — not-met:',
                         'pass, 1.25 seconds', 'fail, 0.5 seconds', '{python}',
                         'Independent inspection: pass', 'existing_coverage_sufficient',
                         '1 executed test cases', 'Attempt: 2', 'Builder: claude', 'Reviewer: codex',
                         'Evidence stays local', 'This draft does not authorise merging or deployment']:
            self.assertIn(expected, body)
        self.assertNotIn('Extra detail', body)
        self.assertNotIn('x' * 241, body)
        self.assertNotIn('999', body)
        self.assertIn('## Needs human attention\n\nNone\n', body)

    def test_conditional_notices(self):
        self.assertNotIn('Stacked on', self.body())
        self.assertNotIn('Stacked on', self.body(base='master'))
        self.assertIn('Stacked on `feature/x`', self.body(base='feature/x'))
        self.assertIn('Stacked on `main`', self.body(default_branch='develop'))
        self.assertNotIn('Stacked on', self.body(default_branch='develop', base='develop'))
        self.assertIn('This repository has no CI:', self.body())
        self.assertNotIn('## No CI', self.body(has_ci=True))

    def test_tester_count_deduplicates_repository_cases(self):
        case = {'file': 'tests/test_x.py', 'test_id': 'X.test_a'}
        second = {'file': 'tests/test_x.py', 'test_id': 'X.test_b'}
        third = {'file': 'tests/test_y.py', 'test_id': 'Y.test_a'}
        non_candidate = {'file': 'tests/test_old.py', 'test_id': 'Old.test_baseline'}
        report = {'decision': 'tests_added', 'native_test_evidence': [
            {'repo': 'api', 'candidate': {'cases': [case, case, second]},
             'baseline': {'cases': [non_candidate]},
             'inspection': {'cases': [non_candidate]}},
            {'repo': 'api', 'candidate': {'cases': [case, third]}},
            {'repo': 'other', 'candidate': {'cases': [non_candidate]}}]}
        self.assertIn('tests_added; 3 executed test cases', self.body(run={'id': 'run1', 'test_report': report}))
        report = {'decision': 'documentation_only'}
        body = self.body(run={'id': 'run1', 'test_report': report})
        self.assertIn('documentation_only; 0 executed test cases', body)
        self.assertIn('Independent inspection: fail', body)

    def test_attention_deduplicates_and_redacts_paths(self):
        run = {'id': 'run1', 'policy_escalations': ['api: protected path tests/test_x.py', 'api: size flag'],
               'risks': ['api: size flag', 'Remaining risk /tmp/private/evidence.json',
                         'Actionable review disposition requires acknowledgement: Later'],
               'note_dispositions': [{'disposition': 'follow_up', 'note': 'Later', 'reason': 'Add coverage'},
                                     {'disposition': 'accepted_risk', 'note': 'Accepted', 'reason': 'Bounded'}],
               'review': {'criteria': [{'criterion_id': 'C1', 'met': True, 'evidence': '/tmp/private/log.txt'}]}}
        body = self.body(run=run, ticket='Add X\n/tmp/private/state/transcript.txt\nfile:///unknown/private/log.txt\n~/private/log.txt\n</details>',
                         plan={'summary': 'Inspect /home/user/work/file', 'criteria': ['First']}, local_roots=['/tmp/private'])
        self.assertEqual(body.count('api: size flag'), 1)
        for text in ['protected path', 'follow_up: Later', 'accepted_risk: Accepted', 'Remaining risk']:
            self.assertIn(text, body)
        self.assertNotIn('Actionable review disposition', body)
        self.assertNotIn('/tmp/private', body)
        self.assertNotIn('/home/user', body)
        self.assertNotIn('/unknown/private', body)
        self.assertNotIn('~/private', body)
        self.assertEqual(body.count('</details>'), 1)
        self.assertIn('&lt;&#47;details&gt;', body)

    def test_missing_criterion_review_still_lists_criterion(self):
        body = self.body(plan={'summary': 'Summary', 'criteria': ['First', 'Second', 'Unreviewed']})
        self.assertIn('Unreviewed — not-met: No evidence recorded', body)

    def test_multiple_checks_use_templates_in_per_kind_order(self):
        run = {'id': 'run1', 'checks': [
            {'repo': 'api', 'kind': 'checks', 'exit_code': 0, 'seconds': 1, 'command': ['/private/local/one']},
            {'repo': 'web', 'kind': 'checks', 'exit_code': 0, 'seconds': 999},
            {'repo': 'api', 'kind': 'evals', 'exit_code': 0, 'seconds': 3},
            {'repo': 'api', 'kind': 'checks', 'exit_code': 1, 'seconds': 2}]}
        body = self.body(run=run, repo_config={'checks': [['first'], ['second']], 'evals': [['evaluate']]})
        for expected in ('`first` — pass, 1 seconds', '`second` — fail, 2 seconds',
                         '`evaluate` — pass, 3 seconds'):
            self.assertIn(expected, body)
        self.assertNotIn('999', body)
        self.assertNotIn('/private/local', body)

    def test_attention_deduplicates_risk_already_accepted(self):
        body = self.body(run={'id': 'run1', 'risks': ['Bounded compatibility risk'],
                              'note_dispositions': [
                                  {'disposition': 'accepted_risk', 'note': 'Bounded compatibility risk', 'reason': 'Operator accepted'},
                                  {'disposition': 'resolved', 'note': 'Resolved issue', 'reason': 'Fixed'}]})
        self.assertEqual(body.count('Bounded compatibility risk'), 1)
        self.assertNotIn('Resolved issue', body)

    def test_known_local_paths_scrubbed_but_api_route_preserved(self):
        with tempfile.TemporaryDirectory() as root:
            paths = [root + suffix for suffix in ('/state/run.json', '/worktree/app.py',
                                                 '/runtime/check.log', '/evidence/native.json')]
            body = self.body(ticket='Add route /api/v1\n' + '\n'.join(paths),
                             run={'id': 'run1', 'risks': paths,
                                  'review': {'criteria': [{'criterion_id': 'C1', 'met': True, 'evidence': paths[0]}]}},
                             local_roots=[root])
            self.assertNotIn(root, body)
            for path in paths:
                self.assertNotIn(path, body)
            self.assertIn('/api/v1', body)

    def test_builders_use_only_pure_standard_library_dependencies(self):
        tree = ast.parse(inspect.getsource(messages))
        imports = {alias.name.split('.')[0] for node in ast.walk(tree)
                   if isinstance(node, ast.Import) for alias in node.names}
        imports.update(node.module.split('.')[0] for node in ast.walk(tree)
                       if isinstance(node, ast.ImportFrom) and node.module)
        self.assertLessEqual(imports, sys.stdlib_module_names)
        self.assertTrue(imports.isdisjoint({'subprocess', 'socket', 'urllib', 'http', 'os'}))
        with patch('subprocess.run', side_effect=AssertionError('Unexpected process call')):
            self.assertTrue(self.body())
            self.assertTrue(commit_message('Add X', 'Summary', 'run1', 1, 'claude', 'codex'))
