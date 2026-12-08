"""Optional Playwright demo capture. All generated HTML/PNGs go to local evidence."""
import argparse
import html
import importlib.util
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--repo', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--name', required=True)
    parser.add_argument('--channel', default=None)
    args = parser.parse_args()
    from playwright.sync_api import sync_playwright
    spec = importlib.util.spec_from_file_location('demo_app', args.repo / 'app.py')
    app = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(app)
    try:
        rows = app.search_documents('acme', 'acme')
        status = 'Tenant-scoped search is available'
    except NotImplementedError:
        rows, status = [], 'Search has not been implemented'
    args.output.mkdir(parents=True, exist_ok=True)
    items = ''.join('<li><strong>' + html.escape(d['title']) + '</strong><p>' + html.escape(d['body']) + '</p></li>' for d in rows)
    markup = '''<!doctype html><html lang="en"><meta charset="utf-8"><title>Support search</title>
<style>body{font:18px system-ui;max-width:760px;margin:60px auto;padding:24px;background:#f3f6fa;color:#17324d}main{padding:32px;background:white;border-radius:16px}input{font:inherit;padding:12px;width:80%;border:2px solid #557a9b;border-radius:8px}input:focus{outline:3px solid #177ddc}li{margin:18px 0}p{line-height:1.5}</style>
<main><h1>Support documents</h1><label for="search">Search your tenant's documents</label><p><input id="search" value="acme"></p>'''
    markup += '<p>' + status + '</p><ul>' + items + '</ul></main></html>'
    page_path = args.output / (args.name + '.html')
    page_path.write_text(markup)
    with sync_playwright() as p:
        browser = p.chromium.launch(channel=args.channel)
        for label, width in [('desktop', 1280), ('mobile', 390)]:
            page = browser.new_page(viewport={'width': width, 'height': 800})
            page.goto(page_path.resolve().as_uri())
            page.get_by_label("Search your tenant's documents").focus()
            page.screenshot(path=str(args.output / f'{args.name}-{label}.png'), full_page=True)
            page.close()
        browser.close()


if __name__ == '__main__': main()
