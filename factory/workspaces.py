"""Keep native session ancestry outside the factory's instruction tree."""
import hashlib
import json
import os
import stat
from pathlib import Path
import tempfile

from .agents import FactoryError


def runtime_root(state, config, factory_root):
    state = Path(state)
    configured = config.get('workspace_root')
    pointer = state / 'runtime-location.json'
    if configured:
        candidate = Path(configured).expanduser()
        if candidate.is_symlink():
            raise FactoryError('Runtime root must not be a symlink')
        root = candidate.resolve()
    elif pointer.exists():
        root = Path(json.loads(pointer.read_text())['path'])
        if root.is_symlink() or not root.exists():
            raise FactoryError('Saved runtime root is missing or unsafe; inspect retained worktrees before selecting a new root')
    else:
        root = Path(tempfile.mkdtemp(prefix='ai-product-factory-' + str(os.getuid()) + '-'))
        state.mkdir(parents=True, exist_ok=True)
        pointer.write_text(json.dumps({'path': str(root)}) + '\n')
        pointer.chmod(0o600)
    root = root.resolve()
    factory_root = Path(factory_root).resolve()
    if factory_root == root or factory_root in root.parents:
        raise FactoryError('Native workspaces must be outside the factory repository instruction tree')
    for item in config['repos'].values():
        repo = Path(item['path']).resolve()
        if root == repo or repo in root.parents:
            raise FactoryError('Native workspace root must be outside selected repository roots')
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    metadata = root.stat()
    if metadata.st_uid != os.getuid() or stat.S_IMODE(metadata.st_mode) & 0o077:
        raise FactoryError('Runtime root must be owned by the current user and private (mode 0700)')
    # Fail visibly instead of silently inheriting unrelated project instructions.
    for ancestor in [root, *root.parents]:
        for name in ('AGENTS.md', 'AGENTS.override.md', 'CLAUDE.md'):
            if (ancestor / name).exists():
                raise FactoryError(f'Unrelated ancestor instruction file above runtime workspace: {ancestor / name}')
    return root


def boundary(workspace, paths, config):
    workspace = Path(workspace)
    workspace.mkdir(parents=True, exist_ok=True)
    lines = ['# Selected-repository session boundary', '',
             'Use only the selected repositories and their project instructions below.',
             'The factory repository is not a target. Its test commands and conventions do not apply.',
             'Do not commit, merge, push or change factory policy. The controller owns these operations.',
             'Follow relevant nested instructions inside each selected repo. Native global user policies still apply.', '']
    for repo, path in paths.items():
        lines += [f'## {repo}', f'Working directory: {path}',
                  'Controller-configured commands: ' + repr(config['repos'][repo]['checks'])]
        for name in ('AGENTS.override.md', 'AGENTS.md', 'CLAUDE.md'):
            instruction = path / name
            if instruction.is_file() and not instruction.is_symlink():
                lines += [f'### {repo}/{name}', instruction.read_text()]
    text = '\n'.join(lines) + '\n'
    (workspace / 'AGENTS.md').write_text(text)
    (workspace / 'CLAUDE.md').write_text(text)
    return text


def root_snapshot(workspace, repo_names):
    """Guard controller-owned session files and forbid root-level shadow modules."""
    import re
    workspace = Path(workspace)
    result = {}
    for child in workspace.iterdir():
        if child.name in repo_names or child.name == 'stop-count.json' or re.fullmatch(r'native-(?:PostToolUse|Stop)-[0-9]+', child.name):
            continue
        for file in ([child] if not child.is_dir() or child.is_symlink() else child.rglob('*')):
            relative = file.relative_to(workspace).as_posix()
            if file.is_symlink():
                result[relative] = ('symlink', file.readlink().as_posix())
            elif file.is_file():
                result[relative] = (file.stat().st_mode & 0o777, hashlib.sha256(file.read_bytes()).hexdigest())
    return result
