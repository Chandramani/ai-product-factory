"""Deterministic evidence contracts around independent native test and review sessions."""
import fnmatch
import hashlib
from pathlib import Path

from .errors import FactoryError

TEXT = {'type': 'string', 'minLength': 1}
COVERAGE = {'type': 'array', 'minItems': 1, 'items': {
    'type': 'object', 'additionalProperties': False,
    'properties': {'criterion': TEXT, 'cases': {'type': 'array', 'minItems': 1, 'items': TEXT}},
    'required': ['criterion', 'cases'],
}}
TEST_PLAN = {'type': 'object', 'additionalProperties': False,
             'properties': {'tests_required': {'type': 'boolean'}, 'reason': TEXT, 'coverage': COVERAGE},
             'required': ['tests_required', 'reason', 'coverage']}
TEST_REPORT = {'type': 'object', 'additionalProperties': False,
               'properties': {'test_files': {'type': 'array', 'items': TEXT}, 'coverage': COVERAGE},
               'required': ['test_files', 'coverage']}
DISPOSITIONS = {'type': 'array', 'items': {
    'type': 'object', 'additionalProperties': False,
    'properties': {'note': TEXT, 'disposition': {'type': 'string', 'enum': ['accepted_risk', 'follow_up', 'rework']},
                   'reason': TEXT, 'evidence': TEXT},
    'required': ['note', 'disposition', 'reason', 'evidence'],
}}
DEFAULT_TEST_PATHS = ['tests/*', '**/tests/*', 'test/*', '**/test/*', '**/*.test.*', '**/*.spec.*']


def validate_coverage(coverage, plan):
    if [c['criterion'] for c in coverage] != plan['criteria']:
        raise FactoryError('Independent test coverage must address every plan criterion exactly once in order')


def test_path(name, profile):
    # Instructions and policy files are never writable by a test-only station.
    path = Path(name)
    if path.name in ('AGENTS.md', 'CLAUDE.md') or any(p.startswith('.') for p in path.parts):
        return False
    return any(fnmatch.fnmatch(name, pattern) for pattern in profile.get('test_paths', DEFAULT_TEST_PATHS))


def snapshot(paths):
    from .core import git
    files = {}
    for repo, root in paths.items():
        ordinary = git(root, 'ls-files', '--cached', '--others', '--exclude-standard', '-z').split('\0')
        generated = ('.venv/', 'node_modules/', '__pycache__/', '.pytest_cache/', '.ruff_cache/',
                     '.mypy_cache/', '.tox/', 'coverage/', 'dist/', 'build/')
        ignored = []
        for name in git(root, 'ls-files', '--others', '--ignored', '--exclude-standard', '--directory', '-z').split('\0'):
            if not name or any(part in generated for part in [name] + [p + '/' for p in Path(name).parts]) or name.endswith(('.pyc', '.pyo')) or name == '.coverage':
                continue
            path = root / name
            if path.is_dir() and not path.is_symlink():
                ignored.extend(p.relative_to(root).as_posix() for p in path.rglob('*') if p.is_file() or p.is_symlink())
            else:
                ignored.append(name)
        for name in set(ordinary + ignored):
            if not name:
                continue
            path = root / name
            if path.is_symlink():
                files[repo + '/' + name] = ('symlink', path.readlink().as_posix())
            elif path.is_file():
                files[repo + '/' + name] = (path.stat().st_mode & 0o777, hashlib.sha256(path.read_bytes()).hexdigest())
            else:
                files[repo + '/' + name] = None
    return files


def validate_test_changes(before, after, repos, report, paths, tests_required, first_attempt):
    changed = sorted(p for p in before.keys() | after.keys() if before.get(p) != after.get(p))
    for full in changed:
        repo, name = full.split('/', 1)
        if not test_path(name, repos[repo]):
            raise FactoryError('Independent tester changed a non-test path: ' + full)
        if full in before and after.get(full) is None:
            raise FactoryError('Independent tester deleted an existing file: ' + full)
        if after.get(full) and after[full][0] == 'symlink':
            raise FactoryError('Independent tester introduced a symlink: ' + full)
    if tests_required and first_attempt and not changed:
        raise FactoryError('Independent tester must add or extend tests in the target repository')
    if tests_required and not report['test_files']:
        raise FactoryError('Independent test report must identify actual test files')
    content_changes = [full for full in changed if after.get(full) and (full not in before or before[full][1] != after[full][1])]
    if tests_required and first_attempt and not set(report['test_files']).intersection(content_changes):
        raise FactoryError('Independent test report must identify an actually added or extended test file')
    for full in report['test_files']:
        parts = full.split('/', 1)
        if len(parts) != 2 or parts[0] not in repos:
            raise FactoryError('Test report paths must use REPO/relative/path')
        repo, name = parts
        path = paths[repo] / name
        if not test_path(name, repos[repo]) or not path.is_file() or path.is_symlink():
            raise FactoryError('Test report references a missing or forbidden test file')
    return changed


def note_dispositions(review, approval):
    decisions = approval['note_dispositions']
    if [d['note'] for d in decisions] != review['notes']:
        raise FactoryError('Every review note requires exactly one ordered disposition; none may be silently dropped')
    return decisions
