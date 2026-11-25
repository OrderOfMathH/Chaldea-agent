"""Local close-only dispatcher. Default is dry-run; no attack/relaunch/replay.

The controller is intended for a local worker, never a chat-response callback.
Real automatic dispatch requires separately accepted recognition AND timing.
An exclusive durable per-attempt intent prevents redispatch, including restart.
"""
import hashlib
import json
import os
from pathlib import Path
import threading
import time

from battle_monitor import number
from critical_monitor import KEYS


class LocalCloseController:
    def __init__(self, root, adapter, context, gates=None, dry_run=True,
                 max_age_ms=300, exit_timeout_ms=12000, clock=None, cancel=None,
                 owner_guard=None, stop_check=None, scoped_dispatch=None):
        if (any(not context.get(k) for k in KEYS) or not number(max_age_ms) or max_age_ms <= 0 or
                not number(exit_timeout_ms) or not 0 < exit_timeout_ms <= 30000 or
                type(dry_run) is not bool):
            raise ValueError('Bounded timing, context and explicit dry-run flag required')
        self.root, self.adapter, self.context = Path(root), adapter, dict(context)
        self.root.mkdir(parents=True, exist_ok=True)
        self.gates, self.dry_run = dict(gates or {}), dry_run
        self.max_age_ms, self.exit_timeout_ms = max_age_ms, exit_timeout_ms
        self.clock = clock or (lambda: time.monotonic() * 1000)
        self.cancel = cancel or threading.Event()
        # Optional lease checks from the EXISTING device owner. Never remove its
        # lock or start another controller just to close the app.
        self.owner_guard = owner_guard
        self.stop_check = stop_check or (lambda: False)
        # A task-owned, bounded supervised trial may test the actual leaf without
        # granting global recognition/window acceptance. Never a caller flag.
        self.scoped_dispatch = scoped_dispatch
        self.mutex = threading.Lock()
        self.used = False
        self.log_path = self.root / 'close-events.jsonl'

    def log(self, event, **fields):
        record = dict(event=event, monotonic_ms=self.clock(), **fields)
        with self.log_path.open('a', encoding='utf-8') as stream:
            stream.write(json.dumps(record, ensure_ascii=False) + '\n')
            stream.flush()
            os.fsync(stream.fileno())
        return record['monotonic_ms']

    def stopped(self):
        return self.cancel.is_set() or (self.root / 'STOP').exists() or self.stop_check()

    def fresh(self, request):
        stamp = request.get('captured_ms')
        return number(stamp) and 0 <= self.clock() - stamp <= self.max_age_ms

    def request(self, request):
        with self.mutex:
            return self._request(request)

    def _request(self, request):
        received = self.log('request_received', request=request, dry_run=self.dry_run)
        reason = None
        if self.stopped(): reason = 'stopped'
        elif self.used: reason = 'already_requested'
        elif (not isinstance(request, dict) or request.get('schema_version') not in ('critical-close-request-1','battle-close-request-1') or
              any(request.get(k) != self.context[k] for k in KEYS)): reason = 'context_mismatch'
        elif (request.get('source') not in ('manual_annotation', 'verified_fusion') or
              request.get('value') is not False or not request.get('evidence_id') or not (
                  request.get('schema_version') == 'critical-close-request-1' and
                  request.get('reason') == 'confirmed_required_noncritical' and request.get('phase') == 'player_attack'
                  or request.get('schema_version') == 'battle-close-request-1' and
                  request.get('reason') == 'confirmed_required_no_break' and
                  request.get('phase') == 'post_player_attack' and request.get('chain_resolved') is True and
                  request.get('extra_resolved') is True and request.get('enemy_binding_id')
              )): reason = 'unconfirmed_failure'
        elif not self.fresh(request): reason = 'expired_or_future'
        elif not self.dry_run and self.scoped_dispatch is None and any(self.gates.get(k) is not True for k in
                ('recognition_accepted', 'close_window_accepted')): reason = 'acceptance_gates_open'
        if reason:
            self.log('rejected', reason=reason)
            return dict(status='rejected', reason=reason, game_actions=0)
        self.used = True
        if self.dry_run:
            self.log('would_close', evidence_id=request['evidence_id'])
            return dict(status='dry_run', game_actions=0, request_received_ms=received)
        # No stale lock removal. Other device sessions (including the read-only
        # monitor) must finish or transfer ownership in a future combined worker.
        lock = None
        dispatched = [None]
        try:
            if self.owner_guard is None:
                lock = os.open(str(self.root / 'probe.lock'), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            elif self.owner_guard() is not True:
                raise RuntimeError('Existing device owner lease is not held')
            if self.scoped_dispatch is not None:
                self.scoped_dispatch(request)
            key = hashlib.sha256(json.dumps({k:self.context[k] for k in KEYS}, sort_keys=True).encode()).hexdigest()
            ledger = self.root / 'close-intents'
            ledger.mkdir(exist_ok=True)
            with (ledger / (key + '.json')).open('x', encoding='utf-8') as stream:
                json.dump(request, stream, ensure_ascii=False)
                stream.flush(); os.fsync(stream.fileno())

            def before_dispatch():
                # MuMuLifecycle revalidates instance before this callback. If
                # that query/storage consumed the budget, do not issue close.
                if self.stopped() or not self.fresh(request) or (self.owner_guard is not None and self.owner_guard() is not True):
                    raise RuntimeError('Stopped or expired immediately before dispatch')
                self.log('dispatch_prepared')
                if self.stopped() or not self.fresh(request) or (self.owner_guard is not None and self.owner_guard() is not True):
                    raise RuntimeError('Stopped or expired after durable logging')
                dispatched[0] = self.clock()

            returned = self.adapter.app('close', before_dispatch=before_dispatch)
            command_return = self.log('command_return', action='close', value=returned,
                                      dispatch_ms=dispatched[0])
            deadline = command_return + self.exit_timeout_ms
            last_present = None
            while self.clock() <= deadline:
                if self.stopped():
                    self.log('stopped_after_dispatch', dispatch_ms=dispatched[0])
                    return dict(status='stopped_after_dispatch', game_actions=1, battle_restored=False)
                state = self.adapter.state()
                observed = self.clock()
                self.log('process_poll', pids=state['pids'], observed_ms=observed)
                if not state['pids']:
                    result = dict(status='process_absent_observed', game_actions=1,
                        request_received_ms=received, dispatch_ms=dispatched[0],
                        command_return_ms=command_return, first_absent_observed_ms=observed,
                        last_present_observed_ms=last_present,
                        request_to_dispatch_ms=dispatched[0]-received,
                        request_to_absence_upper_bound_ms=observed-received,
                        battle_restored=False)
                    self.log('finished', **result)
                    return result
                last_present = observed
                self.cancel.wait(.05)
            raise TimeoutError('Process absence not observed within deadline')
        except Exception as exc:
            self.log('failed_no_redispatch', error=str(exc), dispatch_ms=dispatched[0])
            return dict(status='failed', error=str(exc), game_actions=int(dispatched[0] is not None),
                        battle_restored=False)
        finally:
            if lock is not None:
                os.close(lock)
                (self.root / 'probe.lock').unlink()
