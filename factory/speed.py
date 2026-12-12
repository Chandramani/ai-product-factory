"""Work the controller can safely reuse: a per-commit repository map and cached baselines.

Both are built by the controller from the repository at a known commit, never from agent
output, so sharing them between roles does not share any role's reasoning.
"""
import fcntl
import hashlib
import json
import os
import re
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

SOURCE_SUFFIXES = {'.py', '.js', '.mjs', '.cjs', '.ts', '.tsx', '.jsx', '.go', '.rs', '.java', '.kt',
                   '.rb', '.cs', '.php', '.swift', '.scala', '.sh'}
INSTRUCTION_FILES = ('AGENTS.md', 'CLAUDE.md')
DEFINITION = re.compile(r'^(?:export\s+)?(?:async\s+)?(?:pub\s+)?'
                        r'(?:def|class|function|func|fn|interface|type|struct|enum|trait|module)\s+([A-Za-z_][\w]*)')
MAP_LIMIT = 20_000


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def _atomic_write(path, text):
    """Write via a unique temporary file, so concurrent workers never share one."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name + '.', suffix='.tmp')
    try:
        with os.fdopen(fd, 'w') as handle:
            handle.write(text)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


@contextmanager
def _locked(path):
    """An exclusive lock for read-modify-write of a shared state file across workers."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path.with_name(path.name + '.lock'), 'w') as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


def _leading_comment(text):
    """A file's first docstring or comment line, if it starts with one."""
    for line in text.splitlines()[:12]:
        stripped = line.strip()
        if not stripped or stripped.startswith(('#!', '# -*-', '"use strict"', "'use strict'")):
            continue
        for mark in ('"""', "'''", '//', '#', '/*', '*', '--'):
            if stripped.startswith(mark):
                body = stripped[len(mark):].strip().strip('"\'*/').strip()
                return body[:160]
        return ''
    return ''


def repo_map(name, root, commit, profile, files, limit=MAP_LIMIT):
    """A bounded, deterministic overview of one repository at `commit`.

    `files` is the list of tracked paths. Contents are read from `root`, which must be a
    checkout of `commit`. Nothing here comes from a model.
    """
    root = Path(root)
    head = [f'# Repository map: {name} at {commit[:12]}', '',
            'Built by the controller from tracked files at this commit. It is an index, not the '
            'code: read the files you change or judge.', '',
            '## Configured commands', '']
    for kind in ('setup', 'checks', 'evals'):
        for command in profile.get(kind, []):
            shown = ' '.join(command) if isinstance(command, list) else str(command)
            head.append(f'- {kind}: `{shown}`')
    for instruction in INSTRUCTION_FILES:
        path = root / instruction
        if path.is_file():
            head += ['', f'## {instruction}', '', path.read_text(errors='replace')[:3000].rstrip()]
    readme = next((root / n for n in ('README.md', 'README.rst', 'README') if (root / n).is_file()), None)
    if readme:
        head += ['', '## README (opening)', '', readme.read_text(errors='replace')[:1500].rstrip()]
    body = ['', f'## Files ({len(files)} tracked)', '']
    for rel in sorted(files):
        entry = f'- {rel}'
        path = root / rel
        if path.suffix in SOURCE_SUFFIXES and path.is_file() and not path.is_symlink():
            text = path.read_text(errors='replace')
            note = _leading_comment(text)
            names = list(dict.fromkeys(m.group(1) for m in map(DEFINITION.match, text.splitlines()) if m))
            if note:
                entry += f' — {note}'
            if names:
                entry += ' [' + ', '.join(names[:25]) + (', …' if len(names) > 25 else '') + ']'
        body.append(entry)
    text = '\n'.join(head)
    shown = 0
    for line in body:
        if len(text) + len(line) + 1 > limit - 120:
            break
        text += '\n' + line
        shown += 1
    if shown < len(body):
        text += f'\n\n({len(body) - shown} more lines left out to stay within {limit} characters.)'
    return text + '\n'


def cached_repo_map(state, name, root, commit, profile, files, limit=MAP_LIMIT):
    """The map for this repository, commit and profile, built once and then reused."""
    key = _digest({'name': name, 'commit': commit, 'profile': profile, 'limit': limit})[:20]
    path = Path(state) / 'repo-maps' / f'{name}-{commit[:12]}-{key}.md'
    if path.is_file():
        return path.read_text(), True
    text = repo_map(name, root, commit, profile, files, limit)
    try:
        _atomic_write(path, text)
    except OSError:
        pass  # a map that can't be saved is rebuilt next time; never fail a run over it
    return text, False


def baseline_key(name, commit, profile, config):
    """What a baseline result depends on: the commit, the repo's commands and the factory config."""
    relevant = {k: profile.get(k) for k in ('setup', 'checks', 'allow_empty_tests', 'coverage_commands')}
    settings = {k: v for k, v in config.items() if k not in ('repos', 'providers', 'default_provider')}
    return _digest({'name': name, 'commit': commit, 'profile': relevant, 'settings': settings})


class BaselineCache:
    """Passing baselines, keyed by baseline_key, reusable for `hours`. Failures are never stored."""

    def __init__(self, state, hours):
        self.path = Path(state) / 'baseline-cache.json'
        self.hours = hours

    def _entries(self):
        try:
            return json.loads(self.path.read_text())
        except (OSError, ValueError):
            return {}

    def lookup(self, key, now=None):
        if not self.hours or self.hours <= 0:
            return None
        entry = self._entries().get(key)
        now = time.time() if now is None else now
        if entry and now - entry['at'] <= self.hours * 3600:
            return entry
        return None

    def store(self, key, run_id, results, now=None):
        """Remember a passing baseline. Saving is best effort: a cache that can't be written
        only costs time later, so it never fails the run."""
        if not self.hours or self.hours <= 0 or not results or any(r['exit_code'] for r in results):
            return
        now = time.time() if now is None else now
        try:
            with _locked(self.path):  # workers may finish baselines at the same moment
                entries = {k: v for k, v in self._entries().items() if now - v['at'] <= self.hours * 3600}
                entries[key] = {'run': run_id, 'at': now,
                                'checks': [{k: r[k] for k in ('repo', 'kind', 'command', 'exit_code', 'seconds')}
                                           for r in results]}
                _atomic_write(self.path, json.dumps(entries, indent=2) + '\n')
        except OSError:
            pass
