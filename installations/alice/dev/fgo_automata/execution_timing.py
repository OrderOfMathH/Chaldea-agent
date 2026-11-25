"""Passive timing receipts for the EXISTING owner; never dispatches a device.

Completeness is not acceptance of recognition, rollback, persistence or SL.
Caller supplies the existing 06 boot clock, not video PTS or Unix seconds.
"""
from copy import deepcopy
import json
import math
import os
from pathlib import Path

STAGES = ('capture_requested', 'capture_started', 'capture_completed', 'published',
          'recognition_started', 'recognition_completed', 'decision', 'close_requested',
          'close_dispatched', 'close_returned', 'process_query_started', 'process_absent',
          'launch_requested', 'launch_returned', 'recovery_observed', 'recovery_reconciled')
BIND = ('owner_id', 'device_session_id', 'lease_id', 'plan_sha256', 'quest_attempt_id', 'event_id')
CLOCK = ('host_id', 'boot_id', 'domain_id')


def valid_clock(value):
    return (isinstance(value, dict) and value.get('unit') == 'ms' and not value.get('error') and
            all(isinstance(value.get(k), str) and value[k] for k in CLOCK) and
            type(value.get('now_ms')) in (int, float) and math.isfinite(value['now_ms']) and value['now_ms'] >= 0)


class TimingReceiptLog:
    """Optional same-owner instrumentation sink. No clock construction or IO to device."""
    def __init__(self, path, binding, clock_source):
        if not all(isinstance(binding.get(k), str) and binding[k] for k in BIND):
            raise ValueError('timing_binding_required')
        self.path, self.binding, self.clock = Path(path), deepcopy(binding), clock_source

    def record(self, stage, *, evidence_level, details=None):
        stamp = self.clock()
        if stage not in STAGES or not valid_clock(stamp):
            raise ValueError('timing_stage_or_clock_invalid')
        if evidence_level not in ('synthetic', 'historical_host', 'supervised_host'):
            raise ValueError('timing_evidence_level_required')
        value = dict(schema='automata-timing-receipt-1', stage=stage, clock=stamp,
                     binding=deepcopy(self.binding), evidence_level=evidence_level,
                     details=deepcopy(details or {}))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open('a', encoding='utf-8') as stream:
            stream.write(json.dumps(value, ensure_ascii=False, allow_nan=False)+'\n')
            stream.flush(); os.fsync(stream.fileno())
        return value


def audit_trace(rows):
    """One failure event/close attempt. Reject duplicates rather than pick a retry.

    process_absent is a successful bounded query observation, never an exact
    exit timestamp. Budgets/rollback deadlines are deliberately not inferred.
    """
    errors, stages, binding, domain, level, last = [], {}, None, None, None, None
    for row in rows:
        if not isinstance(row, dict):
            errors.append('unknown_receipt'); continue
        stage = row.get('stage')
        if row.get('schema') != 'automata-timing-receipt-1' or stage not in STAGES:
            errors.append('unknown_receipt'); continue
        if stage in stages:
            errors.append('duplicate_stage:'+stage); continue
        stamp = row.get('clock')
        if not valid_clock(stamp):
            errors.append('host_ms_clock_required:'+stage); continue
        current = tuple(stamp[k] for k in CLOCK)
        b = row.get('binding', {})
        if not isinstance(b, dict):
            errors.append('binding_incomplete:'+stage); continue
        if not all(isinstance(b.get(k), str) and b[k] for k in BIND):
            errors.append('binding_incomplete:'+stage)
        if binding is None: binding = b
        if b != binding: errors.append('binding_changed:'+stage)
        if domain is None: domain = current
        if current != domain: errors.append('clock_domain_changed:'+stage)
        if level is None: level = row.get('evidence_level')
        if level not in ('synthetic','historical_host','supervised_host') or row.get('evidence_level') != level:
            errors.append('evidence_level_mixed_or_unknown:'+stage)
        if last and (STAGES.index(stage) <= STAGES.index(last['stage']) or stamp['now_ms'] < last['clock']['now_ms']):
            errors.append('stage_or_time_reversed:'+stage)
        stages[stage] = row; last = row
    missing = [stage for stage in STAGES if stage not in stages]
    def details(stage):
        value = stages.get(stage, {}).get('details', {})
        return value if isinstance(value, dict) else {}
    # Frame lineage must flow through the local decision without relabeling.
    frame = details('published').get('frame_id')
    if 'published' in stages and (not frame or not details('published').get('sha256')):
        errors.append('published_frame_lineage_missing')
    for stage in ('recognition_started','recognition_completed','decision','close_requested'):
        if stage in stages and (not frame or details(stage).get('frame_id') != frame):
            errors.append('frame_lineage_mismatch:'+stage)
    if 'decision' in stages and (details('decision').get('value') != 'fail' or
            not details('decision').get('evidence_refs')):
        errors.append('confirmed_failure_evidence_missing')
    if 'process_absent' in stages:
        d = details('process_absent')
        if d.get('query_success') is not True or d.get('pids') != [] or not d.get('command_receipt_ref'):
            errors.append('process_absence_not_successfully_observed')
    if 'recovery_reconciled' in stages:
        d = details('recovery_reconciled')
        if d.get('verifier') != 'execution_local.recovery_review' or d.get('verified') is not True or not d.get('evidence_ref'):
            errors.append('original_recovery_verification_missing')
        before = d.get('progress_before')
        if (not isinstance(before, dict) or not all(k in before for k in ('cursor','used_actions','retry'))
                or before != d.get('progress_after')):
            errors.append('recovery_progress_changed_or_unknown')
    intervals = {}
    if not errors:
        for start, end in zip(STAGES, STAGES[1:]):
            if start in stages and end in stages:
                intervals[start+'__'+end] = stages[end]['clock']['now_ms']-stages[start]['clock']['now_ms']
        if 'capture_started' in stages and 'process_absent' in stages:
            intervals['capture_to_absence_observation_upper_bound_ms'] = stages['process_absent']['clock']['now_ms']-stages['capture_started']['clock']['now_ms']
    return dict(schema='automata-timing-audit-1', status='invalid' if errors else
                ('incomplete' if missing else 'receipt_complete_unverified'), errors=errors,
                missing_stages=missing, intervals_ms=intervals, evidence_level=level,
                exact_process_exit_ms=None, latest_rollback_boundary_ms=None,
                close_window_accepted=False, execution_eligible=False, game_actions=0)
