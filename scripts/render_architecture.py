"""Generate the editable README diagram (standard library; optional PNG via Playwright)."""
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def render():
    parts = ['''<svg xmlns="http://www.w3.org/2000/svg" width="1600" height="1100" viewBox="0 0 1600 1100" role="img" aria-labelledby="title desc">
<title id="title">How AI Product Factory works</title>
<desc id="desc">Six fresh configurable native sessions: specification, independent test planning, implementation, independent coverage verification, inspection and review, then explicit note dispositions and approval. The controller runs tests and eval gates before a verified merge queue.</desc>
<defs><marker id="arrow" markerWidth="10" markerHeight="10" refX="8" refY="4" orient="auto"><path d="M0 0 L8 4 L0 8" fill="none" stroke="#557488" stroke-width="1.5"/></marker></defs>
<rect width="1600" height="1100" fill="#f4f7fb"/>
<g font-family="Arial, Helvetica, sans-serif" fill="#122c40">
<text x="64" y="80" font-size="46" font-weight="700">AI Product Factory</text>
<text x="64" y="126" font-size="25" fill="#476173">Native coding tools do the work. The controller enforces delivery gates.</text>
<rect x="64" y="158" width="1472" height="55" rx="12" fill="#e0edf2"/>
<text x="90" y="194" font-size="23">One tool or mixed tools: configure Codex or Claude Code for each role. Every role gets a fresh session.</text>''']
    def card(x, y, number, title, label, lines):
        parts.append(f'<rect x="{x}" y="{y}" width="440" height="230" rx="18" fill="#ffffff" stroke="#ccdae5"/>')
        parts.append(f'<circle cx="{x+34}" cy="{y+37}" r="20" fill="#0c6e79"/><text x="{x+34}" y="{y+45}" text-anchor="middle" font-size="23" fill="white" font-weight="700">{number}</text>')
        parts.append(f'<text x="{x+68}" y="{y+45}" font-size="28" font-weight="700">{escape(title)}</text>')
        parts.append(f'<text x="{x+26}" y="{y+85}" font-size="19" fill="#0c6e79" font-weight="700">{escape(label)}</text>')
        for i, line in enumerate(lines):
            parts.append(f'<text x="{x+26}" y="{y+128+i*31}" font-size="23" fill="#385467">{escape(line)}</text>')
    card(64, 252, 1, 'Specify', 'PLANNER', ['Turn the ticket into checkable', 'criteria, scope and constraints.', 'Ambiguity stops the line.'])
    card(580, 252, 2, 'Plan verification', 'INDEPENDENT TEST PLANNER', ['Design success, failure and', 'regression cases from the spec.', "Use the target repo's framework."])
    card(1096, 252, 3, 'Implement', 'BUILDER', ['Explore, code, test and debug', 'with the native coding harness.', 'Work in isolated repo worktrees.'])
    card(1096, 560, 4, 'Verify coverage', 'INDEPENDENT TESTER', ['Verify existing tests; add only', 'for concrete gaps. Real command', 'receipts bind the evidence.'])
    card(580, 560, 5, 'Inspect and review', 'INDEPENDENT REVIEWER', ['Fresh checkout; re-run tests,', 'evals and configured screenshots.', 'Check every acceptance criterion.'])
    card(64, 560, 6, 'Disposition + approve', 'APPROVER + POLICY GATES', ['Actionable findings need outcomes.', 'Information stays in the report.', 'Policy flags remain binding.'])
    for path in ['M504 367 H568', 'M1020 367 H1084', 'M1316 482 V548', 'M1096 675 H1032', 'M580 675 H516']:
        parts.append(f'<path d="{path}" fill="none" stroke="#557488" stroke-width="2.5" marker-end="url(#arrow)"/>')
    parts.append('''<path d="M284 790 V844" fill="none" stroke="#557488" stroke-width="2.5" marker-end="url(#arrow)"/>
<rect x="64" y="856" width="1472" height="128" rx="18" fill="#123c4a"/>
<text x="94" y="902" font-size="29" font-weight="700" fill="white">Verified merge queue</text>
<text x="94" y="943" font-size="23" fill="#e1edf2">Re-run gates on combined code. People acknowledge protected changes and review-note risks.</text>
<text x="64" y="1031" font-size="23" fill="#385467">Controller: local tickets + dependencies + workspaces + evidence + policy + merge queue</text>
<text x="64" y="1068" font-size="21" fill="#557488">Project instructions stay isolated. Private state stays local. Partial reported costs are labelled explicitly.</text>
</g></svg>''')
    target = ROOT / 'docs/assets/how-it-works.svg'
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text('\n'.join(parts) + '\n')
    return target


if __name__ == '__main__':
    print(render())
