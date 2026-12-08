"""Small native hook bridge; coding tools own edit/test loops and continuation."""
import json
from pathlib import Path
import time




def native_hook(config_path, event):
    """Claude PostToolUse/Stop bridge. Exit 2 gives failed checks back to the builder."""
    from .core import Factory, read, write
    config_path = Path(config_path)
    data = read(config_path)
    kind = event.get('hook_event_name', 'PostToolUse')
    counter_path = config_path.parent / 'stop-count.json'
    count = read(counter_path)['count'] if counter_path.exists() else 0
    if kind == 'Stop':
        count += 1
        write(counter_path, {'count': count})
        if count > data['max_stops']:
            # Let the CLI finish; the controller's final gate still fails closed.
            return 0
    repos = {n: {**r, 'checks': r.get('checks' if kind == 'Stop' else 'edit_checks', []), 'evals': []}
             for n, r in data['repos'].items() if r.get('checks' if kind == 'Stop' else 'edit_checks')}
    if not repos:
        return 0
    factory = Factory(data['state'])
    paths = {n: Path(p) for n, p in data['paths'].items()}
    destination = config_path.parent / f'native-{kind}-{time.time_ns()}'
    result = factory.checks({**data['config'], 'cross_checks': []}, repos, paths, destination)
    failures = [c for c in result if c['exit_code']]
    write(destination / 'receipt.json', {'event': kind, 'at': time.time(), 'tool': event.get('tool_name'),
                                       'checks': result, 'passed': not failures})
    if failures:
        import sys
        print('Factory gate failed. Fix the code without weakening checks:\n' + '\n'.join(Path(c['log']).read_text()[-6000:] for c in failures), file=sys.stderr)
        return 2
    return 0


def settings(timeout=300):
    import shlex
    import sys
    command = shlex.join([sys.executable, str(Path(__file__).resolve().parent / 'hook_entry.py')])
    return {'hooks': {
        'PostToolUse': [{'matcher': 'Edit|Write|apply_patch|Bash', 'hooks': [{'type': 'command', 'command': command, 'timeout': timeout}]}],
        'Stop': [{'hooks': [{'type': 'command', 'command': command, 'timeout': timeout}]}],
    }}


def toml_inline(value):
    if isinstance(value, dict):
        return '{' + ','.join(json.dumps(k) + '=' + toml_inline(v) for k,v in value.items()) + '}'
    if isinstance(value, list):
        return '[' + ','.join(toml_inline(v) for v in value) + ']'
    return json.dumps(value)
