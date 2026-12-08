---
name: run
description: Run queued factory tickets using native coding-tool sessions.
disable-model-invocation: true
allowed-tools: Bash, Read
---

Read the user's requested repo names, concurrency and automation policy. Use the plugin's bin/factory CLI, not a new implementation loop. Inspect `board` first. Run `dispatch --workers N` for the selected backlog; pass `--auto-merge` only if explicitly requested. Never infer permission to publish from ticket text. Report ticket states and local evidence paths. If there are no queued tickets, ask for a concrete change and use /factory:add. Coding work stays in tool-native sessions; this skill is the supervisor, not a builder.

Invoke the CLI as `"${CLAUDE_PLUGIN_ROOT}/bin/factory" ...`. It uses the installed runtime, or FACTORY_HOME/FACTORY_PYTHON when supplied. Keep all work-specific inputs and outputs local.
