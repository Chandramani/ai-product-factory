# Validation

Verified locally on 8 December 2026 using Python 3.14, Git, installed Codex CLI and installed Claude Code CLI.

## Automated workflow and adapter checks

23 standard-library unittest tests use real temporary Git repositories and worktrees, with a labelled scripted backend for deterministic agent responses. They cover:

- Multi-repo ticket delivery and merging with new unrelated changes on a target branch.
- Required baseline, setup, acceptance checks and bounded rework.
- Cross-repo checks in sibling build and integration worktrees.
- Independent review rejection, missing criteria and reviewer mutations.
- Dirty original checkouts, tampered candidates, changed configuration and disabled repos.
- Explicit acknowledgement of protected/large changes and preventing repeated merges.
- Combined-code regression blocking all original-branch updates.
- Controller locking and cleanup retaining commits/evidence.
- Native CLI argument restrictions, schema parsing, CLI error envelopes and process timeout.

The offline suite does not prove semantic quality of an LLM reviewer, arbitrary project compatibility, crash recovery, or distributed atomicity.

## Actual CLI smoke test

A local demo run used real coding tools, not the scripted backend:

1. Codex planned the tenant-scoped search ticket against a fresh demo repository.
2. Codex implemented the feature and added five search tests.
3. The controller ran six unit tests (including the existing health test) and four external behavior evaluations; both commands exited zero.
4. A fresh Claude Code session inspected each plan criterion and the actual code, returned PASS, and recorded non-blocking notes separately.
5. Protected test-file changes were inspected and explicitly acknowledged.
6. The merge operation reran both commands against the combined code and merged into the disposable demo's local main branch.

All run prompts, CLI outputs, diffs, checks, reviewer verdicts and merge-check results remain in ignored local `.factory/runs/` evidence. No hosted repository, production service or work repository was involved in this live test. The reviewer has read tools, not a shell; test execution is independently controlled by the deterministic controller.

The first restricted attempt could not initialize the installed Codex process. Running the live demo through approved local execution succeeded without adding permission-bypass flags to the factory.
