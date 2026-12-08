# Architecture

The controller coordinates delivery. Codex and Claude Code provide the coding harnesses.

```mermaid
flowchart LR
  Intake[Local ticket or labelled GitHub issue] --> Board[(Local ticket ledger)]
  Board --> Supervisor[Dependency and ownership scheduler]
  Supervisor --> Plan[Fresh native planning session]
  Plan --> TestPlan[Independent test-planning session]
  TestPlan --> Build[Fresh native builder session + native hooks]
  Build --> TestAuthor[Independent coverage verification: extend tests only for gaps]
  TestAuthor --> Inspect[Separate inspection worktree + fresh reviewer]
  Inspect --> Approve[Fresh approver + deterministic risk rules]
  Approve --> Human[Human escalation]
  Approve --> Queue[Serial merge queue]
  Human --> Queue
  Queue --> Combined[Combined-code checks and review]
  Combined --> Local[Local merge]
  Inspect --> PR[Explicit draft PR publication]
  Local --> Metrics[Local outcomes, cost and improvement records]
```

## Ownership

| Component | Responsibility |
|---|---|
| Native coding CLI | Model/session lifecycle, context handling, tools, exploration, edits, native subagents, tests, debugging and native approval policy |
| Core controller | Workspace isolation, immutable candidate commits, trusted commands, independent evidence, deterministic gates and merge validation |
| Supervisor | Ticket dependencies, declared ownership scopes, bounded worker concurrency, approval queue and recovery |
| Ledger | Durable ticket transitions, events, run summaries and improvement records |
| GitHub adapter | Idempotent issue intake and explicitly targeted draft PR publication |
| Plugin skills | Convenient commands into the existing controller; no competing implementation loop |

A role is a fresh session, not a vendor. One installed CLI can fill every role. Provider overrides are optional. An independent test planner maps the specification to verification cases; a separate tester verifies sufficient existing coverage or extends tests only for concrete gaps, without permission to change production paths. Controller-owned candidate and inspection receipts bind verification command references. Independent inspection uses a different checkout and reruns verification without relying on the builder's claimed results.

## Stop conditions

Ambiguous specs, failed baseline/setup, failed release or inspection checks, inspector mutation, missing screenshot evidence, reviewer rejection, approver rejection, changed policy and changed candidate commits stop delivery. Protected paths and large diffs require a person. Integration conflicts/regressions stop the merge queue. Partial multi-repo updates require manual recovery.

Native edit hooks are fast feedback; final controller gates remain authoritative. Hook trust and native approval policies are respected. No bypass flags, direct model APIs, custom context manager, filesystem watcher or replacement tool loop are part of the design.

## Operational boundaries

The controller's state is outside target repositories. All work-specific registry data, prompts, run records and private evidence stay local unless an operator explicitly publishes a candidate PR or visual assets to a matching destination. Git cannot atomically update multiple independent repos, and no controller lock prevents unrelated manual Git operations. The final checks and journaling narrow these races and expose partial outcomes; they do not claim a distributed transaction.

## Instruction and review boundaries

Native sessions run outside the factory repository hierarchy, so its AGENTS.md test commands cannot be inherited by target work. Controlled boundary files carry selected repo instructions, while existing nested target instructions and native global policy remain applicable. Test-planning and test-authoring sessions are distinct from implementation and review. Tests/evals remain controller-owned release gates, and recognized zero-test collections fail closed.

Every actionable finding has a recorded disposition; information is report-only and controller policy escalations remain separate. Rework is explicitly rechecked, follow-ups are durable, and accepted risks require operator acknowledgement. A passing verdict alone cannot erase notes. Partial provider-reported costs are displayed as a subtotal with missing-session counts, never as a complete billed amount.
