"""Native CLI adapters. No SDK, API key handling, or permission bypass flags."""
import json
import os
import re
from pathlib import Path
import signal
import shlex
import sys
import time
import threading
import subprocess
import tempfile


from .errors import FactoryError
from .verification import DISPOSITIONS, CRITERION_ID


_process_lock = threading.RLock()
_processes = set()
_cancelled = threading.Event()


def stop_processes():
    """Stop only subprocess groups launched by this controller, never unrelated tools."""
    _cancelled.set()
    with _process_lock:
        processes = list(_processes)
    for proc in processes:
        try:
            os.killpg(proc.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass


def process(argv, cwd, timeout=600, stdin=None):
    """Bound execution time, including child processes, and retain diagnostics."""
    if _cancelled.is_set():
        raise FactoryError('Controller execution was cancelled')
    proc = subprocess.Popen(argv, cwd=cwd, stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            text=True, start_new_session=True)
    with _process_lock:
        _processes.add(proc)
    try:
        try:
            out, err = proc.communicate(stdin, timeout=timeout)
        except (subprocess.TimeoutExpired, KeyboardInterrupt):
            try:
                os.killpg(proc.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            try:
                proc.communicate(timeout=3)
            except subprocess.TimeoutExpired:
                os.killpg(proc.pid, signal.SIGKILL)
                proc.communicate()
            raise FactoryError(f"Command interrupted or exceeded {timeout}s: {argv[0]}")
        return proc.returncode, out, err
    finally:
        with _process_lock:
            _processes.discard(proc)


PLAN = {
    "type": "object", "additionalProperties": False,
    "properties": {
        "summary": {"type": "string"},
        "change_summary": {"type": "string", "minLength": 1},
        "criteria": {"type": "array", "minItems": 1, "items": {"type": "string"}},
        "risks": {"type": "array", "items": {"type": "string"}},
        "needs_clarification": {"type": "boolean"},
    },
    "required": ["summary", "change_summary", "criteria", "risks", "needs_clarification"],
}
REVIEW = {
    "type": "object", "additionalProperties": False,
    "properties": {
        "verdict": {"type": "string", "enum": ["PASS", "FAIL"]},
        "criteria": {"type": "array", "minItems": 1, "items": {
            "type": "object", "additionalProperties": False,
            "properties": {"criterion_id": CRITERION_ID, "met": {"type": "boolean"},
                           "evidence": {"type": "string"}},
            "required": ["criterion_id", "met", "evidence"],
        }},
        "blocking_findings": {"type": "array", "items": {"type": "string"}},
        "actionable_findings": {"type": "array", "items": {"type": "string", "minLength": 1}},
        "information": {"type": "array", "items": {"type": "string", "minLength": 1}},
        "rework_checks": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "properties": {"note": {"type": "string", "minLength": 1}, "resolved": {"type": "boolean"},
                           "evidence": {"type": "string", "minLength": 1}},
            "required": ["note", "resolved", "evidence"]}},
    },
    "required": ["verdict", "criteria", "blocking_findings", "actionable_findings", "information", "rework_checks"],
}


APPROVAL = {
    'type': 'object', 'additionalProperties': False,
    'properties': {'decision': {'type': 'string', 'enum': ['MERGE', 'HUMAN', 'REJECT']},
                   'reason': {'type': 'string'}, 'note_dispositions': DISPOSITIONS},
    'required': ['decision', 'reason', 'note_dispositions'],
}


def aggregate_metrics(directory):
    sessions = []
    directory = Path(directory)
    files = set(directory.glob('*.metrics.json'))
    for pattern in ('planning/*.metrics.json', 'test-planning/*.metrics.json', 'attempt-*/*.metrics.json', 'integration-*/review/*.metrics.json'):
        files.update(directory.glob(pattern))
    for file in sorted(files):
        try:
            sessions.append(json.loads(file.read_text()))
        except (OSError, ValueError):
            continue
    known_costs = [s['cost_usd'] for s in sessions if isinstance(s.get('cost_usd'), (int, float))]
    return {'sessions': len(sessions), 'agent_seconds': round(sum(s.get('seconds', 0) for s in sessions), 3),
            'input_tokens': sum(s.get('input_tokens', 0) for s in sessions),
            'output_tokens': sum(s.get('output_tokens', 0) for s in sessions),
            'reported_cost_subtotal_usd': round(sum(known_costs), 6) if known_costs else None,
            'cost_complete': bool(sessions) and len(known_costs) == len(sessions),
            'sessions_with_cost': len(known_costs), 'sessions_without_cost': len(sessions) - len(known_costs),
            'unknown_cost_sessions': [{'role': s.get('role', 'unknown'), 'provider': s.get('provider', 'unknown')} for s in sessions if s.get('cost_usd') is None],
            'cost_label': 'Provider-reported subtotal; incomplete when sessions have unknown cost; not an actual bill'}


class CLIBackend:
    def __init__(self, name, timeout=600):
        if name not in ("codex", "claude"):
            raise FactoryError("Provider must be codex or claude")
        self.name, self.timeout = name, timeout
        # Only the builder may keep and resume its own session (see Factory.agent); every
        # other role is ephemeral, so no role ever sees another role's conversation.
        self.keep_session = False
        self.resume_session = None
        self.session_id = None

    def run(self, role, prompt, cwd, artifacts, schema=None):
        started = time.monotonic()
        wall_started = time.time()
        artifacts = Path(artifacts)
        artifacts.mkdir(parents=True, exist_ok=True)
        (artifacts / f"{role}.prompt.txt").write_text(prompt)
        if self.name == "codex":
            with tempfile.TemporaryDirectory(prefix="factory-schema-") as td:
                result = artifacts / f"{role}.result.txt"
                sandbox = "workspace-write" if role in ("builder", "tester") else "read-only"
                if self.resume_session:
                    # `exec resume` has no --sandbox flag; pin the sandbox through config instead of
                    # inheriting whatever the user's own Codex config says.
                    argv = ["codex", "exec", "resume", self.resume_session, "--json", "--skip-git-repo-check",
                            "-c", f'sandbox_mode="{sandbox}"', "--output-last-message", str(result)]
                else:
                    argv = ["codex", "exec", "--json", "--skip-git-repo-check", "--color", "never",
                            "--sandbox", sandbox, "--output-last-message", str(result)]
                    if not self.keep_session:
                        argv.insert(3, "--ephemeral")
                if schema:
                    path = Path(td) / "schema.json"
                    path.write_text(json.dumps(schema))
                    argv += ["--output-schema", str(path)]
                code, out, err = process(argv + ["-"], cwd, self.timeout, prompt)
                answer = result.read_text() if result.exists() else ""
        else:
            tools = ("Read,Glob,Grep,Edit,Write,Bash,Agent" if role in ("builder", "tester") else
                     "Read,Glob,Grep,Bash" if role in ("reviewer", "test_planner") else "Read,Glob,Grep")
            persistence = (["--resume", self.resume_session] if self.resume_session else
                           [] if self.keep_session else ["--no-session-persistence"])
            argv = ["claude", "-p", "--output-format", "json", *persistence,
                    "--tools", tools, "--allowedTools", tools.replace(',Bash', ''),
                    "--permission-mode", getattr(self, 'permission_mode', 'auto' if role in ('builder', 'tester', 'test_planner', 'reviewer') else 'dontAsk'),
                    "--permission-prompts", "none",
                    "--strict-mcp-config", "--mcp-config", '{"mcpServers":{}}',
                    "--setting-sources", ""]
            hook_config = artifacts / 'hook-config.json'
            if role in ('builder', 'tester') and hook_config.exists():
                from .hooks import settings
                argv += ['--settings', json.dumps(settings(min(self.timeout, 300)))]
            if getattr(self, 'budget_usd', None):
                argv += ['--max-budget-usd', str(self.budget_usd)]
            if schema:
                argv += ["--json-schema", json.dumps(schema)]
            code, out, err = process(argv, cwd, self.timeout, prompt)
            try:
                envelope = json.loads(out)
                if envelope.get("is_error"):
                    code = code or 1
                answer = json.dumps(envelope["structured_output"]) if schema else envelope.get("result", "")
            except (ValueError, KeyError, TypeError):
                answer = ""
        if role in ('builder', 'tester') and (artifacts / 'hook-config.json').exists():
            hook_data = json.loads((artifacts / 'hook-config.json').read_text())
            if any(r.get('edit_checks') for r in hook_data['repos'].values()):
                receipts = []
                for file in Path(cwd).glob('native-PostToolUse-*/receipt.json'):
                    receipt = json.loads(file.read_text())
                    if receipt['at'] >= wall_started:
                        receipts.append(receipt)
                if not receipts:
                    code = code or 1
                    err += '\nNative edit checks produced no execution receipts. Review native hooks/settings (Codex: /hooks), then retry.\n'
        usage = {}
        cost = None
        if self.name == 'claude':
            try:
                data = json.loads(out)
                usage, cost = data.get('usage', {}), data.get('total_cost_usd')
                self.session_id = data.get('session_id') if (self.keep_session or self.resume_session) else None
            except (ValueError, AttributeError):
                pass
        else:
            for line in out.splitlines():
                try:
                    event = json.loads(line)
                    if event.get('type') == 'turn.completed':
                        usage = event.get('usage', {})
                    elif event.get('type') == 'thread.started' and (self.keep_session or self.resume_session):
                        self.session_id = event.get('thread_id')
                except (ValueError, AttributeError):
                    continue
        metrics = {'provider': self.name, 'role': role, 'seconds': round(time.monotonic() - started, 3),
                   'input_tokens': usage.get('input_tokens', 0) + (usage.get('cache_read_input_tokens', 0) + usage.get('cache_creation_input_tokens', 0) if self.name == 'claude' else 0),
                   'cached_input_tokens': usage.get('cache_read_input_tokens', usage.get('cached_input_tokens', 0)),
                   'output_tokens': usage.get('output_tokens', 0),
                   'cost_usd': cost, 'exit_code': code,
                   'session': 'resumed' if self.resume_session else 'fresh'}
        (artifacts / f'{role}.metrics.json').write_text(json.dumps(metrics, indent=2) + '\n')
        (artifacts / f"{role}.stdout.txt").write_text(out)
        (artifacts / f"{role}.stderr.txt").write_text(err)
        if code or not answer:
            raise FactoryError(f"{self.name} {role} failed; see {artifacts}")
        if not schema:
            return answer
        try:
            value = json.loads(answer)
            validate(value, schema)
            return value
        except (ValueError, TypeError, KeyError) as exc:
            raise FactoryError(f"Invalid {role} response: {exc}") from exc


def validate(value, schema):
    """Validate the small closed JSON schemas used by the protocol, fail closed."""
    kind = schema["type"]
    types = {"object": dict, "array": list, "string": str, "boolean": bool, "integer": int}
    if not isinstance(value, types[kind]) or (kind == 'integer' and type(value) is not int):
        raise ValueError(f"Expected {kind}")
    if kind == 'integer' and value < schema.get('minimum', value):
        raise ValueError('Integer below minimum')
    if kind == "string" and len(value.strip()) < schema.get("minLength", 0):
        raise ValueError("Required text must not be empty")
    if kind == "string" and "pattern" in schema and not re.fullmatch(schema["pattern"], value):
        raise ValueError(f"Invalid criterion ID {value!r}: expected {schema['pattern']}")
    if "enum" in schema and value not in schema["enum"]:
        raise ValueError("Unexpected enum value")
    if kind == "object":
        if set(value) != set(schema["required"]):
            raise ValueError("Missing or unexpected fields")
        for key, item in value.items():
            validate(item, schema["properties"][key])
    if kind == "array":
        if len(value) < schema.get("minItems", 0):
            if "criterion_id" in schema.get("items", {}).get("properties", {}):
                raise ValueError("Missing criterion ID C1")
            raise ValueError("Empty required array")
        for item in value:
            validate(item, schema["items"])
