"""Reuse that saves time without sharing any role's reasoning: repo maps, cached baselines,
builder session resume, and the parallel test runner."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import test_factory
from factory.agents import CLIBackend, FactoryError
from factory.core import Factory, ROOT, git, read, write
from factory.speed import BaselineCache, baseline_key, cached_repo_map, repo_map


class RepoMapTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / 'repo'
        (self.root / 'pkg').mkdir(parents=True)
        (self.root / 'AGENTS.md').write_text('Run the tests before finishing.\n')
        (self.root / 'pkg' / 'core.py').write_text('"""Core lookups."""\n\ndef find():\n    pass\n\nclass Store:\n    pass\n')
        (self.root / 'pkg' / 'web.ts').write_text('// Routes for the app.\nexport function route() {}\n')
        self.files = ['AGENTS.md', 'pkg/core.py', 'pkg/web.ts']
        self.profile = {'setup': [], 'checks': [['{python}', '-m', 'unittest']], 'evals': []}

    def test_map_lists_commands_instructions_files_and_definitions(self):
        text = repo_map('api', self.root, 'a' * 40, self.profile, self.files)
        self.assertTrue(text.startswith('# Repository map: api at aaaaaaaaaaaa'))
        self.assertIn('- checks: `{python} -m unittest`', text)
        self.assertIn('Run the tests before finishing.', text)
        self.assertIn('- pkg/core.py — Core lookups. [find, Store]', text)
        self.assertIn('- pkg/web.ts — Routes for the app. [route]', text)
        self.assertEqual(text, repo_map('api', self.root, 'a' * 40, self.profile, self.files))  # deterministic

    def test_map_is_capped_with_a_note(self):
        files = self.files + [f'docs/page-{i:04}.md' for i in range(2000)]
        text = repo_map('api', self.root, 'a' * 40, self.profile, files, limit=3000)
        self.assertLessEqual(len(text), 3000)
        self.assertRegex(text, r'\(\d+ more lines left out to stay within 3000 characters\.\)')

    def test_map_is_cached_per_commit_and_profile(self):
        state = Path(self.temp.name) / 'state'
        first, hit = cached_repo_map(state, 'api', self.root, 'a' * 40, self.profile, self.files)
        self.assertFalse(hit)
        (self.root / 'pkg' / 'core.py').write_text('def changed():\n    pass\n')
        again, hit = cached_repo_map(state, 'api', self.root, 'a' * 40, self.profile, self.files)
        self.assertTrue(hit)
        self.assertEqual(again, first)  # same commit: the stored map is reused
        other, hit = cached_repo_map(state, 'api', self.root, 'b' * 40, self.profile, self.files)
        self.assertFalse(hit)
        self.assertIn('[changed]', other)  # a new commit builds a new map


class BaselineCacheTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.state = Path(self.temp.name)
        self.passing = [{'repo': 'api', 'kind': 'checks', 'command': ['x'], 'exit_code': 0, 'seconds': 1.0}]

    def test_passing_baseline_is_reused_within_the_window_only(self):
        cache = BaselineCache(self.state, 24)
        cache.store('k', 'run1', self.passing, now=1000)
        self.assertEqual(cache.lookup('k', now=1000 + 3600)['run'], 'run1')
        self.assertIsNone(cache.lookup('k', now=1000 + 25 * 3600))
        self.assertIsNone(cache.lookup('other', now=1000))

    def test_failures_are_never_cached_and_zero_hours_disables(self):
        cache = BaselineCache(self.state, 24)
        cache.store('k', 'run1', [{**self.passing[0], 'exit_code': 1}], now=1000)
        self.assertIsNone(cache.lookup('k', now=1000))
        off = BaselineCache(self.state, 0)
        off.store('k', 'run1', self.passing, now=1000)
        self.assertIsNone(off.lookup('k', now=1000))

    def test_key_depends_on_commit_commands_and_settings(self):
        profile, config = {'checks': [['a']], 'setup': []}, {'max_attempts': 2, 'providers': {}}
        key = baseline_key('api', 'c1', profile, config)
        self.assertEqual(key, baseline_key('api', 'c1', profile, {**config, 'providers': {'builder': 'codex'}}))
        self.assertNotEqual(key, baseline_key('api', 'c2', profile, config))
        self.assertNotEqual(key, baseline_key('api', 'c1', {**profile, 'checks': [['b']]}, config))
        self.assertNotEqual(key, baseline_key('api', 'c1', profile, {**config, 'check_timeout': 5}))


class FactoryReuseTests(unittest.TestCase):
    setUp = test_factory.FactoryTests.setUp
    add_repo = test_factory.FactoryTests.add_repo
    commit = test_factory.FactoryTests.commit

    def prompts(self):
        seen, original = {}, self.backend.run

        def run(role, prompt, *args, **kwargs):
            seen.setdefault(role, prompt)
            return original(role, prompt, *args, **kwargs)
        self.backend.run = run
        return seen

    def test_second_run_on_the_same_commit_reuses_the_baseline(self):
        first = self.f.run('Implement tenant-safe lookup', ['api'])
        self.assertNotIn('baseline_reused', first)
        second = self.f.run('Implement tenant-safe lookup', ['api'])
        self.assertEqual(second['baseline_reused'], {'api': first['id']})
        baseline = read(self.f.state / 'runs' / second['id'] / 'baseline.json')
        self.assertTrue(baseline and all(c['reused_from'] == first['id'] for c in baseline))
        self.assertIn('## Baseline', (self.f.state / 'runs' / second['id'] / 'report.md').read_text())

    def test_new_commit_or_disabled_cache_runs_the_baseline(self):
        self.f.run('Implement tenant-safe lookup', ['api'])
        (self.root / 'api' / 'NOTES.md').write_text('New commit\n')
        self.commit(self.root / 'api', 'Notes')
        self.assertNotIn('baseline_reused', self.f.run('Implement tenant-safe lookup', ['api']))
        cfg = self.f.config(); cfg['baseline_cache_hours'] = 0; write(self.f.config_path, cfg)
        self.assertNotIn('baseline_reused', self.f.run('Implement tenant-safe lookup', ['api']))

    def test_every_role_prompt_starts_with_the_same_repo_map(self):
        seen = self.prompts()
        self.f.run('Implement tenant-safe lookup', ['api'])
        maps = {role: prompt.split('Workspace contains repositories')[0] for role, prompt in seen.items()
                if role in ('planner', 'test_planner', 'builder', 'tester', 'reviewer')}
        self.assertEqual(len(maps), 5)
        self.assertEqual(len(set(maps.values())), 1)
        self.assertTrue(next(iter(maps.values())).startswith('# Repository map: api at '))

    def test_repo_map_can_be_turned_off(self):
        cfg = self.f.config(); cfg['repo_map_chars'] = 0; write(self.f.config_path, cfg)
        seen = self.prompts()
        self.f.run('Implement tenant-safe lookup', ['api'])
        self.assertTrue(seen['planner'].startswith('Workspace contains repositories'))


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name)

    def argv_for(self, name, role, keep=False, resume=None, out=None):
        captured = []

        def fake(argv, cwd, timeout, stdin):
            captured.append(argv)
            if name == 'codex':
                result = Path(argv[argv.index('--output-last-message') + 1])
                result.write_text('Built')
                return 0, json.dumps({'type': 'thread.started', 'thread_id': 'T1'}) + '\n', ''
            return 0, out or json.dumps({'result': 'Built', 'session_id': 'S1'}), ''
        backend = CLIBackend(name)
        backend.keep_session, backend.resume_session = keep, resume
        with patch('factory.agents.process', side_effect=fake):
            backend.run(role, 'Build', self.path, self.path / 'logs')
        return captured[0], backend

    def test_other_roles_never_keep_a_session(self):
        for name in ('codex', 'claude'):
            argv, backend = self.argv_for(name, 'reviewer')
            self.assertIn('--ephemeral' if name == 'codex' else '--no-session-persistence', argv)
            self.assertIsNone(backend.session_id)

    def test_builder_keeps_and_records_its_session_when_enabled(self):
        argv, backend = self.argv_for('codex', 'builder', keep=True)
        self.assertNotIn('--ephemeral', argv)
        self.assertEqual(backend.session_id, 'T1')
        argv, backend = self.argv_for('claude', 'builder', keep=True)
        self.assertNotIn('--no-session-persistence', argv)
        self.assertEqual(backend.session_id, 'S1')

    def test_resume_pins_the_codex_sandbox_and_uses_claude_resume(self):
        argv, _ = self.argv_for('codex', 'builder', keep=True, resume='T1')
        self.assertEqual(argv[:4], ['codex', 'exec', 'resume', 'T1'])
        self.assertIn('sandbox_mode="workspace-write"', argv)
        argv, _ = self.argv_for('claude', 'builder', keep=True, resume='S1')
        self.assertEqual(argv[argv.index('--resume') + 1], 'S1')
        self.assertNotIn('--no-session-persistence', argv)
        metrics = json.loads((self.path / 'logs' / 'builder.metrics.json').read_text())
        self.assertEqual(metrics['session'], 'resumed')


class FactoryResumeTests(unittest.TestCase):
    setUp = test_factory.FactoryTests.setUp
    add_repo = test_factory.FactoryTests.add_repo
    commit = test_factory.FactoryTests.commit

    def fake_backend(self, fail_resume=False):
        calls = []

        class Fake(CLIBackend):
            def run(self, role, prompt, cwd, artifacts, schema=None):
                calls.append((role, self.keep_session, self.resume_session))
                if self.resume_session and fail_resume:
                    raise FactoryError('session gone')
                self.session_id = 'S-new' if self.keep_session else None
                return 'Built'
        self.f.backend_factory = lambda provider, timeout: Fake(provider, timeout)
        return calls

    def call(self, role, resume=None, **settings):
        cfg = {**self.f.config(), **settings}
        workspace = self.root / 'ws'
        workspace.mkdir(exist_ok=True)
        return self.f.agent(cfg, role, 'Build', workspace, self.root / 'artifacts' / role, resume=resume)

    def test_only_the_builder_resumes_and_only_when_enabled(self):
        calls = self.fake_backend()
        self.call('builder', resume='S-old')
        self.call('builder', resume='S-old', resume_builder=True)
        self.call('tester', resume='S-old', resume_builder=True)
        self.assertEqual(calls, [('builder', False, None), ('builder', True, 'S-old'), ('tester', False, None)])
        self.assertIsNone(self.f.last_session)  # the tester kept nothing

    def test_failed_resume_falls_back_to_a_fresh_builder(self):
        calls = self.fake_backend(fail_resume=True)
        self.assertEqual(self.call('builder', resume='S-old', resume_builder=True), 'Built')
        self.assertEqual(calls, [('builder', True, 'S-old'), ('builder', True, None)])
        self.assertEqual(self.f.last_session, 'S-new')


class ParallelRunnerTests(unittest.TestCase):
    def test_runner_finds_the_same_tests_as_unittest_discover(self):
        sys.path.insert(0, str(ROOT / 'scripts'))
        try:
            import run_tests
        finally:
            sys.path.remove(str(ROOT / 'scripts'))
        groups = run_tests.discover()
        found = {test_id for ids in groups.values() for test_id in ids}
        suite = unittest.TestLoader().discover(str(ROOT / 'tests'), top_level_dir=str(ROOT / 'tests'))
        expected = {t.id() for t in run_tests._flatten(suite)}
        self.assertEqual(found, expected)
        self.assertTrue(all(i.rsplit('.', 1)[0] == g for g, ids in groups.items() for i in ids))


class ConcurrentCacheTests(unittest.TestCase):
    def test_concurrent_workers_store_every_baseline(self):
        import threading
        with tempfile.TemporaryDirectory() as state:
            passing = [{'repo': 'api', 'kind': 'checks', 'command': ['x'], 'exit_code': 0, 'seconds': 1.0}]
            cache = BaselineCache(Path(state), 24)
            workers = [threading.Thread(target=cache.store, args=(f'k{i}', f'run{i}', passing))
                       for i in range(16)]
            for worker in workers:
                worker.start()
            for worker in workers:
                worker.join()
            self.assertEqual({cache.lookup(f'k{i}')['run'] for i in range(16)}, {f'run{i}' for i in range(16)})
            self.assertEqual([p.name for p in Path(state).glob('*.tmp')], [])

    def test_a_cache_that_cannot_be_written_does_not_fail_the_run(self):
        with tempfile.TemporaryDirectory() as state:
            blocker = Path(state) / 'file'
            blocker.write_text('not a directory')
            passing = [{'repo': 'api', 'kind': 'checks', 'command': ['x'], 'exit_code': 0, 'seconds': 1.0}]
            BaselineCache(blocker, 24).store('k', 'run1', passing)  # state path is a file: no error
