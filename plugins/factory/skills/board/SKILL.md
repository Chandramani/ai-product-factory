---
name: board
description: Show the durable factory ticket board and evidence.
disable-model-invocation: true
allowed-tools: Bash, Read
---

Run `board`, and use `show RUN_ID` when details are requested. Report ready, blocked dependency, building, awaiting approval, approved, merged and failure states. Do not modify status files directly. Read commands may run while workers are active.

Invoke the CLI as `"${CLAUDE_PLUGIN_ROOT}/bin/factory" ...`. It uses the installed runtime, or FACTORY_HOME/FACTORY_PYTHON when supplied. Keep all work-specific inputs and outputs local.
