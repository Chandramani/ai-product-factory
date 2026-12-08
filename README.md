# AI Product Factory

Coordinate your installed **Codex or Claude Code** across isolated local repositories. Native coding tools do the planning, coding, testing, debugging and exploration. A small Python controller manages tickets, workspaces, independent verification, approval and the merge queue.

Use one tool for every role or mix them. **Every role starts in a fresh session**; the builder never reviews its own conversation. Runtime: Python 3.11+, Git, standard library only. MIT licensed.

## Start locally

Authenticate at least one coding CLI in your terminal. From this source checkout:

```bash
python3 -m unittest discover -s tests -v
python3 -m factory demo
python3 -m factory providers --all claude
python3 -m factory run --repos demo --ticket examples/tenant-safe-ticket.md
python3 -m factory show RUN_ID
python3 -m factory merge RUN_ID --accept-risk
```

The demo uses real coding sessions. It creates a separate disposable repo, implements a tenant-scoped document lookup, and runs external acceptance checks for tenant isolation, literal inputs and defensive copies. The test-file change requires explicit risk acknowledgement after review. Nothing is pushed or deployed by these commands.

Alternatively install the CLI with `python3 -m pip install -e .`. Then `factory ...` works without changing to the source directory. Optional screenshots: `python3 -m pip install -e '.[visual]'` and `python3 -m playwright install chromium`.

## Onboard existing repositories

```bash
# Discovery only: prints a proposal, changes nothing in the target.
python3 -m factory init service /path/to/service
# Apply the proposed profile to local factory state only.
python3 -m factory init service /path/to/service --apply
```

Or specify the actual commands yourself:

```bash
python3 -m factory register service /path/to/service \
  --setup 'npm ci' \
  --check 'npm run typecheck' \
  --check 'npm test -- --run' \
  --edit-check 'npm run typecheck' \
  --eval 'python3 /path/to/trusted-evaluations/tool_contracts.py'

python3 -m factory repos
```

Setup runs in every fresh build, inspection and integration checkout. Required checks must pass before implementation; acceptance evaluations run after implementation. `--inspection-check` adds independent probes. `--screenshot` configures visual evidence. All command flags are repeatable. Proposals are unverified until their commands actually pass.

Selected originals must be clean and on attached branches. The factory never stashes local edits or switches original branches. It targets the branches checked out at run start; create your feature branches first. Ignored `.env` files and installed dependencies are not copied. Make setup reproducible; keep production credentials out of checks.

`doctor --repos service` checks installed CLIs and runs checks/evaluations in the original checkout; it does not install dependencies. A real `run` verifies setup in isolated worktrees.

## Choose the native tools

```bash
# A single installed tool is sufficient.
python3 -m factory providers --all codex
python3 -m factory providers --all claude
# Optional per-role overrides:
python3 -m factory providers --builder codex --reviewer claude
```

Roles: `planner`, `builder`, `reviewer`, `approver`. A fresh registry chooses an available tool as its default, with no fixed vendor pipeline. In configuration:

```json
{
  "default_provider": "claude",
  "providers": {"reviewer": "codex"}
}
```

This is an excerpt; keep the rest of your registry. Legacy role keys remain readable. CLI updates preserve compatibility and write explicit overrides. Role instructions can be extended in local `.factory/prompts/ROLE.md`; project conventions live in local `.factory/instructions/NAME.md` or existing repository instruction files.

The factory delegates native tool loops and subagent use to the coding tools. It does not implement model APIs, token memory, tool routing, or a replacement coding agent. The planner/approver have read tools; builder and reviewer can use native shell workflows. Claude uses native automatic approval for shell calls, with permission prompts disabled in headless sessions; blocked commands fail rather than bypassing policy. Codex uses workspace-write for builders and read-only for other roles. No permission, sandbox or hook-trust bypass modes are supported.

## Queue tickets and run in parallel

Ticket files are plain text/Markdown. Include required behavior, affected repos, concrete success/failure cases, compatibility, permissions and non-goals. Store proprietary tickets in local factory state.

```bash
python3 -m factory add --title 'Search validation' \
  --ticket /path/to/local-ticket.md --repos service web \
  --resources service:search/* web:search/*

python3 -m factory add --title 'Follow-up contract' \
  --ticket /path/to/follow-up.md --repos service \
  --depends-on TICKET_ID

python3 -m factory board
python3 -m factory dispatch --workers 3 --limit 5
```

One supervisor owns the SQLite ticket board. Independent worker sessions run in separate worktrees. Declared dependency tickets must be merged before a dependent starts. Overlapping declared resource scopes serialize ownership; disjoint scopes can build concurrently. Empty scopes permit parallel builds, with conflicts handled at integration. Dependencies are explicit; the factory does not pretend to infer every architectural relationship.

## Inspection, approval and the merge queue

Each successful build is committed by the controller and inspected in a **different fresh checkout**. The inspection station reruns setup, required tests, acceptance evaluations and inspection probes; the reviewer can run additional read-only shell checks and must account for every acceptance criterion. The reviewer receives diffs and fresh evidence, not the builder's self-assessment.

The approver is another fresh session. Deterministic rules override its recommendation for protected files and oversized changes. A model cannot override failed checks or grant itself publishing permission.

```bash
python3 -m factory show RUN_ID
python3 -m factory approve TICKET_ID
# Only after reviewing protected-path/size escalations:
python3 -m factory approve TICKET_ID --accept-risk
python3 -m factory drain
```

For explicitly enabled automation:

```bash
python3 -m factory dispatch --workers 3 --auto-merge
# Direct single-ticket equivalent:
python3 -m factory run --repos service --ticket /path/to/ticket.md --auto-merge
```

Automatic merging applies only to changes with passing independent checks/review, no hard escalations, and a MERGE recommendation. The default requires human approval. A REJECT recommendation cannot be approved through the ordinary merge command.

The queue serially prepares changes against current target branches and reruns setup/checks on combined code. If targets advanced, another fresh semantic review checks the combined result. Integration failure stops the queue; resolve/retry/reject the blocked ticket before draining later entries. Another process changing originals causes the operation to stop.

**Multi-repo merging is coordinated, not atomic.** Git has no distributed transaction across repositories. Every completed fast-forward is journaled; `partial_merge` requires manual recovery. The factory never deploys production services.

## Native edit checks and completion gates

Fast `edit_checks` run through native PostToolUse hooks. Native Stop hooks return failed checks to the coding tool for correction, with bounded continuation. The controller independently enforces final quick checks and full release gates, even when a native session exits unexpectedly. It owns commits, so builders never need to commit just to finish a session.

Claude receives hook settings per session. Codex discovers generated hooks in the factory-owned workspace, outside all selected repos. Codex requires its normal **one-time hook review/trust**; the factory does not bypass it. If configured edit hooks need trust, the run stops with instructions:

```bash
python3 -m factory hooks RUN_ID
```

Open Codex in the printed workspace, inspect the definitions with `/hooks`, trust them if appropriate, then retry. Native policy can disable hooks; final controller gates still apply. There is no custom filesystem polling loop.

## Visual evidence

Supply project-specific screenshot commands that write PNGs under `{evidence_dir}`. Capture runs before implementation and after independent inspection; failure or missing PNGs fails the run. Assets are hashed and linked in the local report. For the included demo:

```text
python3 /path/to/ai-product-factory/scripts/capture_demo.py
  --repo {repo} --output {evidence_dir} --name {repo_name}
```

Use the Python environment with Playwright installed. `--channel chrome` can use installed Google Chrome. The demo helper renders a controlled local fixture at desktop and mobile widths; real applications should configure their own screenshot/test script. Capturing screenshots provides evidence; it does not prove visual correctness by itself.

Command placeholders: `{python}`, `{factory_root}`, `{workspace}`, `{repo}`, `{repo_name}`, `{repo_NAME}`, `{evidence_dir}`. Commands are argument arrays, not implicit shell scripts; escape literal braces as `{{`/`}}`. Cross-repo `cross_checks` run from the workspace and can reference all selected repo paths. Keep their scripts outside candidate repos when they are trusted release gates.

## GitHub intake and publishing

```bash
python3 -m factory ingest --github owner/project --label factory --repos service
python3 -m factory listen --github owner/project --repos service --cycles 0
python3 -m factory serve --github owner/project --repos service --workers 3 --cycles 0
```

GitHub CLI authentication is required for these commands. Intake is idempotent by issue identity. Issue bodies cannot change repo selection, policies or publication permissions. `listen` polls only; `serve` also dispatches. Both default to one bounded cycle; `--cycles 0` explicitly runs continuously. `--auto-merge` is an additional explicit opt-in for `serve`.

PR publishing is separate from local merging and requires an explicit GitHub destination for **every** selected repo:

```bash
python3 -m factory publish RUN_ID --github service=owner/service web=owner/web --dry-run
python3 -m factory publish RUN_ID --github service=owner/service web=owner/web
```

Destinations must match the originals' credential-free GitHub origins. Publication pushes candidate branches and creates one draft PR per repo, with check status and the ticket. It does not merge GitHub PRs. Local paths, raw logs and screenshots are not uploaded by default. Only runs still awaiting local approval can publish.

`--upload-evidence` separately authorizes uploading before/after PNGs as release assets and posting their links on the draft PR. Review the screenshots before using it. Work-specific config, prompts, transcripts, the registry and local reports are never included in factory source commits.

## Recovery, measurement and improvement

```bash
python3 -m factory runs
python3 -m factory recover
python3 -m factory reject TICKET_ID --reason 'Add a regression for the missing case'
python3 -m factory retry TICKET_ID
python3 -m factory cleanup RUN_ID
python3 -m factory metrics
python3 -m factory improvements
python3 -m factory improve --title 'Add a contract gate' --detail 'Describe the failure and proposed check'
python3 -m factory resolve IMPROVEMENT_ID --resolution 'Added and verified the regression gate'
```

Recovery reconciles orphaned ticket/run states. Retry starts a fresh bounded run against current bases, preserving previous evidence/branches; it does not silently resume an ambiguous merge. Cleanup removes only clean worktrees and retains commits, branches and evidence. Do not delete state before cleaning its worktrees.

Failures, escalations and rejections create local improvement records. Turn recurring corrections into deterministic tests, native hooks, or reviewed local instructions; resolve the record with the concrete change. The factory never silently edits its own policies.

Metrics track outcomes, rework, elapsed/check/agent time, token usage and reported provider cost. Missing cost data remains unknown; totals are labelled reported cost, not a fabricated estimate. All raw provider output remains local.

## Configuration and privacy

Default state is `.factory/` under the source checkout. `--state-dir` can select another directory **outside all target repos**. Registry commands, SQLite ledger, local instructions, tickets, run evidence, native hook configs and metrics live there. Default `.factory/` state is Git-ignored, as are demo output, credentials and generated artifacts. Keep custom state outside versioned source or add an appropriate local ignore rule.

Read commands such as `board` and `metrics` work while the supervisor runs. Mutations use a controller lock; SQLite records ticket transitions transactionally. The lock coordinates this state directory, not unrelated editors or other factory installations.

Default limits are two build attempts, 500 changed lines and bounded agent/check timeouts. Local configuration can set `agent_timeout`, `check_timeout`, `max_attempts`, `max_diff_lines`, `max_hook_stops` and `max_agent_budget_usd` (Claude-reported budget support). Changing policy invalidates approval for existing runs.

Worktrees are collaboration isolation, not hostile-code sandboxes. Configured scripts execute candidate code in your environment. Claude has native permissions but this controller does not add an OS sandbox to it. Use trusted projects and appropriate development credentials. Claims of correctness are limited by your tests, evaluations, native policies and human review.

## Claude plugin

The optional plugin provides `/factory:init`, `/factory:add`, `/factory:board`, `/factory:run`, `/factory:approve`, `/factory:reject`.

```bash
python3 -m pip install -e .
claude --plugin-dir /path/to/ai-product-factory/plugins/factory
# Or install the plugin from the personal marketplace, using your preferred local/user scope:
# /plugin install factory --marketplace Chandramani/ai-product-factory
```

Skills call the same controller and native tools. They do not add a second coding harness, install project settings automatically, or put factory files into work repos.

## Validation

Run `python3 -m unittest discover -s tests -v`. Tests use real temporary Git repos/worktrees, scripted coding backends for repeatability, and mocked external GitHub calls to avoid publishing project data. Actual installed-tool and browser smoke tests are documented separately in [validation](docs/validation.md). See [architecture](docs/architecture.md) for ownership and boundaries, and [capabilities](docs/capabilities.md) for the implementation/verification checklist.
