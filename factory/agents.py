"""Native CLI adapters. No SDK, API key handling, or permission bypass flags."""
import json
import os
from pathlib import Path
import signal
import subprocess
import tempfile


class FactoryError(RuntimeError):
    pass


def process(argv, cwd, timeout=600, stdin=None):
    """Bound execution time, including child processes, and retain diagnostics."""
    proc = subprocess.Popen(argv, cwd=cwd, stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            text=True, start_new_session=True)
    try:
        out, err = proc.communicate(stdin, timeout=timeout)
    except (subprocess.TimeoutExpired, KeyboardInterrupt):
        os.killpg(proc.pid, signal.SIGTERM)
        try:
            proc.communicate(timeout=3)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.communicate()
        raise FactoryError(f"Command interrupted or exceeded {timeout}s: {argv[0]}")
    return proc.returncode, out, err


PLAN = {
    "type": "object", "additionalProperties": False,
    "properties": {
        "summary": {"type": "string"},
        "criteria": {"type": "array", "minItems": 1, "items": {"type": "string"}},
        "risks": {"type": "array", "items": {"type": "string"}},
        "needs_clarification": {"type": "boolean"},
    },
    "required": ["summary", "criteria", "risks", "needs_clarification"],
}
REVIEW = {
    "type": "object", "additionalProperties": False,
    "properties": {
        "verdict": {"type": "string", "enum": ["PASS", "FAIL"]},
        "criteria": {"type": "array", "minItems": 1, "items": {
            "type": "object", "additionalProperties": False,
            "properties": {"criterion": {"type": "string"}, "met": {"type": "boolean"},
                           "evidence": {"type": "string"}},
            "required": ["criterion", "met", "evidence"],
        }},
        "blocking_findings": {"type": "array", "items": {"type": "string"}},
        "notes": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["verdict", "criteria", "blocking_findings", "notes"],
}


class CLIBackend:
    def __init__(self, name, timeout=600):
        if name not in ("codex", "claude"):
            raise FactoryError("Provider must be codex or claude")
        self.name, self.timeout = name, timeout

    def run(self, role, prompt, cwd, artifacts, schema=None):
        artifacts = Path(artifacts)
        artifacts.mkdir(parents=True, exist_ok=True)
        (artifacts / f"{role}.prompt.txt").write_text(prompt)
        if self.name == "codex":
            with tempfile.TemporaryDirectory(prefix="factory-schema-") as td:
                result = artifacts / f"{role}.result.txt"
                argv = ["codex", "exec", "--ephemeral", "--skip-git-repo-check", "--color", "never",
                        "--sandbox", "workspace-write" if role == "builder" else "read-only",
                        "--output-last-message", str(result)]
                if schema:
                    path = Path(td) / "schema.json"
                    path.write_text(json.dumps(schema))
                    argv += ["--output-schema", str(path)]
                code, out, err = process(argv + ["-"], cwd, self.timeout, prompt)
                answer = result.read_text() if result.exists() else ""
        else:
            tools = "Read,Glob,Grep,Edit,Write" if role == "builder" else "Read,Glob,Grep"
            argv = ["claude", "-p", "--output-format", "json", "--no-session-persistence",
                    "--tools", tools, "--allowedTools", tools, "--permission-mode", "dontAsk",
                    "--strict-mcp-config", "--mcp-config", '{"mcpServers":{}}',
                    "--setting-sources", ""]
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
    types = {"object": dict, "array": list, "string": str, "boolean": bool}
    if not isinstance(value, types[kind]):
        raise ValueError(f"Expected {kind}")
    if "enum" in schema and value not in schema["enum"]:
        raise ValueError("Unexpected enum value")
    if kind == "object":
        if set(value) != set(schema["required"]):
            raise ValueError("Missing or unexpected fields")
        for key, item in value.items():
            validate(item, schema["properties"][key])
    if kind == "array":
        if len(value) < schema.get("minItems", 0):
            raise ValueError("Empty required array")
        for item in value:
            validate(item, schema["items"])
