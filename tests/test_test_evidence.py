"""Exercise the native unittest adapter in fresh interpreter processes."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from factory.core import ROOT


class NativeReceiptTests(unittest.TestCase):
    def invoke(self, source, dependency=False):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); (root/'tests').mkdir()
            if source: (root/'tests/test_example.py').write_text(source)
            environment = dict(os.environ)
            if dependency:
                third = root/'dependencies'; third.mkdir(); (third/'agents.py').write_text('VALUE = 42\n')
                environment['PYTHONPATH'] = str(third)
            receipt = root/'receipt.json'
            result = subprocess.run([sys.executable, str(ROOT/'factory/test_evidence.py'), 'unittest', str(receipt),
                                     'discover', '-s', 'tests', '-v'], cwd=root, capture_output=True, text=True, env=environment)
            return result.returncode, json.loads(receipt.read_text())

    def test_only_actual_successful_cases_are_receipted(self):
        code, receipt = self.invoke('import unittest\nclass Native(unittest.TestCase):\n def test_pass(self): self.assertEqual(2+2,4)\n @unittest.skip("fixture")\n def test_skipped(self): pass\n')
        self.assertEqual(code, 0)
        self.assertEqual(receipt['cases'], [{'file':'tests/test_example.py','test_id':'test_example.Native.test_pass'}])

    def test_failed_cases_do_not_become_success_evidence(self):
        code, receipt = self.invoke('import unittest\nclass Native(unittest.TestCase):\n def test_fail(self): self.fail("fixture")\n')
        self.assertNotEqual(code, 0)
        self.assertEqual(receipt['exit_code'], code)
        self.assertEqual(receipt['cases'], [])

    def test_factory_modules_do_not_shadow_target_dependencies(self):
        code, receipt = self.invoke('import unittest\nfrom agents import VALUE\nclass Native(unittest.TestCase):\n def test_dependency(self): self.assertEqual(VALUE,42)\n', dependency=True)
        self.assertEqual(code, 0)
        self.assertEqual(len(receipt['cases']), 1)

    def test_empty_native_collection_fails_closed(self):
        code, receipt = self.invoke('')
        self.assertNotEqual(code, 0)
        self.assertEqual(receipt['exit_code'], code)
        self.assertEqual(receipt['cases'], [])


if __name__ == '__main__': unittest.main()
