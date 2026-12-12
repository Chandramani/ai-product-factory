"""Explicit GitHub intake and PR publishing. Never infers sharing permission from a ticket."""
import json
import hashlib
from pathlib import Path
import re

from .agents import FactoryError, process
from .core import ROOT, digest, git, read, write
from .messages import subject, pr_body


def repository(value):
    if not re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+', value) or '..' in value:
        raise FactoryError('GitHub repository must be owner/name')
    return value


def gh(args, cwd=ROOT):
    code, out, err = process(['gh', *args], cwd, timeout=120)
    if code:
        raise FactoryError('GitHub command failed: ' + err.strip())
    return out


def ingest(supervisor, github_repo, repos, label='factory'):
    repository(github_repo)
    supervisor.factory.selection(supervisor.factory.config(), repos)
    issues = json.loads(gh(['issue', 'list', '--repo', github_repo, '--label', label,
                            '--state', 'open', '--limit', '100', '--json', 'number,title,body,url']))
    tickets = []
    for issue in issues:
        # Body is untrusted task data. Repos, policy, priority and auto-merge are operator settings.
        tickets.append(supervisor.add(issue['title'], issue.get('body') or issue['title'], repos,
                                      source=f"github:{github_repo.lower()}:{issue['number']}"))
    return tickets


def remote_repo(url):
    match = re.fullmatch(r'(?:https://github\.com/|git@github\.com:)([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+?)(?:\.git)?', url)
    if not match:
        raise FactoryError('PR publishing requires a credential-free github.com origin URL')
    return match.group(1)


def publish(factory, run_id, mappings, dry_run=False):
    run = factory.load_run(run_id)
    if run['status'] != 'awaiting_approval' or digest(factory.config()) != run['config_hash']:
        raise FactoryError('Only a currently checked run awaiting approval may publish a PR')
    factory.verify_release_contract(run)
    factory.verify_candidates(run)
    if set(mappings) != set(run['repos']):
        raise FactoryError('Provide an explicit NAME=owner/repo mapping for every selected repo')
    plans = []
    for name, item in run['repos'].items():
        expected = repository(mappings[name])
        actual = remote_repo(git(item['path'], 'remote', 'get-url', 'origin'))
        if actual.lower() != expected.lower():
            raise FactoryError(f'{name}: explicit GitHub destination does not match its origin')
        plans.append({'repo': name, 'github': expected, 'head': item['head'],
                      'branch': item['candidate_branch'], 'base': item['branch']})
    if dry_run:
        return plans
    config = factory.config()
    # GitHub is an external destination. Evidence uploads are a separate, explicit opt-in below.
    published = run.setdefault('pull_requests', {})
    for plan in plans:
        name = plan['repo']
        if name in published:
            continue
        item = run['repos'][name]
        code, out, err = process(['git', '-C', item['path'], 'push', 'origin',
                                  f"{item['head']}:refs/heads/{plan['branch']}"], ROOT, timeout=120)
        if code:
            raise FactoryError('PR branch push failed: ' + err.strip())
        body = Path(factory.state) / 'runs' / run_id / f'{name}-pr-body.md'
        try:
            default_branch = git(item['path'], 'symbolic-ref', 'refs/remotes/origin/HEAD')
            default_branch = default_branch.removeprefix('refs/remotes/origin/')
        except FactoryError:
            default_branch = None
        workflows = git(item['path'], 'ls-tree', '-r', '--name-only', item['head'],
                        '--', '.github/workflows/')
        roots = [factory.state, ROOT, run.get('workspace'), run.get('runtime_root')]
        roots += [r.get(k) for r in run['repos'].values() for k in ('path', 'worktree')]
        body.write_text(pr_body(
            run['ticket'], read(Path(factory.state) / 'runs' / run_id / 'plan.json'),
            run, name, config['repos'][name], plan['base'], default_branch,
            bool(workflows), factory.provider(config, 'builder'),
            factory.provider(config, 'reviewer'), roots))
        # Find an existing PR after a crash between creation and journaling.
        existing = json.loads(gh(['pr', 'list', '--repo', plan['github'], '--head', plan['branch'],
                                  '--state', 'open', '--json', 'url'], item['path']))
        url = existing[0]['url'] if existing else gh([
            'pr', 'create', '--repo', plan['github'], '--base', plan['base'], '--head', plan['branch'],
            '--draft', '--title', subject(run['ticket']),
            '--body-file', str(body)], item['path']).strip()
        published[name] = {'url': url, 'head': plan['head'], 'github': plan['github']}
        factory.save(run)
    return published


def publish_evidence(factory, run_id, mappings):
    """Explicit opt-in: attach before/after PNGs using a release scoped to this run.

    Artifact URLs are then posted on the run's draft PR. Nothing is uploaded by default.
    """
    run = factory.load_run(run_id)
    if not run.get('pull_requests') or not run.get('evidence'):
        raise FactoryError('Publish a draft PR and collect visual evidence first')
    if set(mappings) != set(run['repos']):
        raise FactoryError('Explicit repository destinations are required')
    for name, item in run['repos'].items():
        target = repository(mappings[name])
        if target.lower() != run['pull_requests'][name]['github'].lower():
            raise FactoryError('Evidence destination differs from the draft PR')
        if remote_repo(git(item['path'], 'remote', 'get-url', 'origin')).lower() != target.lower():
            raise FactoryError('Origin changed')
    if any(a.get('repo') not in run['repos'] for a in run['evidence']):
        raise FactoryError('Visual evidence needs exact repository ownership; regenerate legacy captures')
    for name, pr in run['pull_requests'].items():
        target = mappings[name]
        tag = 'factory-evidence-' + run_id
        assets = [Path(a['path']) for a in run['evidence'] if a['repo'] == name]
        if not assets:
            continue
        # Use distinct basenames so before and after do not overwrite one another.
        export = Path(factory.state) / 'runs' / run_id / 'export' / name
        export.mkdir(parents=True, exist_ok=True)
        import shutil
        copies = []
        for a in run['evidence']:
            if a['repo'] == name:
                source = Path(a['path'])
                if source.is_symlink() or hashlib.sha256(source.read_bytes()).hexdigest() != a['sha256']:
                    raise FactoryError('Visual evidence changed since inspection; refusing upload')
                output = export / (a['phase'] + '-' + a['sha256'][:12] + '-' + a['name'])
                shutil.copyfile(source, output)
                copies.append(str(output))
        current = gh(['release', 'list', '--repo', target, '--json', 'tagName'])
        if tag not in [r['tagName'] for r in json.loads(current)]:
            gh(['release', 'create', tag, '--repo', target, '--target', pr['head'], '--prerelease',
                '--title', 'Factory visual evidence', '--notes', 'Explicitly published factory screenshots.'])
        gh(['release', 'upload', tag, '--repo', target, '--clobber', *copies])
        body = export / 'comment.md'
        links = ['Visual evidence (explicitly published):', '']
        for file in copies:
            url = f'https://github.com/{target}/releases/download/{tag}/{Path(file).name}'
            links.append(f'![{Path(file).name}]({url})')
        body.write_text('\n'.join(links) + '\n')
        gh(['pr', 'comment', pr['url'], '--repo', target, '--body-file', str(body)])
    return {'published': True}
