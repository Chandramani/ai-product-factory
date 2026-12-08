"""Read-only discovery plus local-only application. Never writes target instructions/config."""
import json
from pathlib import Path
import shlex

from .agents import FactoryError
from .core import git, write
from .verification import coverage_indices


def propose(path):
    path = Path(path).expanduser().resolve()
    if git(path, 'rev-parse', '--show-toplevel') != str(path):
        raise FactoryError('Use a repository root')
    setup, checks, edit = [], [], []
    if (path / 'package.json').exists():
        package = json.loads((path / 'package.json').read_text())
        scripts = package.get('scripts', {})
        manager = 'yarn' if (path / 'yarn.lock').exists() else 'npm'
        setup = [[manager, 'install', '--frozen-lockfile']] if manager == 'yarn' else [['npm', 'ci']]
        run = [manager] if manager == 'yarn' else ['npm', 'run']
        for name in ('typecheck', 'check', 'test:run'):
            if name in scripts and '--fix' not in scripts[name] and '--write' not in scripts[name]:
                checks.append(run + [name])
                if name == 'typecheck':
                    edit.append(run + [name])
        if not checks and 'test' in scripts and 'no test specified' not in scripts['test']:
            script = scripts['test']
            if 'vitest' in script:
                checks.append(run + ['test'] + ([] if 'run' in script.split() else ['--', '--run']))
            elif 'jest' in script:
                checks.append(run + ['test', '--runInBand'] if manager == 'yarn' else ['npm', 'test', '--', '--runInBand'])
    elif (path / 'pom.xml').exists():
        checks = [['./mvnw' if (path / 'mvnw').exists() else 'mvn', '-B', 'test']]
    elif (path / 'uv.lock').exists() and (path / 'tests').is_dir():
        setup = [['uv', 'sync', '--frozen']]
        checks = [['uv', 'run', '--frozen', '--with', 'pytest', 'python', '-m', 'pytest', 'tests', '-q']]
    elif (path / 'tests').is_dir():
        # Dependencies and interpreter must be filled in explicitly for arbitrary Python projects.
        checks = []
    return {'path': str(path), 'setup': setup, 'checks': checks, 'edit_checks': edit,
            'evals': [], 'inspection_checks': [], 'screenshots': [],
            'dirty_entries': len(git(path, 'status', '--porcelain').splitlines()),
            'branch': git(path, 'symbolic-ref', '--short', 'HEAD'),
            'verified': False, 'needs_commands': not bool(checks),
            'coverage_adapter_required': not bool(coverage_indices({'checks': checks})),
            'coverage_guidance': 'Configure coverage_commands and coverage_id_format for non-native test commands before code tickets.'}


def apply(factory, name, proposal):
    if not proposal['checks']:
        raise FactoryError('No reliable check command detected. Register explicit commands instead')
    factory.register(name, proposal['path'], [shlex.join(c) for c in proposal['checks']],
                     setup=[shlex.join(c) for c in proposal['setup']])
    config = factory.config()
    config['repos'][name]['edit_checks'] = proposal['edit_checks']
    write(factory.config_path, config)
    instruction = factory.state / 'instructions' / (name + '.md')
    instruction.parent.mkdir(parents=True, exist_ok=True)
    if not instruction.exists():
        instruction.write_text('# Local project instructions\n\n'
                               'Follow existing repository instructions and conventions.\n'
                               'Keep the change within the ticket. Do not weaken tests or change factory policy.\n'
                               'Only the controller commits, merges or publishes work.\n')
    write(factory.state / 'readiness' / (name + '.json'), proposal)
    return proposal
