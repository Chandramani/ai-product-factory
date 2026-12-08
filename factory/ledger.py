"""Transactional local ticket board and improvement ledger. Never lives in target repos."""
from contextlib import contextmanager
import json
from pathlib import Path
import re
import sqlite3
import time
import uuid

from .agents import FactoryError

TERMINAL = {'merged', 'rejected', 'failed', 'checks_failed', 'review_failed', 'needs_clarification', 'needs_recovery'}


class Ledger:
    def __init__(self, state):
        self.state = Path(state)
        self.state.mkdir(parents=True, exist_ok=True)
        self.path = self.state / 'ledger.sqlite3'
        with self.connect() as db:
            db.executescript('''
                CREATE TABLE IF NOT EXISTS tickets (
                  id TEXT PRIMARY KEY, title TEXT NOT NULL, body TEXT NOT NULL,
                  repos TEXT NOT NULL, depends_on TEXT NOT NULL, resources TEXT NOT NULL,
                  priority INTEGER NOT NULL, status TEXT NOT NULL, run_id TEXT,
                  source TEXT UNIQUE, error TEXT, accept_risk INTEGER NOT NULL DEFAULT 0,
                  created REAL NOT NULL, updated REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS runs (
                  id TEXT PRIMARY KEY, ticket_id TEXT, status TEXT NOT NULL, record TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS events (
                  seq INTEGER PRIMARY KEY AUTOINCREMENT, ticket_id TEXT, event TEXT NOT NULL,
                  detail TEXT NOT NULL, at REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS improvements (
                  id TEXT PRIMARY KEY, source TEXT UNIQUE, title TEXT NOT NULL,
                  detail TEXT NOT NULL, status TEXT NOT NULL, resolution TEXT, created REAL NOT NULL);
            ''')

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=30)
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA foreign_keys=ON')
        try:
            with db:
                yield db
        finally:
            db.close()

    @staticmethod
    def ticket(row):
        d = dict(row)
        for key in ('repos', 'depends_on', 'resources'):
            d[key] = json.loads(d[key])
        d['accept_risk'] = bool(d['accept_risk'])
        return d

    def add(self, title, body, repos, depends_on=(), resources=(), priority=2, source=None):
        if not title.strip() or not body.strip() or not repos or len(repos) != len(set(repos)):
            raise FactoryError('Ticket needs title, body and distinct repository names')
        ticket_id = 'T-' + uuid.uuid4().hex[:10]
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            if source:
                existing = db.execute('SELECT * FROM tickets WHERE source=?', (source,)).fetchone()
                if existing:
                    return self.ticket(existing)
            for dep in depends_on:
                if not db.execute('SELECT 1 FROM tickets WHERE id=?', (dep,)).fetchone():
                    raise FactoryError(f'Unknown dependency: {dep}')
            for repo in repos:
                if not re.fullmatch(r'[A-Za-z][A-Za-z0-9_-]{0,39}', repo):
                    raise FactoryError('Invalid repository name')
            now = time.time()
            db.execute('INSERT INTO tickets(id,title,body,repos,depends_on,resources,priority,status,source,created,updated) VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                       (ticket_id, title, body, json.dumps(list(repos)), json.dumps(list(depends_on)),
                        json.dumps(list(resources)), priority, 'ready', source, now, now))
            self.event(db, ticket_id, 'added', source or 'local')
        return self.get(ticket_id)

    @staticmethod
    def event(db, ticket_id, event, detail=''):
        db.execute('INSERT INTO events(ticket_id,event,detail,at) VALUES(?,?,?,?)',
                   (ticket_id, event, detail, time.time()))

    def get(self, ticket_id):
        with self.connect() as db:
            row = db.execute('SELECT * FROM tickets WHERE id=?', (ticket_id,)).fetchone()
        if not row:
            raise FactoryError(f'Ticket not found: {ticket_id}')
        return self.ticket(row)

    def board(self):
        with self.connect() as db:
            return [self.ticket(r) for r in db.execute('SELECT * FROM tickets ORDER BY priority,created,id')]

    def update(self, ticket_id, *, status=None, run_id=None, error=None, accept_risk=None, clear_run=False):
        with self.connect() as db:
            fields, values = ['updated=?'], [time.time()]
            for key, value in [('status', status), ('run_id', run_id), ('error', error), ('accept_risk', accept_risk)]:
                if value is not None:
                    fields.append(key + '=?')
                    values.append(value)
            if clear_run:
                fields.append('run_id=NULL')
            values.append(ticket_id)
            if db.execute('UPDATE tickets SET ' + ','.join(fields) + ' WHERE id=?', values).rowcount != 1:
                raise FactoryError('Ticket not found')
            if status:
                self.event(db, ticket_id, status, error or '')
        return self.get(ticket_id)

    def claim(self, ticket_id):
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT * FROM tickets WHERE id=?', (ticket_id,)).fetchone()
            if not row or row['status'] != 'ready':
                return False
            for dep in json.loads(row['depends_on']):
                state = db.execute('SELECT status FROM tickets WHERE id=?', (dep,)).fetchone()
                if not state or state['status'] != 'merged':
                    return False
            db.execute('UPDATE tickets SET status=?,updated=? WHERE id=?', ('building', time.time(), ticket_id))
            self.event(db, ticket_id, 'claimed')
        return True

    def bind_new_run(self, ticket_id, run_id):
        """Only explicit run creation may bind a claimed ticket; saving history cannot."""
        with self.connect() as db:
            changed = db.execute("UPDATE tickets SET run_id=?,updated=? WHERE id=? AND status='building' AND run_id IS NULL",
                                 (run_id, time.time(), ticket_id)).rowcount
            if changed != 1:
                raise FactoryError('Ticket must be freshly claimed before starting a new run')
            self.event(db, ticket_id, 'run_started', run_id)

    def record_run(self, run):
        with self.connect() as db:
            db.execute('INSERT OR REPLACE INTO runs VALUES(?,?,?,?)',
                       (run['id'], run.get('ticket_id'), run['status'], json.dumps(run)))
            if run.get('ticket_id'):
                current = db.execute('SELECT run_id,status FROM tickets WHERE id=?', (run['ticket_id'],)).fetchone()
                synchronized = {'merged', 'merging', 'rejected', 'abandoned', 'partial_merge', 'failed', 'checks_failed', 'review_failed', 'needs_clarification'}
                if current and current['run_id'] == run['id'] and run['status'] in synchronized and current['status'] != run['status']:
                    db.execute('UPDATE tickets SET status=?,updated=? WHERE id=?',
                               (run['status'], time.time(), run['ticket_id']))
                    self.event(db, run['ticket_id'], run['status'], run['id'])
        if run['status'] in ('failed', 'checks_failed', 'review_failed', 'needs_clarification', 'partial_merge'):
            self.improve(f"{run['status']}: investigate delivery failure", run.get('error') or json.dumps(run.get('review', run.get('checks', []))),
                         source=f"run:{run['id']}:{run['status']}")
        for risk in run.get('risks', []):
            self.improve('Review escalation and consider a regression gate', risk,
                         source=f"risk:{run['id']}:{risk}")

    def improve(self, title, detail, source=None):
        improvement_id = 'I-' + uuid.uuid4().hex[:10]
        with self.connect() as db:
            existing = db.execute('SELECT id FROM improvements WHERE source=?', (source,)).fetchone() if source else None
            if existing:
                return existing['id']
            db.execute('INSERT INTO improvements VALUES(?,?,?,?,?,?,?)',
                       (improvement_id, source, title, detail, 'open', None, time.time()))
        return improvement_id

    def improvements(self):
        with self.connect() as db:
            return [dict(r) for r in db.execute('SELECT * FROM improvements ORDER BY created')]

    def resolve(self, improvement_id, resolution):
        if not resolution.strip():
            raise FactoryError('Record the concrete fix or check added')
        with self.connect() as db:
            if db.execute('UPDATE improvements SET status=?,resolution=? WHERE id=?',
                          ('resolved', resolution, improvement_id)).rowcount != 1:
                raise FactoryError('Improvement not found')

    def events(self):
        with self.connect() as db:
            return [dict(r) for r in db.execute('SELECT * FROM events ORDER BY seq')]

    def metrics(self):
        with self.connect() as db:
            runs = [json.loads(r['record']) for r in db.execute('SELECT record FROM runs')]
        from .agents import aggregate_metrics
        for record in runs:
            directory = self.state / 'runs' / record['id']
            if directory.exists():
                record['metrics'] = aggregate_metrics(directory)
        statuses = {}
        for r in runs:
            statuses[r['status']] = statuses.get(r['status'], 0) + 1
        costs = [r['metrics'].get('reported_cost_subtotal_usd', r['metrics'].get('cost_usd')) for r in runs if r.get('metrics', {}).get('reported_cost_subtotal_usd', r.get('metrics', {}).get('cost_usd')) is not None]
        return {'runs': len(runs), 'statuses': statuses,
                'reworked_runs': sum(r.get('attempt', 0) > 1 for r in runs),
                'check_seconds': round(sum(c.get('seconds', 0) for r in runs for c in r.get('checks', [])), 3),
                'reported_cost_subtotal_usd': round(sum(costs), 6) if costs else None, 'runs_with_reported_cost': len(costs),
                'cost_complete': bool(runs) and all(r.get('metrics', {}).get('cost_complete', False) for r in runs),
                'sessions_with_unknown_cost': sum(r.get('metrics', {}).get('sessions_without_cost', 0) for r in runs),
                'cost_label': 'Provider-reported subtotal, not actual billed cost; missing session costs remain unknown',
                'input_tokens': sum(r.get('metrics', {}).get('input_tokens', 0) for r in runs),
                'output_tokens': sum(r.get('metrics', {}).get('output_tokens', 0) for r in runs),
                'elapsed_seconds': round(sum(r.get('elapsed_seconds', 0) for r in runs), 3)}
