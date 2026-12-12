"""Deterministic evidence contracts around independent native test and review sessions."""
import fnmatch
import hashlib
import re
from pathlib import Path

from .errors import FactoryError

TEXT = {'type': 'string', 'minLength': 1}
CRITERION_ID = {'type': 'string', 'pattern': '^C[1-9][0-9]*$'}
COVERAGE = {'type': 'array', 'minItems': 1, 'items': {
    'type': 'object', 'additionalProperties': False,
    'properties': {'criterion_id': CRITERION_ID, 'cases': {'type': 'array', 'minItems': 1, 'items': TEXT}},
    'required': ['criterion_id', 'cases'],
}}
TEST_PLAN = {'type': 'object', 'additionalProperties': False,
             'properties': {'tests_required': {'type': 'boolean'}, 'reason': TEXT, 'coverage': COVERAGE},
             'required': ['tests_required', 'reason', 'coverage']}
TEST_REPORT = {'type': 'object', 'additionalProperties': False,
               'properties': {'test_files': {'type': 'array', 'items': TEXT}, 'coverage': COVERAGE,
                              'decision': {'type': 'string', 'enum': ['existing_coverage_sufficient', 'tests_added', 'documentation_only']},
                              'reason': TEXT,
                              'case_refs': {'type':'array', 'items': {'type':'object', 'additionalProperties':False,
                                  'properties': {'criterion_id':CRITERION_ID, 'repo':TEXT, 'file':TEXT, 'test_id':TEXT},
                                  'required':['criterion_id','repo','file','test_id']}},
                              'verification_commands': {'type': 'array', 'items': {
                                  'type': 'object', 'additionalProperties': False,
                                  'properties': {'repo': TEXT, 'check_index': {'type': 'integer', 'minimum': 0}},
                                  'required': ['repo', 'check_index']}}},
               'required': ['test_files', 'coverage', 'decision', 'reason', 'verification_commands', 'case_refs']}
DISPOSITIONS = {'type': 'array', 'items': {
    'type': 'object', 'additionalProperties': False,
    'properties': {'note': TEXT, 'disposition': {'type': 'string', 'enum': ['accepted_risk', 'follow_up', 'rework']},
                   'reason': TEXT, 'evidence': TEXT},
    'required': ['note', 'disposition', 'reason', 'evidence'],
}}
DEFAULT_TEST_PATHS = ['tests/*', '**/tests/*', 'test/*', '**/test/*', '**/*.test.*', '**/*.spec.*']


def criterion_ids(plan):
    return [f'C{i}' for i in range(1, len(plan['criteria']) + 1)]


def format_criteria(plan):
    return '\n'.join(f'{cid}: {text}' for cid, text in zip(criterion_ids(plan), plan['criteria']))


def legacy_criteria(entries):
    return bool(entries) and all('criterion' in e and 'criterion_id' not in e for e in entries)


def validate_criteria(entries, plan, *, ordered=True, allow_legacy=False, stored=False):
    """Validate IDs before enriching records; legacy text is accepted only on read."""
    ids = criterion_ids(plan)
    if allow_legacy and legacy_criteria(entries):
        actual = [e['criterion'] for e in entries]
        matches = actual == plan['criteria'] if ordered else set(actual) == set(plan['criteria'])
        if not matches:
            raise FactoryError('Legacy criterion text must match every plan criterion' +
                               (' exactly once in order' if ordered else ''))
        return
    seen = set()
    for index, entry in enumerate(entries):
        cid = entry.get('criterion_id')
        if not isinstance(cid, str) or not re.fullmatch(r'C[1-9][0-9]*', cid) or cid not in ids:
            raise FactoryError(f'Unknown criterion ID {cid!r}')
        if ordered and cid in seen:
            raise FactoryError(f'Duplicate criterion ID {cid}')
        if ordered and (index >= len(ids) or cid != ids[index]):
            raise FactoryError(f'Out-of-order criterion ID {cid}; expected {ids[index]}')
        seen.add(cid)
        if stored and entry.get('criterion') != plan['criteria'][ids.index(cid)]:
            raise FactoryError(f'Stored criterion text does not match plan.json for {cid}')
    for cid in ids:
        if cid not in seen:
            raise FactoryError(f'Missing criterion ID {cid}')


def enrich_criteria(entries, plan):
    texts = dict(zip(criterion_ids(plan), plan['criteria']))
    for entry in entries:
        entry['criterion'] = texts[entry['criterion_id']]


def criterion_schema_view(entries, plan):
    """Normalize validated persisted records for the strict agent-output schema."""
    if legacy_criteria(entries):
        ids = {text: cid for cid, text in zip(criterion_ids(plan), plan['criteria'])}
        return [{**{k: v for k, v in e.items() if k != 'criterion'},
                 'criterion_id': ids[e['criterion']]} for e in entries]
    return [{k: v for k, v in e.items() if k != 'criterion'} for e in entries]


def validate_coverage(coverage, plan, *, allow_legacy=False, stored=False):
    validate_criteria(coverage, plan, allow_legacy=allow_legacy, stored=stored)
    if any(not case.strip() for entry in coverage for case in entry['cases']):
        raise FactoryError('Coverage requires concrete named cases or verification evidence')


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
    if tests_required and not report['test_files']:
        raise FactoryError('Independent test report must identify actual test files')
    content_changes = [full for full in changed if after.get(full) and (full not in before or before[full][1] != after[full][1])]
    decision = report.get('decision')
    if tests_required:
        if not report.get('reason', '').strip() or decision not in ('tests_added', 'existing_coverage_sufficient'):
            raise FactoryError('Independent testing requires an explicit coverage decision and reason')
        if decision == 'tests_added' and not set(report['test_files']).intersection(content_changes):
            raise FactoryError('Independent test report must identify an actually added or extended test file')
        if decision == 'existing_coverage_sufficient' and changed:
            raise FactoryError('Existing-coverage verification must leave test files unchanged')
        commands = report.get('verification_commands', [])
        covered_repos = {full.split('/', 1)[0] for full in report['test_files']}
        if not commands or not covered_repos.issubset({c['repo'] for c in commands}):
            raise FactoryError('Coverage requires configured verification commands for each referenced repository')
    elif decision not in (None, 'documentation_only'):
        raise FactoryError('Documentation-only testing requires the documentation_only decision')
    for command in report.get('verification_commands', []):
        repo, index = command['repo'], command['check_index']
        if repo not in repos or type(index) is not int or not 0 <= index < len(repos[repo]['checks']):
            raise FactoryError('Verification commands must reference existing controller-configured checks')
    for full in report['test_files']:
        parts = full.split('/', 1)
        if len(parts) != 2 or parts[0] not in repos:
            raise FactoryError('Test report paths must use REPO/relative/path')
        repo, name = parts
        path = paths[repo] / name
        if '..' in Path(name).parts or Path(name).is_absolute() or not path.resolve().is_relative_to(paths[repo].resolve()) or not test_path(name, repos[repo]) or not path.is_file() or path.is_symlink():
            raise FactoryError('Test report references a missing or forbidden test file')
    return changed


def note_dispositions(review, approval):
    decisions = approval['note_dispositions']
    if [d['note'] for d in decisions] != review['actionable_findings']:
        raise FactoryError('Every actionable review finding requires exactly one ordered disposition; none may be silently dropped')
    return decisions


def validate_review_categories(review):
    seen = set()
    for category in ('blocking_findings', 'actionable_findings', 'information'):
        for finding in review[category]:
            if not finding.strip() or finding.strip() in seen:
                raise FactoryError('Review categories require distinct, nonempty findings')
            seen.add(finding.strip())


def bind_test_evidence(report, checks, inspection_checks):
    """Only controller execution receipts can satisfy a tester's command references."""
    evidence = []
    for command in report['verification_commands']:
        item = dict(command)
        for phase, results in (('candidate', checks), ('inspection', inspection_checks)):
            matching = [c for c in results if c['repo'] == command['repo'] and c['kind'] == 'checks']
            index = command['check_index']
            if not 0 <= index < len(matching) or matching[index]['exit_code'] != 0:
                raise FactoryError('Coverage verification lacks a passing controller execution receipt')
            item[phase] = matching[index]
        evidence.append(item)
    return evidence


def validate_case_receipts(report, evidence, criteria, phases=('candidate', 'inspection'), *, allow_legacy=False, stored=False):
    refs = report['case_refs']
    validate_criteria(refs, {'criteria': criteria}, ordered=False, allow_legacy=allow_legacy, stored=stored)
    if {r['repo'] + '/' + r['file'] for r in refs} != set(report['test_files']):
        raise FactoryError('Every referenced test file must have actual executed cases')
    if {(e['repo'], e['check_index']) for e in evidence} != {(c['repo'], c['check_index']) for c in report['verification_commands']}:
        raise FactoryError('Native test receipts do not match configured verification references')
    for phase in phases:
        if any(item[phase].get('exit_code') != 0 or not item[phase].get('cases') for item in evidence):
            raise FactoryError('Native test execution evidence is missing or not passing')
        executed = {(item['repo'], case['file'], case['test_id'])
                    for item in evidence for case in item[phase]['cases']}
        for ref in refs:
            if (ref['repo'], ref['file'], ref['test_id']) not in executed:
                raise FactoryError('Coverage cites a case not executed successfully by the native runner: ' + ref['test_id'])


def coverage_indices(profile):
    indices = set(int(index) for index in profile.get('coverage_commands', {}))
    for index, command in enumerate(profile['checks']):
        if '-m' in command:
            module = command.index('-m') + 1
            if module < len(command) and command[module] in ('unittest', 'pytest'):
                indices.add(index)
    return sorted(indices)
