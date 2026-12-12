import subprocess
import ast
import inspect
import sys
import re
import tempfile
import unittest
from unittest.mock import patch

import factory.messages as messages
from factory.messages import change_text, commit_message, pr_body, subject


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
                    '## Needs human attention', '## Stacked PR', '## No CI', '<summary>Original ticket</summary>', 'Run: run1']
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

    def test_change_summary_and_legacy_fallback(self):
        plan = {'summary': 'Builder implementation notes. More details.',
                'change_summary': 'Reviews are easier to read. Operators see the reason for each change.',
                'criteria': []}
        body = self.body(plan=plan)
        self.assertIn('## What changes\n\n' + plan['change_summary'], body)
        self.assertNotIn(plan['summary'], body)
        message = commit_message('Add X', change_text(plan), 'run1', 1, 'claude', 'codex')
        self.assertEqual(' '.join(message.split('\n\n')[1].split()), plan['change_summary'])
        self.assertNotIn(plan['summary'], message)
        for summary, expected in [('First sentence. More details.', 'First sentence.'),
                                  ('Why? More.', 'Why?'), ('Done! More.', 'Done!'),
                                  ('Support v1.2 releases. More.', 'Support v1.2 releases.'),
                                  ('x' * 401, 'x' * 400), ('Short', 'Short')]:
            with self.subTest(summary=summary):
                legacy = {'summary': summary, 'criteria': []}
                self.assertEqual(change_text(legacy), expected)
                self.assertIn('## What changes\n\n' + expected + '\n', self.body(plan=legacy))
        self.assertEqual(change_text({'summary': 'Legacy. More.', 'change_summary': '  '}), 'Legacy.')

    def test_compact_criteria_and_disclosure(self):
        criteria = ['First sentence. ' + 'Extra detail ' * 50, 'z' * 200 + '. More.']
        run = {'id': 'run1', 'review': {'criteria': [
            {'criterion_id': 'C1', 'met': True, 'evidence': 'Only collapsed evidence'},
            {'criterion_id': 'C2', 'met': False, 'evidence': 'e' * 300}]}}
        body = self.body(plan={'summary': 'Summary', 'criteria': criteria}, run=run)
        visible = re.sub(r'<details>.*?</details>', '', body, flags=re.DOTALL)
        self.assertIn('1 of 2 met', visible)
        self.assertIn('- First sentence. — met\n', visible)
        self.assertNotIn('Only collapsed evidence', visible)
        self.assertIn('- ' + 'z' * 160 + ' — not-met: ' + 'e' * 160 + '\n', visible)
        self.assertNotIn('e' * 161, visible)
        self.assertIn('<summary>Full acceptance criteria and evidence</summary>', body)
        self.assertIn(criteria[0], body)
        self.assertIn('e' * 240, body)

    def test_disclosure_escapes_closing_tags_and_scrubs_evidence(self):
        body = self.body(run={'id': 'run1', 'review': {'criteria': [
            {'criterion_id': 'C1', 'met': True,
             'evidence': '</DETAILS > /tmp/private/evidence.txt /home/user/log /api/v1'}]}})
        self.assertEqual(body.count('</details>'), 2)
        self.assertIn('&lt;&#47;details&gt; [local]', body)
        self.assertNotIn('/tmp/private', body)
        self.assertNotIn('/home/user', body)
        self.assertIn('/api/v1', body)

    def test_representative_pr_visible_text_is_bounded(self):
        criteria = [('Criterion ' + str(i) + ' ' + 'user behavior ' * 20 + '. More detail. ' * 20)
                    for i in range(1, 14)]
        run = {'id': 'run1', 'review': {'criteria': [
            {'criterion_id': f'C{i}', 'met': i > 3, 'evidence': 'Evidence ' * 100}
            for i in range(1, 14)]},
            'checks': [{'repo': 'api', 'kind': 'checks', 'exit_code': 0, 'seconds': 1.25},
                       {'repo': 'api', 'kind': 'evals', 'exit_code': 0, 'seconds': 0.5}],
            'risks': ['Operators should review the updated wording.',
                      'Legacy plans use a shortened description.']}
        body = self.body(ticket='Original ticket ' * 1000,
                         plan={'summary': 'Builder notes ' * 100,
                               'change_summary': 'Reviews are concise. Operators can scan changes faster.',
                               'criteria': criteria}, run=run)
        visible = re.sub(r'<details>.*?</details>', '', body, flags=re.DOTALL)
        self.assertIn('10 of 13 met', visible)
        self.assertIn('— not-met: ' + ('Evidence ' * 100)[:160], visible)
        self.assertLess(len(visible), 4000)
        self.assertEqual(body.count('<details>'), 2)
        for verdict in run['review']['criteria']:
            verdict['met'] = True
        self.assertIn('13 of 13 met', self.body(
            plan={'summary': 'Summary', 'criteria': criteria}, run=run))

    def test_command_templates_quote_only_whitespace_arguments(self):
        command = ['{python}', '-m', 'unittest', 'discover', '-s', 'tests', '-v']
        body = self.body(repo_config={'checks': [command, ['tool', 'two  words', '--flag={value}']]})
        self.assertIn('`{python} -m unittest discover -s tests -v`', body)
        self.assertIn("`tool 'two  words' --flag={value}`", body)
        self.assertEqual(messages._display('{python} -m unittest'), '{python} -m unittest')

    def test_inspection_states_are_repository_specific(self):
        for checks, expected in [([], 'not applicable'),
                                 ([{'repo': 'other', 'exit_code': 1}], 'not applicable'),
                                 ([{'repo': 'api', 'exit_code': 0}] * 2, 'pass'),
                                 ([{'repo': 'api', 'exit_code': 0}, {'repo': 'api', 'exit_code': 1}], 'fail'),
                                 ([{'repo': 'api'}], 'fail')]:
            with self.subTest(checks=checks):
                self.assertIn('Independent inspection: ' + expected,
                              self.body(run={'id': 'run1', 'inspection_checks': checks}))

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
        self.assertIn('Independent inspection: not applicable', body)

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
        self.assertEqual(body.count('</details>'), 2)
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
