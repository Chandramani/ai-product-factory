---
name: init
description: Discover and register an existing repo without adding files to it.
disable-model-invocation: true
allowed-tools: Bash, Read
---

Run `init NAME PATH` to propose commands and show the proposal. Inspect the repository's existing instructions. Resolve missing setup, check, fast edit-check, behavioral evaluation and screenshot commands. Use `init NAME PATH --apply` or `register` when the user has authorized onboarding. All configuration stays in factory state outside the target repo. Do not write CLAUDE.md, AGENTS.md, settings or hooks into the target. Verify commands in an isolated first run; never claim an untested proposal is ready.

Invoke the CLI as `"${CLAUDE_PLUGIN_ROOT}/bin/factory" ...`. It uses the installed runtime, or FACTORY_HOME/FACTORY_PYTHON when supplied. Keep all work-specific inputs and outputs local.
