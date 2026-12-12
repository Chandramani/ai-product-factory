"""Pure, deterministic text for controller commits and draft pull requests."""
import re
import shlex
import textwrap


def subject(ticket):
    title = next((line.strip() for line in ticket.splitlines() if line.strip()), '')
    title = re.sub(r'^#{1,6}(?:\s+|$)', '', title)
    title = re.sub(r'^factory:\s*', '', title, flags=re.IGNORECASE)
    title = ' '.join(title.split()) or 'Update project'
    if len(title) > 72:
        title = title[:73].rsplit(' ', 1)[0] if ' ' in title[:73] else title[:72]
    return title


def commit_message(ticket, summary, run_id, attempt, builder, reviewer):
    paragraphs = [textwrap.fill(' '.join(p.split()), width=72)
                  for p in re.split(r'\n\s*\n', summary.strip()) if p.strip()]
    trailers = (f'Factory-Run: {run_id}\nFactory-Attempt: {attempt}\n'
                f'Factory-Builder: {builder}\nFactory-Reviewer: {reviewer}')
    return '\n\n'.join([subject(ticket), *paragraphs, trailers]) + '\n'


def _first_sentence(text, limit):
    return re.split(r'(?<=[.!?])\s+', ' '.join(text.split()), maxsplit=1)[0][:limit]


def change_text(plan):
    """Use public prose, with a bounded fallback for saved legacy plans."""
    text = plan.get('change_summary', '')
    return text.strip() if text.strip() else _first_sentence(plan.get('summary', ''), 400)


def _display(command):
    if isinstance(command, str):
        return command
    return ' '.join(shlex.quote(arg) if any(c.isspace() for c in arg) else arg
                    for arg in command)


def _public_text(value, local_roots):
    text = str(value)
    for root in sorted({str(p) for p in local_roots if p}, key=len, reverse=True):
        text = re.sub(re.escape(root) + r"(?:[/\\][^\s`<>\"']*)?", '[local]', text)
    text = re.sub(r"file://[^\s`<>\"']+|~[/\\][^\s`<>\"']+", '[local]', text)
    # Scrub common local roots without treating API routes as filesystem paths.
    # Other workspace locations are covered by the controller's local_roots.
    text = re.sub(r'(?<![\w:/])(?:[A-Za-z]:[\\/]|/(?:Users|home|tmp|private|var)(?:/|\b))'
                  r'[^\s`<>\"\']*', '[local]', text)
    return text


def pr_body(ticket, plan, run, repo, repo_config, base, default_branch,
            has_ci, builder, reviewer, local_roots=()):
    """Render only selected public fields; never serialize evidence or log records.

    Checks use configured templates in per-kind order, not expanded execution argv.
    Native test counts deduplicate candidate receipt cases by file and native ID.
    """
    def clean(value):
        return _public_text(value, local_roots)

    def line(value):
        return ' '.join(clean(value).split())

    def disclosure(value):
        return re.sub(r'</details\s*>', '&lt;&#47;details&gt;', clean(value), flags=re.IGNORECASE)

    lines = ['## What changes', '', clean(change_text(plan)), '',
             '## Acceptance criteria', '']
    verdicts = {c.get('criterion_id', f'C{i}'): c
                for i, c in enumerate(run.get('review', {}).get('criteria', []), 1)}
    criteria = plan.get('criteria', [])
    met = sum(bool(verdicts.get(f'C{i}', {}).get('met')) for i in range(1, len(criteria) + 1))
    lines += [f'{met} of {len(criteria)} met', '']
    full = []
    for i, criterion in enumerate(criteria, 1):
        verdict = verdicts.get(f'C{i}', {})
        evidence = clean(verdict.get('evidence', '')).splitlines()
        excerpt = ' '.join((evidence[0] if evidence else '').split()) or 'No evidence recorded'
        status = 'met' if verdict.get('met') else 'not-met'
        compact = f"- {_first_sentence(line(criterion), 160)} — {status}"
        if not verdict.get('met'):
            compact += ': ' + excerpt[:160]
        lines.append(compact)
        full.append(f"- {disclosure(line(criterion))} — {status}: {disclosure(excerpt[:240])}")
    lines += ['', '<details>', '<summary>Full acceptance criteria and evidence</summary>', '',
              *full, '', '</details>']
    lines += ['', '## How it was verified', '']
    for kind in ('checks', 'evals'):
        results = [c for c in run.get('checks', []) if c['repo'] == repo and c['kind'] == kind]
        for i, command in enumerate(repo_config.get(kind, [])):
            record = results[i] if i < len(results) else {}
            display = _display(command)
            status = 'pass' if record.get('exit_code') == 0 else 'fail'
            lines.append(f"- {kind}: `{clean(display)}` — {status}, {record.get('seconds', 0)} seconds")
    inspection = [c for c in run.get('inspection_checks', []) if c['repo'] == repo]
    status = ('not applicable' if not inspection else
              'pass' if all(c.get('exit_code') == 0 for c in inspection) else 'fail')
    lines.append(f"- Independent inspection: {status}")
    report = run.get('test_report', {})
    cases = {(c['file'], c['test_id']) for e in report.get('native_test_evidence', [])
             if e['repo'] == repo for c in e.get('candidate', {}).get('cases', [])}
    lines.append(f"- Independent tester: {line(report.get('decision', 'unknown'))}; "
                 f"{len(cases)} executed test cases bound as evidence")
    attention = list(run.get('policy_escalations', []))
    disposition_risks = set()
    for entry in run.get('note_dispositions', []):
        if entry['disposition'] in ('accepted_risk', 'follow_up'):
            attention.append(f"{entry['disposition']}: {entry['note']} — {entry.get('reason', '')}")
            disposition_risks.add(line(entry['note']))
            disposition_risks.add(line('Actionable review disposition requires acknowledgement: ' + entry['note']))
    attention.extend(r for r in run.get('risks', []) if line(r) not in disposition_risks)
    attention = list(dict.fromkeys(line(r) for r in attention if str(r).strip()))
    lines += ['', '## Needs human attention', '']
    lines += ['- ' + r for r in attention] if attention else ['None']
    defaults = {default_branch} if default_branch else {'main', 'master'}
    if base not in defaults:
        lines += ['', '## Stacked PR', '',
                  f"Stacked on `{line(base)}`: review and merge that branch's PR first."]
    if not has_ci:
        lines += ['', '## No CI', '', 'This repository has no CI: the checks above ran locally '
                  'in the factory, and nothing on GitHub re-runs them.']
    # Keep task HTML from closing the controller-owned disclosure block.
    original = re.sub(r'</details\s*>', '&lt;&#47;details&gt;', ticket, flags=re.IGNORECASE)
    original = clean(original)
    lines += ['', '<details>', '<summary>Original ticket</summary>', '', original, '',
              '</details>', '', f"Run: {line(run['id'])} · Attempt: {run.get('attempt', 1)} · "
              f"Builder: {line(builder)} · Reviewer: {line(reviewer)}", '',
              'Evidence stays local. This draft does not authorise merging or deployment.']
    return '\n'.join(lines) + '\n'
