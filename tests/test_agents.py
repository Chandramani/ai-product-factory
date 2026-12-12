import json
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from factory.agents import CLIBackend, FactoryError, PLAN, process, validate

PLAN_VALUE = {'summary':'Small change','change_summary':'Users can see the change. It makes work easier.','criteria':['Works'],'risks':[],'needs_clarification':False}

class AdapterTests(unittest.TestCase):
    def test_plan_requires_nonblank_change_summary(self):
        validate(PLAN_VALUE, PLAN)
        self.assertIn('summary', PLAN['required'])
        self.assertIn('change_summary', PLAN['required'])
        without_specification = dict(PLAN_VALUE)
        del without_specification['summary']
        with self.assertRaises(ValueError):
            validate(without_specification, PLAN)
        for value in (None, '', '   '):
            with self.subTest(value=value):
                plan = dict(PLAN_VALUE)
                if value is None:
                    del plan['change_summary']
                else:
                    plan['change_summary'] = value
                with self.assertRaises(ValueError):
                    validate(plan, PLAN)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name)
    def test_codex_schema_and_read_only_flags(self):
        def fake(argv, cwd, timeout, stdin):
            self.assertIn('read-only', argv)
            self.assertIn('--skip-git-repo-check', argv)
            self.assertIn('--output-schema', argv)
            self.assertNotIn('--dangerously-bypass-approvals-and-sandbox', argv)
            Path(argv[argv.index('--output-last-message')+1]).write_text(json.dumps(PLAN_VALUE))
            return 0, 'events', ''
        with patch('factory.agents.process', side_effect=fake):
            value = CLIBackend('codex').run('planner','Plan',self.path,self.path/'logs',PLAN)
        self.assertEqual(value, PLAN_VALUE)
    def test_claude_no_shell_and_separate_structured_output(self):
        def fake(argv, cwd, timeout, stdin):
            self.assertEqual(argv[argv.index('--permission-mode')+1], 'dontAsk')
            self.assertNotIn('Bash', argv[argv.index('--tools')+1])
            self.assertNotIn('Edit', argv[argv.index('--tools')+1])
            return 0, json.dumps({'structured_output':PLAN_VALUE}), ''
        with patch('factory.agents.process', side_effect=fake):
            self.assertEqual(CLIBackend('claude').run('planner','Plan',self.path,self.path/'logs',PLAN), PLAN_VALUE)
    def test_cli_error_is_not_a_successful_answer(self):
        with patch('factory.agents.process', return_value=(0,json.dumps({'is_error':True,'result':'failure'}),'diagnostic')):
            with self.assertRaises(FactoryError):
                CLIBackend('claude').run('builder','Build',self.path,self.path/'logs')
        self.assertEqual((self.path/'logs/builder.stderr.txt').read_text(), 'diagnostic')
    def test_controller_stop_terminates_only_its_active_children(self):
        import factory.agents as agents
        result=[]
        worker=threading.Thread(target=lambda:result.append(process([sys.executable,'-c','import time; time.sleep(10)'],self.path,timeout=15)))
        worker.start()
        try:
            deadline=time.monotonic()+2
            while time.monotonic()<deadline:
                with agents._process_lock:
                    if agents._processes: break
                time.sleep(0.01)
            agents.stop_processes()
            worker.join(timeout=3)
            self.assertFalse(worker.is_alive())
            self.assertNotEqual(result[0][0],0)
        finally:
            agents._cancelled.clear()

    def test_criterion_id_schemas_require_ids_and_enforce_pattern(self):
        from factory.agents import REVIEW, validate
        from factory.verification import COVERAGE, TEST_REPORT
        schemas = [COVERAGE['items'], TEST_REPORT['properties']['case_refs']['items'],
                   REVIEW['properties']['criteria']['items']]
        for schema in schemas:
            self.assertNotIn('criterion', schema['properties'])
            self.assertIn('criterion_id', schema['required'])
            self.assertEqual(schema['properties']['criterion_id']['pattern'], '^C[1-9][0-9]*$')
            for cid in ['C1', 'C13', 'C100']:
                validate(cid, schema['properties']['criterion_id'])
            for cid in ['C0', 'C01', 'c1', '1', 'C1 ', 'C1x', 'C1\\n', 'C1\n']:
                with self.subTest(cid=cid), self.assertRaisesRegex(ValueError, 'Invalid criterion ID'):
                    validate(cid, schema['properties']['criterion_id'])
        with self.assertRaises(ValueError):
            validate([{'criterion': 'Shortened', 'cases': ['Case']}], COVERAGE)
        validate([{'criterion_id': 'C1', 'cases': ['Case']}], COVERAGE)
        review = {'verdict': 'PASS', 'criteria': [
            {'criterion_id': 'C1', 'met': True, 'evidence': 'Inspected behavior'}],
            'blocking_findings': [], 'actionable_findings': [], 'information': [], 'rework_checks': []}
        validate(review, REVIEW)
        review['criteria'][0] = {'criterion': 'Shortened', 'met': True, 'evidence': 'Inspected behavior'}
        with self.assertRaises(ValueError):
            validate(review, REVIEW)
        with self.assertRaisesRegex(ValueError, 'Missing criterion ID C1'):
            validate([], COVERAGE)

    def test_timeout_stops_process(self):
        with self.assertRaisesRegex(FactoryError, 'exceeded'):
            process([sys.executable,'-c','import time; time.sleep(10)'],self.path,timeout=0.05)

if __name__ == '__main__': unittest.main()
