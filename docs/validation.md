# Validation

Verified locally on 8 December 2026 with Python 3.14, Git, installed Codex and Claude Code CLIs, and optional Playwright with Google Chrome. No work repositories, customer data or production services were used in validation.

## Automated suite

47 standard-library unittest tests exercise real temporary Git repositories, worktrees and subprocess checks. Coding responses are supplied by a clearly labelled scripted backend for repeatability. External GitHub calls are mocked so tests cannot publish project data.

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
