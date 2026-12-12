# Validation

Verified locally on 8 December 2026 with Python 3.14, Git, installed Codex and Claude Code CLIs, and optional Playwright with Google Chrome. No work repositories, customer data or production services were used in validation.

## Automated suite

Standard-library unittest tests exercise real temporary Git repositories, worktrees and subprocess checks. Coding responses are supplied by a clearly labelled scripted backend for repeatability. External GitHub calls are mocked so tests cannot publish project data.

Coverage includes:

- Multi-repo delivery, candidate immutability and merging against advanced targets.
- Parallel workers, dependency blocking and declared ownership serialization.
- Persistent ticket states, rejection, retry, recovery and retained evidence.
- Human escalation versus low-risk automatic approval.
- Combined-code regressions, including inspection-only probes, stopping the merge queue.
- Dirty originals, disabled repos, changed configuration and reviewer mutations.
- Independent inspection checkouts, every acceptance criterion, bounded rework and completion gates.
- Native hook failure feedback and bounded Stop continuation.
- Missing screenshot evidence failing closed; changed visual assets blocked before upload.
- Idempotent issue intake, explicit matching publication destinations, draft PR journaling and opt-in evidence upload.
- Accurate handling of missing provider cost data, role configuration, local-only onboarding, controller cancellation and subprocess timeouts.

Command: `python3 -m unittest discover -s tests -v`.

## Actual native-tool and browser runs

The following used authenticated installed tools rather than the scripted backend. Logs and identifiers remain in ignored local state.

1. **Parallel single-provider delivery:** two disposable repositories ran concurrently, using Claude Code for planner, builder, reviewer and approver. A documentation ticket passed low-risk automatic approval and merged. A tenant-scoped search ticket passed tests and external acceptance evaluations, then waited for human acknowledgement of protected test changes before merging.
2. **Visual evidence:** the search ticket produced desktop and mobile PNGs before implementation and after fresh inspection. The mobile output was visually inspected. Assets were hashed and linked in local reports. This checks artifact collection and a controlled fixture, not the visual quality of arbitrary applications.
3. **Native automatic permission handling:** a follow-up input-contract ticket passed with native shell approval policy enabled, independent inspection and explicit protected-path acknowledgement.
4. **Native hook receipts:** a further documentation ticket ran configured edit checks through native PostToolUse and Stop hooks. Four execution receipts were collected, followed by fresh review/approval and a successful automatic local merge.
5. **Codex-only delivery:** a fresh disposable search repo used Codex for all four roles, passed independent verification and merged after protected-path acknowledgement. No mixed-vendor pipeline was required. Codex edit hooks remain subject to Codex's normal review/trust policy; this run did not configure fast edit checks.
6. **Plugin validation:** the installed Claude plugin validator accepted the plugin and marketplace manifests. The plugin launcher reached the real CLI.

Native inspection reviewers independently reran tests or probes instead of relying on builder claims. No native permissions, sandbox protections or hook trust were bypassed. Distinct native session identifiers were verified for all four roles across the five merged smoke-test runs.

## Independent source review

The native Codex review workflow inspected the factory changes. It found two delivery issues: inspection-only probes were missing from the combined-code gate, and retry could retain an old active run association. Both were fixed, with regression tests covering integration failure and interrupted retry recovery. Historical run cleanup no longer reattaches an old candidate to a retried ticket. A follow-up review found ambiguous screenshot ownership for similarly named repos, direct-merge ticket state synchronization, and lost retry feedback. Screenshots now carry exact repository identities and are captured in separate directories; direct merges synchronize the board; retry preserves feedback. Regression tests cover all three.

## Limits of the evidence

The suite does not prove arbitrary project compatibility, complete semantic correctness, or distributed atomicity. Real GitHub issue/PR/evidence APIs are integration-tested with controlled responses; validation did not create external issues, PRs, releases or comments. Private work environments still need their own baseline verification and project-specific behavior/visual gates. Provider-reported costs are not a claim about account billing. Codex native hooks require normal trust review when configured.

## Version 0.3 verification updates

The expanded suite adds regression tests. New regression checks cover missing/mismatched note dispositions; durable follow-ups; explicit rework resolution by a later reviewer; test-planning criterion coverage; actual test authoring; blocked production edits by a test author; external eval failures; empty test collections; instruction ancestry isolation; partial-cost labels; historical release rejection; combined-review acknowledgements bound to the exact review and merged tree; queue re-approval without rebuilding; acknowledgement retention across rework; ignored production-file edits; deleted or unreported tests; dependency changes claiming documentation-only status; root-level shadow modules; repository instruction mutation; private runtime-root permissions; cleanup through path aliases; preservation of independent tests across builder retries; and rework evidence across whole-ticket retries; and concrete combined-review failure feedback.

A new native end-to-end run used six distinct Claude Code sessions: specification, independent test planning, implementation, independent test authoring, review, and approval. The disposable target was a pytest project with its own project instructions. The test author added meaningful regression/boundary tests; the reviewer also checked tests against deliberately broken copies. Three advisory notes received explicit dispositions, including a durable follow-up. The external eval and fresh inspection passed, followed by an explicitly acknowledged disposable local merge. Its native workspaces were outside the factory instruction tree. All six sessions reported costs; the result was labelled as provider-reported cost rather than actual billing.

A second disposable six-session run exercised controller scope guards after the initial source-review fixes. It again passed authored pytest tests, the external eval, fresh inspection, five explicit note dispositions and an acknowledged local merge. The final cleanup fix also removed its registered worktrees successfully.

An existing personal project's acceptance probe was registered in local configuration as an external eval gate and passed alongside its full test suite. Its application candidate was not merged or pushed. Project-specific configuration, probes, identifiers and run evidence are excluded from this repository.

The README diagram is a project-owned SVG with a rendered PNG. It describes the six independent sessions, release gates and local-state boundaries; it contains no project-specific data. Regenerate the vector with `python3 scripts/render_architecture.py`.

## Version 0.4 coverage and review categories

The suite includes coverage and review-category regressions. New regressions exercise no-edit coverage sufficiency, fabricated native case IDs, non-test files, invalid or no-op command references, empty collections despite an empty-suite waiver, failed external evals, tampered evidence, builder/tester changes to verified files, combined-code removal of referenced tests, information-only normal/combined reviews, omitted actionable dispositions and unchanged controller policy escalation. Native unittest receipts are tested in fresh interpreters, including skipped, failed and empty collections. Separate actual pytest and two-worker pytest-xdist probes verified parameterized execution IDs and exclusion of skipped and xpass cases. A three-attempt regression verifies that tester rewrite escalation survives a later clean attempt; malformed adapters and missing receipt support are caught before costly implementation sessions.

A disposable normalization refactor ran through all six fresh Claude Code sessions. The tester retained all seven existing tests without edits, the controller verified real native test IDs in candidate and fresh inspection, the reviewer independently checked behavior, and four informational notes generated zero actionable dispositions or risk acknowledgements. Configured tests and an operator-owned external eval passed, followed by a real disposable merge with native case verification on combined code. This validates the native-runner adapters and workflow; it does not establish semantic completeness of arbitrary tests.

On the identical fixture, the prior published controller stopped after four sessions solely because the independent tester correctly made no changes after finding sufficient coverage. That failed baseline is not a completed-run cost comparison. Validation also retained an initial updated failure caused by a missing configured-command handoff and an intermediate smoke run; the handoff was fixed and tested. Successful-run costs, failed-attempt overhead and independent source-review costs are recorded separately in local evidence. A historical project comparison stays local. Differences between tasks or single stochastic runs are not evidence of general cost savings; provider-reported amounts are not actual billing.

Native case receipts automatically support configured `python -m unittest` and `python -m pytest` checks. Other frameworks need an operator-owned `coverage_commands` receipt adapter. Agents cannot change check definitions or replace receipts with assertions. Framework collection and execution remain delegated to the native runners; the controller validates the resulting file and case IDs.

## Commit and draft PR text

Pure deterministic builders derive a shared commit subject and PR title from the first non-empty ticket line, stripping Markdown headings and a leading `factory:` prefix and limiting it to 72 characters. The planner must provide `change_summary`: 2–3 plain sentences explaining the user or operator change and why, at most 400 characters, without paths, line numbers, function or field names. A missing or blank `change_summary` fails the plan. One that is over-long or contains a code reference (a backticked identifier, a lowercase file name with a known extension, a path to such a file, or a path with two or more separators) is sent back to the planner once with the reason. If the second attempt is also rejected, the first sentence of `summary` is used and the run report says so; wording never fails a run. Ordinary prose such as “pass/fail”, “e.g.”, “Node.js” or “at 10:30” is allowed. `summary` remains the builder specification. Commit bodies wrap `change_summary` at 72 columns and end with run, attempt, builder and reviewer trailers. Controller integration tests inspect real candidate Git messages.

Draft PR tests verify ordered change, acceptance, verification and human-attention sections; conditional stacked-base and no-CI notices; a collapsed original ticket; and a run/provider footer. “What changes” uses `change_summary`; legacy plans fall back to the first sentence of `summary`, capped at 400 characters. Acceptance criteria start with a count such as “13 of 13 met”, then each criterion’s first sentence (at most 160 characters) and met or not-met. Only not-met items show evidence (at most 160 characters, or “No evidence recorded”). A collapsed full-criteria block includes every full criterion, verdict and a bounded 240-character evidence excerpt. Commands come from configured templates rather than expanded local argv, joined with spaces and quoting only arguments containing whitespace (so `{python} -m unittest discover -s tests -v` stays unquoted). Independent inspection reads “not applicable” when the run has no inspection checks for that repository, “pass” when all passed, and “fail” otherwise. Test counts deduplicate executed candidate receipt cases for the selected repository. Workspace cross-checks are not per-repository commands and are omitted. Origin HEAD determines the default branch when available; otherwise main and master are treated as defaults. Published prose redacts known local roots, home and temporary paths, and explicit filesystem forms, including paths in ticket text and reviewer evidence, while preserving API routes such as `/api/v1`. Logs, transcripts and evidence records remain local. Publication remains explicitly mapped, idempotently journalled and draft-only; the operator owns publication.
