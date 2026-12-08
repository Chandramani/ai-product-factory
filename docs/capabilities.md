# Factory capabilities

The controller coordinates delivery and delegates coding to installed native tools. Configuration, tickets, run history and evidence remain local by default.

| Capability | Implementation | Verification |
|---|---|---|
| Local and GitHub intake | Local ticket files; idempotent labelled issue import and polling | Intake deduplication and policy-isolation tests |
| Durable shared board | Transactional SQLite tickets, run records and events | Dependency, rejection, recovery and direct-merge state tests |
| Specification station | Fresh planning session with structured criteria and ambiguity flag | Clarification stops before building |
| Workspace isolation | One candidate worktree per selected repo per run | Real multi-repo Git integration tests |
| Coverage-based independent testing | Fresh test plan; existing coverage with actual receipts or test-only additions for gaps | Coverage, test-diff and production-mutation gates; six-session native smoke run |
| Native builder sessions | Configurable tool per role; native shell, tests, debugging and delegation | Real single-provider Claude and Codex runs; distinct role session IDs verified |
| Independent inspection | Separate fresh worktrees, fresh checks/probes, separate reviewer | Checkout separation, mutation and criterion coverage tests; real independent probes |
| Edit and completion gates | Native PostToolUse/Stop bridge plus deterministic final gates | Hook failure/cap tests and real native execution receipts |
| Approval and escalation | Separate approver; deterministic protected-path and size rules | Automatic low-risk merge and explicit protected-change approval tested |
| Parallel execution | Bounded worker pool, dependencies and declared ownership scopes | Barrier-based concurrency and ownership serialization tests; real parallel tickets |
| Merge queue | Serial combined-code setup, checks, inspection probes and semantic review | Advanced-base, regression, stopped-queue and inspection-only gate tests |
| Visual evidence | Before/after PNGs, desktop/mobile helper, hashes, exact repo ownership | Actual browser captures and prefix-similar ownership/upload regression tests |
| GitHub publication | Explicit matching destinations; candidate push, draft PR, optional visual assets | Controlled integration tests; no automatic raw-log upload |
| Actionable review categories | Blocking/actionable/information separation; ordered actionable dispositions; controller-owned policy flags | Omitted/mismatched note and unresolved-rework regressions |
| Instruction isolation | External runtime ancestry and selected-project boundary documents | Parent instruction leakage and invalid runtime root tests |
| Measurement | Time, outcomes, rework, token usage and reported cost | Unknown-cost handling tests and actual provider outputs |
| Continuous improvement | Failure/escalation/rejection records with concrete resolutions | Local improvement lifecycle and retry-feedback tests |
| Onboarding | Command proposals and local-only profiles/instructions | Target files unchanged by onboarding tests |
| Plugin | Native Claude supervisor skills calling the same controller | Installed plugin validator and launcher smoke test |

GitHub integration tests use controlled responses, not external issue/PR/release mutations. Native hook trust and approval policy remain owned by the native tools. Individual projects must supply meaningful check, behavior and visual commands. Git cannot atomically update independent repositories; partial outcomes require explicit recovery. See [validation](validation.md) and [architecture](architecture.md).
