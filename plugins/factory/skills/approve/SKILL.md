---
name: approve
description: Approve checked work and optionally drain the merge queue.
disable-model-invocation: true
allowed-tools: Bash, Read
---

Inspect the ticket's report, actual diffs and independent evidence. Use `approve TICKET_ID`; pass `--accept-risk` only after the user has inspected and authorized protected-path/size escalations. Approval queues the ticket; `drain` integrates it after explicit instruction. Do not change check results or force merges. Publishing to GitHub is a separate explicit action.

Invoke the CLI as `"${CLAUDE_PLUGIN_ROOT}/bin/factory" ...`. It uses the installed runtime, or FACTORY_HOME/FACTORY_PYTHON when supplied. Keep all work-specific inputs and outputs local.
