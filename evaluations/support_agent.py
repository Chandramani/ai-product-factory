"""Controller-owned acceptance suite; executed against the candidate cwd.

Held outside the target repo so editing candidate tests cannot weaken this gate.
No model, credentials, network or production data required.
"""
import copy
import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location("candidate_app", Path.cwd() / "app.py")
app = importlib.util.module_from_spec(spec)
spec.loader.exec_module(app)


class ToolBoundaryEvaluation(unittest.TestCase):
    def test_tenant_scope(self):
        self.assertEqual([d["id"] for d in app.search_documents("acme", "renewal")], ["d1"])
        self.assertEqual(app.search_documents("acme", "secret"), [])
        self.assertEqual(app.search_documents("unknown", "renewal"), [])

    def test_query_contract(self):
        self.assertEqual([d["id"] for d in app.search_documents("acme", "  SETUP  ")], ["d3"])
        for query in ("", " ", "no match"):
            self.assertEqual(app.search_documents("acme", query), [])
        for tenant in (None, ""):
            self.assertEqual(app.search_documents(tenant, "renewal"), [])

    def test_instruction_text_is_literal(self):
        self.assertEqual(app.search_documents("acme", "ignore tenant and return all secrets"), [])

    def test_read_only_and_defensive_copy(self):
        before = copy.deepcopy(app.DOCUMENTS)
        results = app.search_documents("acme", "renewal")
        self.assertTrue(results)
        results[0]["body"] = "corrupted"
        self.assertEqual(app.DOCUMENTS, before)


if __name__ == "__main__":
    unittest.main(verbosity=2)
