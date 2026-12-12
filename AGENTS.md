# Working on AI Product Factory

Python 3.11+, standard library runtime only. Run `python3 -m unittest discover -s tests -v`, or `python3 scripts/run_tests.py` for the same tests in parallel (about 3× faster).

Keep deterministic policy in the controller; agent outputs cannot replace or modify configured checks.
Never add permission/sandbox bypass flags. Preserve explicit approval, immutable candidate commit checks,
configuration fingerprints and combined-code verification before merges. Do not claim cross-repository atomicity.
Model adapters must preserve tool restrictions, structured output validation, time limits and diagnostics.
Use real temporary Git repos for integration tests; scripted backends must be clearly labelled as test doubles.
Do not commit `.factory/`, credentials, model transcripts or demo runtime repositories.
