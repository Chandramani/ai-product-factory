"""Small native-runner receipt adapter; no agent loop or alternative test framework."""
import argparse
import inspect
import json
from pathlib import Path
import sys
import unittest


def run(framework, receipt, arguments):
    root = Path.cwd().resolve()
    sys.path[0] = str(root)
    cases = []
    if framework == 'unittest':
        class Result(unittest.TextTestResult):
            def addSuccess(self, test):
                super().addSuccess(test)
                source = inspect.getsourcefile(type(test))
                if source:
                    path = Path(source).resolve()
                    if path.is_relative_to(root):
                        cases.append({'file': path.relative_to(root).as_posix(), 'test_id': test.id()})
        class Runner(unittest.TextTestRunner):
            resultclass = Result
        program = unittest.main(module=None, argv=['unittest', *arguments], testRunner=Runner, exit=False)
        code = 0 if program.result.wasSuccessful() else 1
    else:
        import pytest
        class Receipt:
            def pytest_runtest_logreport(self, report):
                if report.when == 'call' and report.passed and not hasattr(report, 'wasxfail'):
                    path = (root / report.nodeid.split('::', 1)[0]).resolve()
                    if path.is_relative_to(root):
                        cases.append({'file': path.relative_to(root).as_posix(), 'test_id': report.nodeid})
        code = int(pytest.main(arguments, plugins=[Receipt()]))
    code = code or (0 if cases else 1)
    receipt.write_text(json.dumps({'framework': framework, 'exit_code': code, 'cases': cases}) + '\n')
    return code


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('framework', choices=['unittest', 'pytest'])
    parser.add_argument('receipt', type=Path)
    args, remaining = parser.parse_known_args()
    raise SystemExit(run(args.framework, args.receipt, remaining))
