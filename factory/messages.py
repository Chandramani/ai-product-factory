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

    lines = ['## What changes', '', clean(plan.get('summary', '')), '',
             '## Acceptance criteria', '']
    verdicts = {c.get('criterion_id', f'C{i}'): c
                for i, c in enumerate(run.get('review', {}).get('criteria', []), 1)}
    for i, criterion in enumerate(plan.get('criteria', []), 1):
        verdict = verdicts.get(f'C{i}', {})
        evidence = clean(verdict.get('evidence', '')).splitlines()
        excerpt = ' '.join((evidence[0] if evidence else 'No evidence recorded').split())[:240]
        lines.append(f"- {line(criterion)} — {'met' if verdict.get('met') else 'not-met'}: {excerpt}")
    lines += ['', '## How it was verified', '']
    for kind in ('checks', 'evals'):
        results = [c for c in run.get('checks', []) if c['repo'] == repo and c['kind'] == kind]
        for i, command in enumerate(repo_config.get(kind, [])):
            record = results[i] if i < len(results) else {}
            display = shlex.join(command) if isinstance(command, list) else command
            status = 'pass' if record.get('exit_code') == 0 else 'fail'
            lines.append(f"- {kind}: `{line(display)}` — {status}, {record.get('seconds', 0)} seconds")
    inspection = [c for c in run.get('inspection_checks', []) if c['repo'] == repo]
    passed = bool(inspection) and all(c.get('exit_code') == 0 for c in inspection)
    lines.append(f"- Independent inspection: {'pass' if passed else 'fail'}")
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
