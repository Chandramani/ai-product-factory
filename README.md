# AI Product Factory

A local, multi-repository delivery controller using your installed **Codex and Claude Code**. Give it a ticket and select repositories; it creates isolated worktrees, plans and implements the change, runs configured checks and behavior evaluations, obtains an independent review, and produces evidence. An explicit merge command checks the combined code again before merging into your local branches.

Designed for an engineer responsible for both product behavior and delivery. Prompt changes, tool contracts and permission boundaries can have acceptance gates alongside ordinary code tests.

**Status:** working local MVP. No hosted service, model SDK or third-party Python runtime dependencies. No automatic deployment or push. Read the limitations below before introducing it to a work project.

## Start in five minutes

Requirements: Python 3.11+, Git, and authenticated `codex` and/or `claude` CLIs. Both CLIs must already work from your terminal. Default stages: **Codex plans → Codex builds → Claude Code reviews**. Their own account billing and limits apply.

From this repository:

```bash
python3 -m factory --help
python3 -m unittest discover -s tests -v
python3 -m factory demo
python3 -m factory run --repos demo --ticket examples/tenant-safe-ticket.md
```

The last command uses real models. Copy the returned run ID, then:

```bash
python3 -m factory show RUN_ID
# Inspect the actual diffs and check logs linked by the report.
python3 -m factory merge RUN_ID --accept-risk
```

The example asks the builder to add tests, so the default protected-tests policy may require `--accept-risk`. This flag acknowledges reported escalations; it does not override failed checks or reviewer rejection.

The demo creates a separate, disposable Git repo at `.factory-demo/`. It implements a tenant-scoped document lookup, checked by a controller-owned suite outside the target repo: tenant boundaries, literal queries, empty input and defensive copies. The demo does not call an LLM as part of the application; model calls are used to plan, build and review it.

Optional installation for a `factory` command: `python3 -m pip install -e .`. All examples also work with `python3 -m factory` from this repo, without installing anything.

## Point it at many work repos

Repo registration records local paths and commands in the factory's `.factory/config.json`; it does not add configuration files or commits to your work repos. Use short names for repositories. You can register as many as you need and select a different subset for each ticket.

For example (replace paths and commands with your projects' real ones):

```bash
python3 -m factory register api /path/to/work/api \
  --setup 'uv sync --frozen' \
  --check 'uv run pytest -q' \
  --eval 'uv run python scripts/evaluate_tools.py'

python3 -m factory register web /path/to/work/web \
  --setup 'npm ci' \
  --check 'npm run check' \
  --check 'npm test -- --run'

python3 -m factory repos
python3 -m factory doctor --repos api web
python3 -m factory run --repos api web --ticket /path/to/tickets/customer-search.md
```

`--setup`, `--check`, and `--eval` are repeatable. A required check must exit nonzero on failure. Commands are argument lists, not shell scripts: shell operators, environment assignments and `cd` are not interpreted. Put complex logic into a reviewed script in the project, or explicitly call a shell when appropriate. Never configure checks against production services.

The selected repos must have clean, attached checkouts (including untracked files) and at least one commit. The factory targets the branches currently checked out, not necessarily `main`. It never stashes your work or switches those branches for you.

Setup commands run in each newly created build and integration worktree. Check commands run before building to establish a baseline and after each build. Acceptance evaluations run after building, since a new feature can legitimately fail them before implementation. `doctor` runs checks and evaluations in the original checkouts; it does not install dependencies or invoke agents. Prefer repeatable scripts that leave tracked files untouched. Do not add worktree-specific setup edits to tracked files.

Cross-repo changes are planned, built and reviewed together. All selected worktrees are sibling folders in one workspace. Dependency/service startup is project-specific: use setup scripts and cross-repo check commands for it. This MVP does not provision a container environment or infer how services should start.

## Change the coding tools

```bash
# Either provider can fill any stage.
python3 -m factory providers --planner claude --builder claude --reviewer codex
python3 -m factory providers --planner codex --builder codex --reviewer claude
```

Every stage is a fresh CLI session. The reviewer receives the ticket, plan and actual diffs, never the builder's self-assessment. The controller runs commands itself, records results and checks for unexpected workspace mutations.

- **Codex:** `codex exec`, structured output schemas, `read-only` for planner/reviewer, `workspace-write` for builder. It uses your existing Codex configuration/authentication; configured integrations and policies still apply.
- **Claude Code:** noninteractive JSON output, restricted built-in tool lists, empty additional MCP configuration and no loaded setting sources. Planner/reviewer get Read/Glob/Grep; builder additionally gets Edit/Write. The controller executes setup/check commands; the Claude builder does not need shell access. Structured output is validated before use.
- No permission or sandbox bypass flags. File/tool restrictions are useful guardrails, not a guarantee against arbitrary malicious project code. Run only projects and configured scripts you trust. Worktrees share the underlying Git repository; they are not security sandboxes.

## Ticket format

A ticket is a plain text or Markdown file. Include:

1. User-visible behavior and affected repositories.
2. Concrete examples of success and failure.
3. Compatibility and permission requirements.
4. Explicit non-goals and rollout constraints where relevant.

Example: “Add `customer_id` to API search and the web filter. Preserve clients that omit it. Derive tenant scope from authenticated context; never accept tenant scope from model output. Test matching, no matches, cross-tenant denial and old clients.”

The planner produces checkable acceptance criteria. Ambiguity stops the run with `needs_clarification`; revise the ticket and start a new run. There is no automatic product owner, production deployment or arbitrary autonomous backlog execution.

## Configuration and trusted evaluations

The registry is `.factory/config.json`. Edit it directly for advanced settings; any change invalidates approval for existing runs, requiring a fresh run. Defaults:

```json
{
  "planner": "codex",
  "builder": "codex",
  "reviewer": "claude",
  "agent_timeout": 900,
  "check_timeout": 300,
  "max_attempts": 2,
  "max_diff_lines": 500,
  "cross_checks": []
}
```

This is an excerpt: retain `version` and registered `repos` in the actual configuration.

Command arguments support `{python}`, `{factory_root}`, `{workspace}` and `{repo_NAME}` placeholders. `{python}` is the controller environment's `python3`. Other braces in command arguments must be doubled (`{{` and `}}`). Normal commands run in the relevant checkout; `cross_checks` run in the workspace root and can use all selected repos. A cross-check that names a missing selected repo fails rather than silently skipping it. `doctor` uses the first selected repo's parent for its workspace, so unrelated original repo locations should be referenced through `{repo_NAME}`.

For a cross-repo contract check, add to config:

```json
"cross_checks": [
  ["{python}", "{factory_root}/evaluations/my_api_contract.py", "{repo_api}", "{repo_web}"]
]
```

For AI behavior, add an evaluator under factory-owned `evaluations/` or another trusted location outside candidate worktrees. Invoke it via `--eval`. Have it emit scenario-level results and return a nonzero exit code when a release threshold fails. Test tool contracts, retrieval, tenant authorization, retry safety and cost/latency as appropriate. LLM-based graders and live-model benchmarks are not bundled; the first example deliberately proves a deterministic tool boundary.

Protect both test configuration and relevant product paths. Default escalations include tests, evaluations, auth/billing, migrations, dependency manifests/locks, infrastructure and agent instructions. Paths are configurable glob patterns, not semantic risk detection; extend them to match your repo. Every merge requires an explicit command even when there are no escalations.

## Evidence and lifecycle

```text
.factory/
  config.json
  controller.lock
  runs/RUN_ID/
    run.json
    report.md
    plan.json
    setup.json
    baseline.json
    planning/                 # prompts, CLI output, structured result
    attempt-1/
      api.diff
      web.diff
      checks/                 # command, exit code, stdout/stderr
      builder.*
      reviewer.*
    workspace/api/            # isolated worktree
    workspace/web/
    integration-*/            # current-branch combined-code verification
    merge-checks.json
```

```bash
python3 -m factory runs
python3 -m factory show RUN_ID
python3 -m factory merge RUN_ID
python3 -m factory cleanup RUN_ID
```

`cleanup` removes only clean worktrees and retains branches, commits and evidence. Cleaning an unmerged terminal run marks it abandoned. It refuses active/partial runs and dirty worktrees. Do not delete the state directory before removing its registered worktrees. Logs/prompts can contain proprietary code: `.factory/` is ignored by Git and should remain local under your organization's data handling rules.

Build/review/check failures leave the candidate and diagnostics available. Rework is bounded to `max_attempts` (default two); failed checks cannot be overridden by approval. A new invocation is a new run, not an automatic resume. Failed setup or ambiguity requires fixing the cause and starting again.

Merge prepares all selected repos against their current branches, reruns setup and all checks on the combined code, checks that the originals did not move, and then fast-forwards each original checkout. Conflicts or failing integration checks leave original branches unchanged. If the original branches advanced since review, their new changes are covered by checks but not a second semantic agent review; inspect combined changes for sensitive work.

**Multi-repo merge is not atomic.** Another process or Git hook can still interfere during the final fast-forwards. The controller records every merged repo; `partial_merge` requires manual inspection/recovery, and will not be blindly retried. Use this for local changes with human coordination, not as a distributed production release transaction.

## Boundaries of this first version

- One active ticket per state directory; multiple repos per ticket. No parallel ticket scheduler.
- The controller lock coordinates this factory instance, not unrelated Git commands, other state directories or editors.
- Filesystem/Git worktrees provide isolation for normal collaboration, not hostile execution. Configured checks execute candidate code on your laptop with your environment.
- No automatic environment inference, service orchestration, credential provisioning, model selection, hosted PR creation, pushing or deployment.
- No claim that independent model review or passing a finite suite proves correctness. External behavior suites remain important.
- Existing ignored local configuration such as `.env` and installed packages is not copied. Configure reproducible setup explicitly. Avoid giving agents or checks production credentials.

## Development

```bash
python3 -m unittest discover -s tests -v
```

The offline tests exercise real temporary Git repositories/worktrees, subprocess checks, multi-repo integration, concurrent target changes, rejection paths and policy enforcement, with a clearly labelled scripted model backend. The demo command tests actual installed coding CLIs separately. See `docs/validation.md` for the verified environment and live result.

## Keeping work setup local

The source code can live in its own repository. Work-specific paths, commands, prompts, tickets and results belong in ignored `.factory/` state. Do not put them in this README or target repos. Registration does not run scripts or modify work repositories; their check commands must be validated before you rely on them. A profile can be registered with `enabled: false` and `disabled_reason` when a reliable check command is not available. Selecting such a profile stops with its reason.
