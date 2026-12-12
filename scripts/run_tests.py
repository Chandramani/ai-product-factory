"""Run this repository's unittest suite in parallel worker processes.

    python3 scripts/run_tests.py                     # all tests, unittest-style output
    python3 scripts/run_tests.py --receipt out.json  # also write a coverage receipt

It finds the same tests as `python3 -m unittest discover -s tests` and reports the same test
IDs (module.Class.method). Each test class runs whole in one worker process, so class and
module fixtures behave as they do serially. FACTORY_TEST_WORKERS sets the number of workers
(default: CPU count, at most 8); 1 runs everything in this process.

With --receipt it writes the coverage-receipt JSON the factory's `coverage_commands`
contract expects: {"framework", "exit_code", "cases": [{"file", "test_id"}]} for passing tests.
"""
import argparse
import inspect
import json
import os
from pathlib import Path
import sys
import time
import traceback
import unittest
from concurrent.futures import ProcessPoolExecutor

ROOT = Path(__file__).resolve().parent.parent
TESTS = ROOT / 'tests'


def _setup_path():
    for path in (str(TESTS), str(ROOT)):
        if path not in sys.path:
            sys.path.insert(0, path)


def _flatten(suite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from _flatten(item)
        else:
            yield item


def discover():
    _setup_path()
    suite = unittest.TestLoader().discover(str(TESTS), top_level_dir=str(TESTS))
    tests = list(_flatten(suite))
    broken = [t.id() for t in tests if type(t).__name__ in ('_FailedTest', 'ModuleImportFailure')]
    if broken:
        raise SystemExit('Could not import test modules: ' + ', '.join(broken))
    groups = {}
    for test in tests:
        groups.setdefault(test.id().rsplit('.', 1)[0], []).append(test.id())
    return groups


def run_group(ids):
    """Run one test class in this process; return a record for each test."""
    _setup_path()
    os.chdir(ROOT)
    loader = unittest.TestLoader()
    suite = unittest.TestSuite(loader.loadTestsFromName(test_id) for test_id in ids)
    records = []

    class Result(unittest.TestResult):
        def _add(self, test, status, err=None):
            source = inspect.getsourcefile(type(test))
            file = Path(source).resolve().relative_to(ROOT).as_posix() if source else ''
            detail = ''.join(traceback.format_exception(*err)) if err else ''
            records.append({'id': test.id(), 'name': getattr(test, '_testMethodName', test.id()),
                            'status': status, 'file': file, 'detail': detail})

        def addSuccess(self, test):
            super().addSuccess(test)
            self._add(test, 'ok')

        def addFailure(self, test, err):
            super().addFailure(test, err)
            self._add(test, 'FAIL', err)

        def addError(self, test, err):
            super().addError(test, err)
            self._add(test, 'ERROR', err)

        def addSkip(self, test, reason):
            super().addSkip(test, reason)
            self._add(test, f'skipped {reason!r}')

        def addExpectedFailure(self, test, err):
            super().addExpectedFailure(test, err)
            self._add(test, 'expected failure')

        def addUnexpectedSuccess(self, test):
            super().addUnexpectedSuccess(test)
            self._add(test, 'unexpected success')

        def addSubTest(self, test, subtest, err):
            super().addSubTest(test, subtest, err)
            if err is not None:
                status = 'FAIL' if issubclass(err[0], test.failureException) else 'ERROR'
                self._add(subtest, status, err)

    suite.run(Result())
    return records


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--receipt', type=Path, help='write a coverage receipt to this path')
    parser.add_argument('-v', '--verbose', action='store_true', help='accepted for unittest compatibility')
    args = parser.parse_args(argv)
    started = time.monotonic()
    groups = discover()
    workers = int(os.environ.get('FACTORY_TEST_WORKERS', min(os.cpu_count() or 1, 8)))
    if workers <= 1:
        results = [run_group(ids) for ids in groups.values()]
    else:
        with ProcessPoolExecutor(max_workers=workers) as pool:
            results = list(pool.map(run_group, groups.values()))
    records = sorted((r for group in results for r in group), key=lambda r: r['id'])
    for record in records:
        print(f"{record['name']} ({record['id']}) ... {record['status']}")
    problems = [r for r in records if r['status'] in ('FAIL', 'ERROR', 'unexpected success')]
    for record in problems:
        print('=' * 70 + f"\n{record['status']}: {record['name']} ({record['id']})\n" + '-' * 70)
        print(record['detail'].rstrip())
    ran = len({r['id'] for r in records})
    print('-' * 70 + f'\nRan {ran} tests in {time.monotonic() - started:.3f}s\n')
    failures = sum(r['status'] == 'FAIL' for r in problems)
    errors = sum(r['status'] == 'ERROR' for r in problems)
    code = 1 if problems or not ran else 0
    print('OK' if not code else f'FAILED (failures={failures}, errors={errors})')
    if args.receipt:
        cases = [{'file': r['file'], 'test_id': r['id']} for r in records if r['status'] == 'ok' and r['file']]
        args.receipt.write_text(json.dumps({'framework': 'unittest', 'exit_code': code, 'cases': cases}) + '\n')
    return code


if __name__ == '__main__':
    raise SystemExit(main())
