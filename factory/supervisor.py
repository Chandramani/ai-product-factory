"""Single supervisor, parallel isolated workers, dependency-aware durable merge queue."""
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
import fnmatch
import json
from pathlib import Path

from .agents import FactoryError
from .core import digest, read, write
from .ledger import Ledger


def overlaps(left, right):
    # Declared resource scopes coordinate semantic ownership. Empty scopes permit parallel builds.
    for a in left:
        for b in right:
            ap, bp = a.split('*', 1)[0], b.split('*', 1)[0]
            if fnmatch.fnmatch(a, b) or fnmatch.fnmatch(b, a) or ap.startswith(bp) or bp.startswith(ap):
                return True
    return False


class Supervisor:
    def __init__(self, factory):
        self.factory = factory
        self.ledger = Ledger(factory.state)

    def add(self, title, body, repos, depends_on=(), resources=(), priority=2, source=None):
        self.factory.selection(self.factory.config(), repos)
        return self.ledger.add(title, body, repos, depends_on, resources, priority, source)

    def work(self, ticket):
        try:
            run = self.factory.run(ticket['body'], ticket['repos'], ticket_id=ticket['id'])
            self.ledger.update(ticket['id'], status=run['status'], run_id=run['id'], error=run.get('error', ''))
            return run
        except Exception as exc:
            self.ledger.update(ticket['id'], status='failed', error=str(exc))
            return None

    def dispatch(self, workers=2, limit=None, auto_merge=False):
        if not 1 <= workers <= 16 or (limit is not None and limit < 1):
            raise FactoryError('Workers must be 1..16 and limit must be positive')
        active, completed, started = {}, [], set()
        with ThreadPoolExecutor(max_workers=workers) as pool:
            while True:
                if auto_merge:
                    self.auto_approve()
                    self.drain()
                board = self.ledger.board()
                available = [t for t in board if t['status'] == 'ready' and t['id'] not in started]
                for ticket in available:
                    if len(active) >= workers or (limit is not None and len(started) >= limit):
                        break
                    if any(overlaps(ticket['resources'], t['resources']) for t in active.values()):
                        continue
                    if self.ledger.claim(ticket['id']):
                        active[pool.submit(self.work, ticket)] = ticket
                        started.add(ticket['id'])
                if not active:
                    break
                done, _ = wait(active, return_when=FIRST_COMPLETED)
                for future in done:
                    ticket = active.pop(future)
                    future.result()
                    completed.append(self.ledger.get(ticket['id']))
        if auto_merge:
            self.auto_approve()
            self.drain()
        return [self.ledger.get(t['id']) for t in completed]

    def approve(self, ticket_id, accept_risk=False):
        ticket = self.ledger.get(ticket_id)
        if ticket['status'] not in ('awaiting_approval', 'awaiting_combined_approval') or not ticket['run_id']:
            raise FactoryError('Only a checked ticket awaiting approval can be approved')
        run = self.factory.load_run(ticket['run_id'])
        if run['status'] != 'awaiting_approval' or digest(self.factory.config()) != run['config_hash']:
            raise FactoryError('Run or policy changed; retry the ticket')
        self.factory.verify_release_contract(run)
        self.factory.verify_candidates(run)
        if run['risks'] and not accept_risk:
            raise FactoryError('Inspect escalations and pass --accept-risk')
        return self.ledger.update(ticket_id, status='approved', accept_risk=accept_risk)

    def auto_approve(self):
        for ticket in self.ledger.board():
            if ticket['status'] != 'awaiting_approval':
                continue
            run = self.factory.load_run(ticket['run_id'])
            if run.get('approval', {}).get('decision') == 'MERGE' and not run['risks']:
                self.approve(ticket['id'])

    def drain(self):
        results = []
        if any(t['status'] in ('merge_blocked', 'partial_merge', 'awaiting_combined_approval') for t in self.ledger.board()):
            return results  # Explicit retry/rejection or manual recovery is required to restart the line.
        for ticket in self.ledger.board():
            if ticket['status'] != 'approved':
                continue
            # Dependencies must still have completed, even if state was externally edited.
            if any(self.ledger.get(d)['status'] != 'merged' for d in ticket['depends_on']):
                continue
            self.ledger.update(ticket['id'], status='merging')
            try:
                result = self.factory.merge(ticket['run_id'], ticket['accept_risk'])
                self.ledger.update(ticket['id'], status=result['status'])
                results.append({'ticket': ticket['id'], 'status': result['status']})
            except (FactoryError, OSError) as exc:
                run = self.factory.load_run(ticket['run_id'])
                status = ('partial_merge' if run['status'] == 'partial_merge' else
                          'awaiting_combined_approval' if str(exc).startswith('Inspect combined review-note dispositions') else 'merge_blocked')
                self.ledger.update(ticket['id'], status=status, error=str(exc))
                self.ledger.improve('Merge queue blocked', str(exc), source='merge:' + ticket['run_id'])
                results.append({'ticket': ticket['id'], 'status': status, 'error': str(exc)})
                break  # Stop the line; later entries do not pass a failed integration.
        return results

    def reject(self, ticket_id, reason):
        ticket = self.ledger.get(ticket_id)
        if ticket['status'] in ('building', 'merging', 'merged', 'partial_merge'):
            raise FactoryError('Cannot reject an active, merged or partially merged ticket')
        if not reason.strip():
            raise FactoryError('Record a rejection reason')
        self.ledger.improve('Ticket rejected', reason, source='reject:' + ticket_id)
        if ticket['run_id']:
            run = self.factory.load_run(ticket['run_id'])
            run['status'], run['rejection_reason'] = 'rejected', reason
            self.factory.save(run)
        return self.ledger.update(ticket_id, status='rejected', error=reason)

    def retry(self, ticket_id):
        ticket = self.ledger.get(ticket_id)
        if ticket['status'] not in ('failed', 'checks_failed', 'review_failed', 'needs_clarification', 'needs_recovery', 'merge_blocked', 'rejected'):
            raise FactoryError('Only terminal failed/rejected tickets can be retried')
        if ticket['run_id']:
            prior = self.factory.load_run(ticket['run_id'])
            if prior['status'] == 'partial_merge':
                raise FactoryError('Partial merges require manual recovery')
            from .core import write
            write(self.factory.state / 'retry-context' / (ticket_id + '.json'),
                  {'run_id': prior['id'], 'error': ticket.get('error'), 'review': prior.get('review'),
                   'approval': prior.get('approval'), 'note_dispositions': prior.get('note_dispositions', [])})
        # Retain old runs/branches. New attempt uses current bases and fresh model sessions.
        return self.ledger.update(ticket_id, status='ready', accept_risk=False, clear_run=True)

    def recover(self):
        recovered = []
        for ticket in self.ledger.board():
            if ticket['status'] not in ('building', 'merging'):
                continue
            if not ticket['run_id']:
                status = 'needs_recovery'
            else:
                run = self.factory.load_run(ticket['run_id'])
                status = run['status']
                if status in ('starting', 'building', 'checking', 'reviewing', 'approving', 'testing'):
                    status = 'needs_recovery'
                if status == 'merging':
                    # A crash between Git's update and journal write is ambiguous; never retry blindly.
                    status = 'partial_merge'
            recovered.append(self.ledger.update(ticket['id'], status=status, error='Recovered after supervisor interruption'))
        return recovered
