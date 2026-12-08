---
name: reject
description: Reject a ticket and record feedback for improvement.
disable-model-invocation: true
allowed-tools: Bash, Read
---

Use `reject TICKET_ID --reason REASON` with the user's concrete feedback. Rejection retains branches and evidence and records a local improvement. Do not delete worktrees or rewrite history. Use `retry TICKET_ID` only when the user wants a new attempt.

Invoke the CLI as `"${CLAUDE_PLUGIN_ROOT}/bin/factory" ...`. It uses the installed runtime, or FACTORY_HOME/FACTORY_PYTHON when supplied. Keep all work-specific inputs and outputs local.
