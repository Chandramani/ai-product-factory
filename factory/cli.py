"""Thin command surface. Coding tools own coding; the supervisor owns delivery state."""
import argparse
from contextlib import nullcontext
import json
from pathlib import Path
import sys
import signal
import time

from .agents import FactoryError
from .core import Factory, ROOT, git, lock, read, write
from .ledger import Ledger
from .supervisor import Supervisor

ROLES = ('planner', 'test_planner', 'builder', 'tester', 'reviewer', 'approver')


def parser():
    p = argparse.ArgumentParser(description='AI Product Factory: native coding tools, coordinated delivery')
    p.add_argument('--state-dir', default=str(ROOT / '.factory'))
    sub = p.add_subparsers(dest='command', required=True)
    reg = sub.add_parser('register', help='Register local commands without changing the target repo')
    reg.add_argument('name'); reg.add_argument('path')
    for flag in ('check', 'setup', 'eval', 'edit-check', 'inspection-check', 'screenshot'):
        reg.add_argument('--' + flag, action='append', default=[], required=flag == 'check')
    init = sub.add_parser('init', help='Propose commands; --apply writes only local factory state')
    init.add_argument('name'); init.add_argument('path'); init.add_argument('--apply', action='store_true')
    sub.add_parser('repos')
    providers = sub.add_parser('providers', help='One default tool, optional role overrides; all sessions are fresh')
    providers.add_argument('--all', choices=['codex', 'claude'])
    for role in ROLES:
        providers.add_argument('--' + role.replace('_', '-'), dest=role, choices=['codex', 'claude'])
    doctor = sub.add_parser('doctor'); doctor.add_argument('--repos', nargs='+')
    run = sub.add_parser('run'); run.add_argument('--ticket', type=Path, required=True)
    run.add_argument('--repos', nargs='+', required=True); run.add_argument('--auto-merge', action='store_true')
    for name in ('show', 'cleanup', 'merge', 'hooks'):
        cmd = sub.add_parser(name); cmd.add_argument('run_id')
        if name == 'merge': cmd.add_argument('--accept-risk', action='store_true')
    for name in ('runs', 'board', 'metrics', 'events', 'improvements', 'recover', 'drain'):
        sub.add_parser(name)
    add = sub.add_parser('add'); add.add_argument('--title', required=True)
    add.add_argument('--ticket', type=Path, required=True); add.add_argument('--repos', nargs='+', required=True)
    add.add_argument('--depends-on', nargs='*', default=[]); add.add_argument('--resources', nargs='*', default=[])
    add.add_argument('--priority', type=int, default=2)
    dispatch = sub.add_parser('dispatch'); dispatch.add_argument('--workers', type=int, default=2)
    dispatch.add_argument('--limit', type=int); dispatch.add_argument('--auto-merge', action='store_true')
    for name in ('approve', 'reject', 'retry'):
        cmd = sub.add_parser(name); cmd.add_argument('ticket_id')
        if name == 'approve': cmd.add_argument('--accept-risk', action='store_true')
        if name == 'reject': cmd.add_argument('--reason', required=True)
    improve = sub.add_parser('improve'); improve.add_argument('--title', required=True); improve.add_argument('--detail', required=True)
    resolve = sub.add_parser('resolve'); resolve.add_argument('improvement_id'); resolve.add_argument('--resolution', required=True)
    for name in ('ingest', 'listen', 'serve'):
        cmd = sub.add_parser(name); cmd.add_argument('--github', required=True); cmd.add_argument('--repos', nargs='+', required=True)
        cmd.add_argument('--label', default='factory')
        if name != 'ingest':
            cmd.add_argument('--cycles', type=int, default=1, help='0 runs continuously; default is one bounded cycle')
            cmd.add_argument('--poll-seconds', type=float, default=30)
        if name == 'serve':
            cmd.add_argument('--workers', type=int, default=2); cmd.add_argument('--auto-merge', action='store_true')
    publish = sub.add_parser('publish'); publish.add_argument('run_id')
    publish.add_argument('--github', nargs='+', required=True, help='Explicit NAME=owner/repo for every selected repo')
    publish.add_argument('--dry-run', action='store_true'); publish.add_argument('--upload-evidence', action='store_true')
    demo = sub.add_parser('demo'); demo.add_argument('--path', type=Path)
    return p


def output(value):
    print(json.dumps(value, indent=2))


def execute(f, args):
    command = args.command
    if command == 'register':
        import shlex
        f.register(args.name, args.path, args.check, args.eval, args.setup)
        cfg = f.config()
        for flag, key in [('edit_check', 'edit_checks'), ('inspection_check', 'inspection_checks'), ('screenshot', 'screenshots')]:
            cfg['repos'][args.name][key] = [shlex.split(c) for c in getattr(args, flag)]
        write(f.config_path, cfg); output(cfg['repos'][args.name])
    elif command == 'init':
        from .onboarding import apply, propose
        proposal = propose(args.path)
        output(apply(f, args.name, proposal) if args.apply else proposal)
    elif command == 'repos': output(f.config()['repos'])
    elif command == 'providers':
        cfg = f.config()
        if args.all:
            cfg['default_provider'], cfg['providers'] = args.all, {}
            for role in ROLES: cfg.pop(role, None)
        for role in ROLES:
            if getattr(args, role): cfg.setdefault('providers', {})[role] = getattr(args, role)
        write(f.config_path, cfg); output({r: f.provider(cfg, r) for r in ROLES})
    elif command == 'doctor':
        result = f.doctor(args.repos); output(result)
        cfg = f.config()
        if any(c['exit_code'] for c in result['checks']) or any(not result['providers'][f.provider(cfg, r)] for r in ROLES):
            return 1
    elif command == 'run':
        result = f.run(args.ticket.read_text(), args.repos, auto_approve=args.auto_merge)
        if args.auto_merge and result['status'] == 'awaiting_approval' and result.get('approval', {}).get('decision') == 'MERGE' and not result['risks']:
            result = f.merge(result['id'])
        output({'id': result['id'], 'status': result['status'], 'error': result.get('error'),
                'report': str(f.state / 'runs' / result['id'] / 'report.md')})
        if result['status'] not in ('awaiting_approval', 'merged'): return 1
    elif command == 'show':
        run = f.load_run(args.run_id); print((f.state / 'runs' / run['id'] / 'report.md').read_text())
    elif command == 'hooks':
        run = f.load_run(args.run_id)
        workspace = Path(run.get('workspace', f.state / 'runs' / run['id'] / 'workspace'))
        print(f'Native Codex hooks: {workspace / ".codex/hooks.json"}\nOpen Codex in {workspace}, run /hooks, inspect and trust the factory definitions, then retry the ticket. No trust bypass is used.')
    elif command == 'cleanup': output(f.cleanup(args.run_id))
    elif command == 'merge': output(f.merge(args.run_id, args.accept_risk))
    elif command == 'runs':
        output([{'id': r['id'], 'status': r['status']} for p in sorted((f.state / 'runs').glob('*/run.json')) for r in [read(p)]])
    elif command in ('board', 'metrics', 'events', 'improvements'):
        output(getattr(Ledger(f.state), command)())
    elif command == 'add':
        output(Supervisor(f).add(args.title, args.ticket.read_text(), args.repos, args.depends_on, args.resources, args.priority))
    elif command == 'dispatch': output(Supervisor(f).dispatch(args.workers, args.limit, args.auto_merge))
    elif command == 'approve': output(Supervisor(f).approve(args.ticket_id, args.accept_risk))
    elif command == 'reject': output(Supervisor(f).reject(args.ticket_id, args.reason))
    elif command == 'retry': output(Supervisor(f).retry(args.ticket_id))
    elif command == 'recover': output(Supervisor(f).recover())
    elif command == 'drain': output(Supervisor(f).drain())
    elif command == 'improve': output({'id': Ledger(f.state).improve(args.title, args.detail)})
    elif command == 'resolve': Ledger(f.state).resolve(args.improvement_id, args.resolution); output({'resolved': args.improvement_id})
    elif command == 'ingest':
        from .github import ingest
        output(ingest(Supervisor(f), args.github, args.repos, args.label))
    elif command == 'publish':
        from .github import publish, publish_evidence
        mappings = {}
        for value in args.github:
            if '=' not in value: raise FactoryError('Use NAME=owner/repo')
            name, target = value.split('=', 1)
            if name in mappings: raise FactoryError('Duplicate repository mapping')
            mappings[name] = target
        if args.dry_run and args.upload_evidence: raise FactoryError('Dry run cannot upload evidence')
        output(publish(f, args.run_id, mappings, args.dry_run))
        if args.upload_evidence: output(publish_evidence(f, args.run_id, mappings))
    elif command == 'demo':
        import shutil
        path = args.path.resolve() if args.path else f.state.parent / (f.state.name + '-demo')
        if path.exists() or path == f.state or path in f.state.parents or f.state in path.parents:
            raise FactoryError('Choose a fresh demo path outside state')
        shutil.copytree(ROOT / 'examples/support-agent', path, ignore=shutil.ignore_patterns('__pycache__'))
        git(path, 'init', '-b', 'main'); git(path, 'add', '.')
        git(path, '-c', 'user.name=AI Product Factory', '-c', 'user.email=factory@localhost', 'commit', '-m', 'Initialize demo')
        f.register('demo', path, ['{python} -m unittest discover -s tests -v'], ['{python} {factory_root}/evaluations/support_agent.py'])
        output({'path': str(path), 'ticket': str(ROOT / 'examples/tenant-safe-ticket.md')})
    return 0


def main():
    args = parser().parse_args()
    def interrupt(signum, frame):
        from .agents import stop_processes
        stop_processes()
        raise KeyboardInterrupt
    signal.signal(signal.SIGINT, interrupt)
    f = Factory(args.state_dir, progress=lambda m: print(m, file=sys.stderr, flush=True))
    read_only = {'repos', 'show', 'runs', 'board', 'metrics', 'events', 'improvements', 'hooks'}
    try:
        if args.command in ('listen', 'serve'):
            from .github import ingest
            if args.cycles < 0 or args.poll_seconds < 1: raise FactoryError('Use nonnegative cycles and polling >= 1 second')
            cycle = 0
            while args.cycles == 0 or cycle < args.cycles:
                with lock(f.state):
                    supervisor = Supervisor(f)
                    output(ingest(supervisor, args.github, args.repos, args.label))
                    if args.command == 'serve':
                        supervisor.recover()
                        output(supervisor.dispatch(args.workers, auto_merge=args.auto_merge))
                cycle += 1
                if args.cycles == 0 or cycle < args.cycles: time.sleep(args.poll_seconds)
            return
        with nullcontext() if args.command in read_only else lock(f.state):
            result = execute(f, args)
        if result: raise SystemExit(result)
    except (FactoryError, OSError, ValueError, KeyError) as exc:
        print(f'factory: {exc}', file=sys.stderr); raise SystemExit(1)
    except KeyboardInterrupt:
        print('Interrupted. Evidence retained; use recover before retrying queued work.', file=sys.stderr)
        raise SystemExit(130)


if __name__ == '__main__': main()
