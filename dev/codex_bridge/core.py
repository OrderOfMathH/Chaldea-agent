"""Automata bridge service core. Offline executor only; no device imports.

Reuses automata-plan-1/handoff-1, card_rules.RetryCursor, support_policy and
execution_contract. See SOURCES.md for fixed Mash/Maa references and licenses.
"""
from copy import deepcopy
import hashlib
import json
import math
from pathlib import Path
import time
import uuid

from legacy import (PLAN, FILE_SHA256, ROOT, digest, validate, missing_fields,
                    build_request, build_contract, match_groups, RetryCursor,
                    evaluate_result, freeze_support)
from step_preflight import check_step
from store import Store, encode

BIND = ('session_id', 'plan_sha256', 'quest_attempt_id', 'wave', 'turn', 'phase',
        'state_version', 'party_generation', 'card_generation', 'frame_id', 'captured_at')
TERMINAL = ('stopped', 'succeeded', 'paused', 'uncertain', 'reentry_required')
ACTIVE_OP = ('intent', 'dispatched', 'returned', 'uncertain')


def uid():
    return uuid.uuid4().hex


def finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def same(a, b):
    return type(a) is type(b) and a == b


class Rejected(ValueError):
    pass


class Bridge:
    def __init__(self, directory, clock=time.time, monitor_directory=None, candidate_file=None):
        self.store = Store(directory)
        self.clock = clock
        self.monitor_directory = monitor_directory
        self.candidate_file = candidate_file

    def initialize(self):
        raw = PLAN.read_bytes()
        if hashlib.sha256(raw).hexdigest() != FILE_SHA256:
            raise Rejected('baseline_file_changed: review and freeze explicitly')
        plan = json.loads(raw.decode('utf-8-sig'))
        validate(plan)
        request = build_request(plan)
        with self.store.transaction() as db:
            if db.execute('SELECT 1 FROM state').fetchone():
                raise Rejected('session_exists: never reset progress in place')
            if self.store.stop_file.exists():
                raise Rejected('stop_latched: create a new session directory')
            s = dict(schema_version='automata-bridge-state-1', session_id=uid(),
                     plan_sha256=request['plan_sha256'], plan_file_sha256=FILE_SHA256,
                     quest_attempt_id=uid(), wave=1, turn=1, phase='awaiting_observation',
                     state_version=0, party_generation=0, card_generation=0,
                     frame_id=None, captured_at=None, observation=None,
                     handoff=request, cursor=0, retry=None, used_actions=[],
                     pending_operation=None, restore_checkpoint=None,
                     collector_binding=None, collector_watermark=None,
                     mode='offline_fake_only', device_dispatch=False, game_actions=0,
                     fake_dispatches=0, reason='no_current_observation')
            self.store.save(db, s)
            self.store.event(db, 'session_created', session_id=s['session_id'], plan_sha256=s['plan_sha256'])
        return self.get_state()

    def _check_plan(self, s):
        if digest(s['handoff']['plan']) != s['plan_sha256'] or s['handoff']['plan_sha256'] != s['plan_sha256']:
            raise Rejected('persisted_plan_hash_mismatch')

    def _sync_stop(self, db, s):
        if self.store.stop_file.exists() and s['phase'] != 'stopped':
            s.update(phase='stopped', reason='independent_stop', state_version=s['state_version']+1)
            self.store.save(db, s)
            self.store.event(db, 'stopped', pending_operation=s['pending_operation'])

    def _public(self, s):
        view = {k: deepcopy(v) for k, v in s.items() if k != 'handoff'}
        view['observation_fresh'] = self._fresh(s.get('captured_at'))
        view['field_evidence_kind'] = 'synthetic_test_double' if s['observation'] else 'unknown'
        view['live_observation'] = False
        view['context_kind'] = 'offline_plan_or_synthetic'
        view['live_battle_context'] = dict(wave=None, turn=None, scene=None)
        return view

    def get_state(self):
        with self.store.transaction() as db:
            s = self.store.state(db); self._check_plan(s); self._sync_stop(db, s)
            return self._public(s)

    def validate_plan(self):
        with self.store.connect() as db:
            s = self.store.state(db); self._check_plan(s)
        plan = s['handoff']['plan']
        validate(plan)
        return dict(schema_version='automata-bridge-plan-review-1', valid=True,
                    plan_sha256=s['plan_sha256'], file_sha256=s['plan_file_sha256'],
                    baseline=str(PLAN.relative_to(ROOT)), user_configuration_confirmed=True,
                    configuration_pending=[], legacy_pending=missing_fields(plan),
                    runtime_pending=['BBC semantic adapter', 'live identity and card binding',
                        'unique Boss bar binding', 'independent critical/Break result fusion',
                        'general restore/reentry acceptance'],
                    current_unknown=['current quest', 'current party', 'current skills', 'current frame'],
                    device_dispatch=False,
                    note='Only the exact reviewed baseline is supported. Legacy Break-slot warning is a runtime binding gap.')

    def load_plan_snapshot(self):
        with self.store.connect() as db:
            s = self.store.state(db); self._check_plan(s)
        return dict(handoff=s['handoff'], review=self.validate_plan(),
                    predicted_contract=build_contract(s['handoff']))

    def _fresh(self, stamp):
        return finite(stamp) and 0 <= self.clock()-stamp <= 5

    def _context(self, s):
        return {k: s[k] for k in BIND}

    def _validate_observation(self, db, s, obs, after=None):
        if (not isinstance(obs, dict) or obs.get('evidence_kind') != 'synthetic_test_double' or
                obs.get('schema_version') != 'automata-bridge-observation-1'):
            raise Rejected('only_explicit_synthetic_observations_supported')
        for key in ('session_id', 'plan_sha256', 'quest_attempt_id', 'wave', 'turn'):
            if not same(obs.get(key), s[key]):
                raise Rejected('observation_context_mismatch:'+key)
        if not self._fresh(obs.get('captured_at')):
            raise Rejected('stale_or_future_observation')
        if (not isinstance(obs.get('frame_id'), str) or not obs['frame_id'] or
                db.execute('SELECT 1 FROM frames WHERE id=?', (obs['frame_id'],)).fetchone()):
            raise Rejected('duplicate_or_missing_frame')
        if s['captured_at'] is not None and obs['captured_at'] <= s['captured_at']:
            raise Rejected('out_of_order_frame')
        increment = 1 if after and after['kind'] in ('swap', 'restore') else 0
        for key in ('party_generation', 'card_generation'):
            if not same(obs.get(key), s[key]+increment):
                raise Rejected('observation_generation_mismatch:'+key)
        slots = obs.get('party_slots')
        ids = {m['party_member_id'] for m in s['handoff']['plan']['party']}
        if (not isinstance(slots, dict) or set(slots) != ids or
                any(type(v) is not int for v in slots.values()) or sorted(slots.values()) != [1,2,3,4,5,6]):
            raise Rejected('party_identity_unknown')
        if obs.get('front') != {k:v for k,v in slots.items() if v <= 3}:
            raise Rejected('front_slots_disagree')
        if s['observation'] and not increment and slots != s['observation']['party_slots']:
            raise Rejected('unannounced_identity_change')
        required=('party_slots','cards','skills','enemy','hp_np')
        if s.get('observation_profile')=='synthetic-pages-1':
            if obs.get('scene')=='battle_attack_marker' and (after is None or after['kind'] in ('skill','sl_skill','swap')):
                required=('party_slots','skills')
            elif obs.get('scene')=='battle_cards' and after is None:
                required=('party_slots','cards')
            # Attack and restore retain their existing full evidence contract.
        if not isinstance(obs.get('field_evidence'), dict) or any(
                obs['field_evidence'].get(k) != obs['frame_id'] for k in required):
            raise Rejected('missing_corresponding_field_evidence')

    def enable_synthetic_pages(self):
        """Local offline R2 integration only; cannot promote a native session."""
        with self.store.transaction() as db:
            s=self.store.state(db);self._check_plan(s);self._sync_stop(db,s)
            if s['mode']!='offline_fake_only' or s['pending_operation'] or s['phase'] in TERMINAL:
                raise Rejected('synthetic_page_profile_requires_idle_fake_session')
            if s.get('observation_profile')!='synthetic-pages-1':
                s.update(observation_profile='synthetic-pages-1',state_version=s['state_version']+1)
                self.store.save(db,s);self.store.event(db,'synthetic_page_profile_enabled')
        return self.get_state()

    def _planning_view(self,s):
        if s.get('observation_profile')=='synthetic-pages-1' and (s.get('retry') or {}).get('phase')!='restore':
            from execution_pages import planning_state
            return planning_state(s,self.clock(),'bridge-wall-v1')
        return s

    def _apply_observation(self, db, s, obs):
        db.execute('INSERT INTO frames VALUES(?)', (obs['frame_id'],))
        s['observation'] = deepcopy(obs)
        for key in ('frame_id', 'captured_at', 'party_generation', 'card_generation'):
            s[key] = obs[key]
        s['state_version'] += 1

    def ingest_fake_observation(self, obs):
        """Local fixture producer API; deliberately absent from MCP/model tools."""
        with self.store.transaction() as db:
            s = self.store.state(db); self._check_plan(s); self._sync_stop(db, s)
            if s['pending_operation'] or s['phase'] in TERMINAL:
                raise Rejected('pending_or_terminal_session')
            self._validate_observation(db, s, obs)
            self._apply_observation(db, s, obs)
            if s['phase'] == 'awaiting_observation':
                expected = {m['party_member_id']:m['initial_slot'] for m in s['handoff']['plan']['party']}
                if obs['party_slots'] != expected:
                    raise Rejected('initial_party_mismatch')
                s['phase'] = 'regular'
            self.store.save(db, s)
            self.store.event(db, 'observation_accepted', frame_id=s['frame_id'], state_version=s['state_version'])
        return self.get_state()

    def _match(self, s):
        s=self._planning_view(s)
        obs = s['observation']; cards = obs.get('cards')
        if (not isinstance(cards, list) or len(cards) != 5 or
                any(not isinstance(c, dict) or c.get('owner') not in obs['front'] or
                    c.get('color') not in ('Q','A','B') or c.get('selectable') is not True or
                    type(c.get('slot')) is not int for c in cards)):
            raise Rejected('five_complete_selectable_cards_required')
        groups = [dict(g, attack_order=g['attack_sequence']) for g in s['handoff']['plan']['turns'][0]['groups']]
        return match_groups(cards, groups)

    def _retry(self, s, match):
        if s['retry'] is None:
            cur = RetryCursor([g['group_id'] for g in match['groups'] if g['status'] == 'available'],
                              [a['action_id'] for a in s['handoff']['plan']['turns'][0]['sl_actions']])
        else:
            cur = RetryCursor.__new__(RetryCursor); cur.__dict__.update(deepcopy(s['retry']))
        return cur

    def _next(self, s):
        if s['phase'] in TERMINAL or s['pending_operation']:
            raise Rejected('session_'+s['phase'] if not s['pending_operation'] else 'operation_pending_reconcile_first')
        if not self._fresh(s['captured_at']) or s['observation'] is None:
            raise Rejected('fresh_observation_required')
        s=self._planning_view(s)
        plan = s['handoff']['plan']; turn = plan['turns'][0]; obs = s['observation']
        match = self._match(s)
        if match['status'] == 'missing':
            raise Rejected('local_reentry_required_missing_cards')
        if match['status'] != 'available' or any(g['status'] == 'unknown' for g in match['groups']):
            raise Rejected('card_group_unknown')
        if s['cursor'] < len(turn['regular_actions']):
            action = turn['regular_actions'][s['cursor']]
            checked = check_step(plan, action, obs)
            if checked['blockers']:
                raise Rejected(','.join(checked['blockers']))
            return dict(kind=action['kind'], source_action_id=action['action_id'],
                        semantic=checked['action']), match
        cur = self._retry(s, match)
        kind, ident = cur.next_action()
        if kind == 'attack':
            g = next(g for g in turn['groups'] if g['group_id'] == ident)
            m = next(g for g in match['groups'] if g['group_id'] == ident)
            if m['status'] != 'available' or not m['attack_complete']:
                raise Rejected('selected_player_group_not_available')
            if obs.get('scene') != 'battle_attack_marker':
                raise Rejected('attack_scene_unverified')
            if obs.get('enemy', {}).get('count') != 1 or not obs.get('enemy', {}).get('binding_id'):
                raise Rejected('unique_boss_binding_unknown')
            return dict(kind='attack', group_id=ident, slots=m['slots'],
                        semantic=deepcopy(g['attack_sequence'])), match
        if kind == 'skill':
            a = next(a for a in turn['sl_actions'] if a['action_id'] == ident)
            checked = check_step(plan, a, obs)
            if checked['blockers']: raise Rejected(','.join(checked['blockers']))
            return dict(kind='sl_skill', source_action_id=ident, semantic=checked['action']), match
        if kind == 'restore':
            return dict(kind='restore', semantic={'rule':'same_turn_checkpoint_no_regular_replay'}), match
        raise Rejected('local_reentry_required_exhausted' if kind == 'retreat_required' else 'retry_'+kind)

    def _preview(self, s):
        result = dict(schema_version='automata-bridge-preview-1', context=self._context(s),
                      allowed_actions=[], blockers=[], device_dispatch=False,
                      executor='fake_only', local_realtime_owner=['critical','Break','immediate_close','STOP','restore'])
        result['candidate_blockers']=deepcopy(s.get('candidate_observation',{}).get('blockers',[]))
        try:
            action, match = self._next(s)
            token = digest(dict(context=self._context(s), action=action))
            result['allowed_actions'] = [dict(action_id=token[:32], idempotency_key=token, action=action)]
            result['match'] = match
            result['decision_deadline'] = s['captured_at']+5
        except (Rejected, ValueError, KeyError, TypeError) as exc:
            result['blockers'].append(str(exc))
        return result

    def preview_next_step(self):
        with self.store.transaction() as db:
            s = self.store.state(db); self._check_plan(s); self._sync_stop(db, s)
            return self._preview(s)

    def submit_decision(self, decision):
        from schemas import validate_decision
        validate_decision(decision)
        if decision['choice'] == 'stop':
            return self.stop_session()
        with self.store.transaction() as db:
            s = self.store.state(db); self._check_plan(s); self._sync_stop(db, s)
            old = self.store.operation(db, idem=decision['idempotency_key'])
            if old:
                if old['decision'] != decision:
                    raise Rejected('idempotency_key_conflict')
                return old
            if decision['choice'] == 'pause':
                s.update(phase='paused', reason='model_pause', state_version=s['state_version']+1)
                self.store.save(db, s); self.store.event(db, 'model_paused')
                return dict(status='paused', device_dispatch=False)
            for key in BIND:
                if not same(decision['context'].get(key), s[key]):
                    raise Rejected('decision_context_mismatch:'+key)
            preview = self._preview(s)
            if not preview['allowed_actions']:
                raise Rejected(';'.join(preview['blockers']))
            allowed = preview['allowed_actions'][0]
            if any(decision[k] != allowed[k] for k in ('action_id', 'idempotency_key')):
                raise Rejected('action_not_in_allowed_set')
            op = dict(operation_id=uid(), action_id=allowed['action_id'], idempotency_key=allowed['idempotency_key'],
                      decision=deepcopy(decision), action=allowed['action'], context=preview['context'],
                      status='intent', created_at=self.clock(), deadline=preview['decision_deadline'],
                      native_return=None, effect=None, device_dispatch=False, executor='fake_only')
            s['pending_operation'] = op['operation_id']; s['state_version'] += 1
            self.store.save_operation(db, op); self.store.save(db, s)
            self.store.event(db, 'intent', operation_id=op['operation_id'], action_id=op['action_id'],
                             context=op['context'], action=op['action'])
            return op

    def _uncertain(self, db, s, op, reason):
        op.update(status='uncertain', reason=reason)
        if s['phase'] != 'stopped': s.update(phase='uncertain', reason=reason)
        s['state_version'] += 1
        self.store.save_operation(db, op); self.store.save(db, s)
        self.store.event(db, 'uncertain', operation_id=op['operation_id'], reason=reason)

    def run_pending(self, executor):
        # There is deliberately no live executor injection hook in this release.
        from fake import FakeExecutor
        if type(executor) is not FakeExecutor:
            raise Rejected('only_builtin_fake_executor_allowed')
        with self.store.owner():
            with self.store.transaction() as db:
                s = self.store.state(db); self._check_plan(s); self._sync_stop(db, s)
                if not s['pending_operation']: return None
                op = self.store.operation(db, operation_id=s['pending_operation'])
                if op['status'] != 'intent':
                    if op['status'] in ('dispatched','returned'):
                        self._uncertain(db,s,op,'worker_restarted_reconciliation_required')
                    return op
                if s['phase'] in TERMINAL or self.clock() > op['deadline'] or not self._fresh(s['captured_at']):
                    op.update(status='cancelled', reason='stop_or_model_deadline')
                    s.update(pending_operation=None, state_version=s['state_version']+1)
                    if s['phase'] not in TERMINAL: s.update(phase='paused', reason='model_deadline')
                    self.store.save_operation(db,op); self.store.save(db,s)
                    self.store.event(db,'cancelled',operation_id=op['operation_id'],reason=op['reason'])
                    return op
                # Recheck the persisted semantic choice under the single worker lock.
                candidate = deepcopy(s); candidate['pending_operation'] = None
                action, match = self._next(candidate)
                if action != op['action']:
                    raise Rejected('pre_dispatch_action_changed')
                if s['retry'] is None and action['kind'] in ('attack','sl_skill','restore'):
                    s['retry'] = deepcopy(self._retry(s,match).__dict__)
                if action['kind'] == 'attack':
                    s['restore_checkpoint'] = {k:deepcopy(s['observation'].get(k)) for k in
                                               ('party_slots','hp','np','skill_available','cooldowns','enemy')}
                op.update(status='dispatched', dispatched_at=self.clock())
                s['fake_dispatches'] += 1
                self.store.save_operation(db,op); self.store.save(db,s)
                self.store.event(db,'dispatched',operation_id=op['operation_id'],executor='fake_only')
            # No SQLite lock is held over native work. STOP is independently writable.
            try:
                if self.store.stop_file.exists():
                    raise Rejected('stop_at_dispatch_boundary_no_input')
                reply, effect = executor.dispatch(op, deepcopy(s), self.clock)
                with self.store.transaction() as db:
                    current = self.store.state(db); self._sync_stop(db,current)
                    if reply.get('operation_id') != op['operation_id'] or reply.get('action_id') != op['action_id']:
                        raise Rejected('uncorrelated_native_reply')
                    op.update(status='returned', native_return=reply)
                    self.store.save_operation(db,op)
                    self.store.event(db,'returned',operation_id=op['operation_id'],native_return=reply)
                return self.confirm_effect(op['operation_id'], effect)
            except Exception as exc:
                with self.store.transaction() as db:
                    current=self.store.state(db); self._sync_stop(db,current)
                    self._uncertain(db,current,op,str(exc))
                return op

    def confirm_effect(self, operation_id, effect, reconciliation=False):
        with self.store.transaction() as db:
            s=self.store.state(db); self._check_plan(s); self._sync_stop(db,s)
            op=self.store.operation(db,operation_id=operation_id)
            if not op or s['pending_operation'] != operation_id or op['status'] not in ('returned','uncertain','dispatched'):
                raise Rejected('effect_has_no_pending_operation')
            if op['status'] != 'returned' and not reconciliation:
                raise Rejected('explicit_reconciliation_required')
            if s['phase'] == 'stopped':
                raise Rejected('stop_latched_effect_requires_manual_review')
            if (not isinstance(effect,dict) or effect.get('operation_id') != operation_id or
                    effect.get('action_id') != op['action_id'] or effect.get('confirmed') is not True):
                raise Rejected('effect_not_confirmed_or_correlated')
            obs=effect['observation']; action=op['action']; kind=action['kind']
            self._validate_observation(db,s,obs,action)
            if not finite(op.get('dispatched_at')) or obs['captured_at'] <= op['dispatched_at']:
                raise Rejected('effect_frame_predates_dispatch')
            if kind in ('skill','sl_skill','swap'):
                if s.get('observation_profile')=='synthetic-pages-1':
                    from execution_pages import skill_effect
                    skill_effect(action,op.get('pre_observation') or s['observation'],obs)
                aid=action['source_action_id']
                if obs.get('skill_available',{}).get(aid) is not False or not obs.get('cooldowns',{}).get(aid):
                    raise Rejected('skill_effect_evidence_missing')
                if kind == 'swap':
                    a=action['semantic']; expected=deepcopy(s['observation']['party_slots'])
                    expected[a['out_ref']],expected[a['in_ref']]=expected[a['in_ref']],expected[a['out_ref']]
                    if obs['party_slots'] != expected:
                        raise Rejected('swap_identity_effect_mismatch')
                if aid in s['used_actions']:
                    raise Rejected('used_skill_must_not_replay')
                s['used_actions'].append(aid)
                if kind == 'sl_skill':
                    cur=self._retry(s,None); cur.acknowledge('skill','passed'); s['retry']=cur.__dict__
                else: s['cursor'] += 1
            elif kind == 'restore':
                checkpoint=s['restore_checkpoint']
                if not checkpoint or any(obs.get(k) != v for k,v in checkpoint.items()):
                    raise Rejected('restore_checkpoint_mismatch')
                cur=self._retry(s,None); cur.acknowledge('restore','passed'); s['retry']=cur.__dict__
            elif kind == 'attack':
                result=effect.get('result',{})
                if result.get('enemy_binding_id') != s['observation']['enemy']['binding_id']:
                    raise Rejected('result_enemy_unbound')
                if result.get('group_id') != action['group_id'] or result.get('slots') != action['slots']:
                    raise Rejected('result_card_binding_mismatch')
                outcome=evaluate_result([c['require_critical'] for c in action['semantic']],
                    result.get('actual_critical',[]),True,result.get('break_observed'),result.get('attack_finished'))
                cur=self._retry(s,None); cur.acknowledge('attack',outcome); s['retry']=cur.__dict__
                s['phase']={'passed':'succeeded','unknown':'paused','failed':'retry'}[outcome]
                s['reason']='T1_success_stop_no_T2' if outcome=='passed' else 'local_result_'+outcome
                if cur.phase == 'retreat_required': s['phase']='reentry_required'
            self._apply_observation(db,s,obs)
            if s['phase'] == 'uncertain': s['phase']='regular' if s['cursor'] < 10 else 'retry'
            s['pending_operation']=None
            op.update(status='effect_confirmed',effect=deepcopy(effect),reconciled=reconciliation)
            self.store.save_operation(db,op); self.store.save(db,s)
            self.store.event(db,'effect_confirmed',operation_id=operation_id,frame_id=obs['frame_id'],
                             cursor=s['cursor'],phase=s['phase'],reconciled=reconciliation)
        return op

    def model_timeout(self):
        with self.store.transaction() as db:
            s=self.store.state(db); self._sync_stop(db,s)
            if s['phase'] not in TERMINAL:
                s.update(phase='paused',reason='model_timeout',state_version=s['state_version']+1)
                self.store.save(db,s); self.store.event(db,'model_timeout',policy='pause_no_new_actions')
        return self.get_state()

    def stop_session(self):
        self.store.stop()
        # STOP acknowledgement does not depend on a busy database or native call.
        return dict(status='stop_latched',device_dispatch=False,game_closed=False,
                    pending_native_call='cannot_be_retracted',path=str(self.store.stop_file))

    def get_operation(self, operation_id):
        with self.store.connect() as db:
            op=self.store.operation(db,operation_id=operation_id)
        if not op: raise Rejected('unknown_operation_id')
        return op

    def get_events(self, after=0, limit=50):
        if type(after) is not int or after < 0 or type(limit) is not int or not 1 <= limit <= 100:
            raise Rejected('invalid_event_page')
        with self.store.connect() as db:
            rows=db.execute('SELECT seq,stamp,body FROM events WHERE seq>? ORDER BY seq LIMIT ?', (after,limit)).fetchall()
        return dict(events=[dict(seq=i,stamp=t,**json.loads(b)) for i,t,b in rows],
                    next_cursor=rows[-1][0] if rows else after,device_dispatch=False)

    def get_capabilities(self):
        return json.loads((Path(__file__).parent/'capabilities.json').read_text(encoding='utf-8'))

    def read_monitor(self):
        from monitor_reader import read_monitor
        from clock_contract import read_clock
        # Read host clock before taking SQLite lock; never start a game collector.
        now=read_clock() if self.monitor_directory else None
        with self.store.transaction() as db:
            s=self.store.state(db); self._check_plan(s); self._sync_stop(db,s)
            attachment=s.get('collector_binding')
            identity=attachment['identity'] if attachment else None
            expected={k:s[k] for k in ('session_id','plan_sha256','quest_attempt_id','wave','turn',
                                      'phase','state_version','card_generation')}
            expected['identity_generation']=s['party_generation']
            r=read_monitor(self.monitor_directory,expected,identity,s.get('collector_watermark'),now)
            if attachment and self.monitor_directory and attachment['directory']!=str(Path(self.monitor_directory).resolve()):
                r.setdefault('blockers',[]).append('collector_directory_mismatch')
                r.update(fresh=False,live_observation=False,current_capture_candidate=False,next_watermark=None,is_new_frame=False,
                         layer='candidate',verified_observation=None,status='quarantined')
            if r.get('next_watermark') and r.get('is_new_frame'):
                s['collector_watermark']=r['next_watermark'];self.store.save(db,s)
                self.store.event(db,'candidate_frame_read',frame_id=r['next_watermark']['frame_id'],
                                 verified_for_execution=False)
            if r.get('fresh') and r.get('candidate',{}).get('schema_version') in (
                    'automata-observation-envelope-1','automata-observation-envelope-2'):
                from entity_binding import bind_entities
                entities=bind_entities(r['candidate'],r,s.get('entity_bindings'))
                s['entity_bindings']=entities['book'];self.store.save(db,s)
                r['local_entity_bindings']=entities
            # No candidate/verified file data is ingested into the fake execution observation.
            return r

    def read_candidates(self):
        """Read configured 03 offline output; preserve original clock/context."""
        from candidate_reader import read_candidates
        result=read_candidates(self.candidate_file)
        if result['status']=='not_configured':return result
        with self.store.transaction() as db:
            s=self.store.state(db);self._check_plan(s);self._sync_stop(db,s)
            before=s.get('candidate_observation',{})
            summary={k:deepcopy(result[k]) for k in ('status','source_file','publication_sha256','original_frame',
                'original_context','fields','blockers','clock','fresh','verified_for_execution','live_observation')}
            s['candidate_observation']=summary;self.store.save(db,s)
            if before.get('publication_sha256')!=result['publication_sha256']:
                self.store.event(db,'historical_03_candidates_read',publication_sha256=result['publication_sha256'],
                    frame_id=result['original_frame']['frame_id'],original_frame_hash_matches=True)
        return result

    def review_native_frame_timing(self, state, operation, frame):
        from native_observation import review_timing
        from clock_contract import read_clock
        return review_timing(state,operation,frame,read_clock())

    def prepare_native_observation(self, operation_id):
        """Local 01 interface, never a model tool. Reading does not create intent."""
        from native_observation import project_native
        operation=self.get_operation(operation_id)
        review=self.read_monitor()
        return dict(frame=project_native(review,operation_id,review.get('local_entity_bindings')),
                    review=review,device_dispatch=False,dispatch_blockers=['native_runtime_not_accepted'])

    def review_native_observation(self, state, operation, frame):
        """Safe inside 01's existing transaction: no nested database acquisition."""
        from monitor_reader import read_monitor
        from native_observation import binding_from_state,verify_projection
        from entity_binding import bind_entities
        from clock_contract import read_clock
        now=read_clock();attachment=state.get('collector_binding')
        kind=operation.get('action',{}).get('kind');steps=operation.get('native_steps',[])
        required=['scene','battle_context','party_slots','controls']
        if kind in ('skill','sl_skill','swap'):required+=['skills','input_profile']
        if kind=='swap':required+=['mystic_code']
        if kind=='attack':required+=['cards']
        if steps:required+=['previous_step_effect']
        review=read_monitor(self.monitor_directory,binding_from_state(state),
            attachment['identity'] if attachment else None,state.get('collector_watermark'),now,required)
        entities=None
        if review.get('fresh'):
            entities=bind_entities(review['candidate'],review,state.get('entity_bindings'))
        result=verify_projection(review,state,operation,frame,now,entities,required)
        if not attachment or not self.monitor_directory or attachment['directory']!=str(Path(self.monitor_directory).resolve()):
            result['blockers'].append('native_collector_directory_unbound');result['observation_valid']=False
        if self.store.stop_file.exists():
            result['blockers'].append('independent_stop');result['observation_valid']=False
        # There is no live dispatch approval API/flag in this release. The data
        # verifier is usable without pretending 01's host and owner are accepted.
        result['dispatch_blockers']=['native_runtime_not_accepted','native_action_authorization_absent']
        result['valid_for_execution']=False
        return result

    def validate_native_observation(self, state, operation, frame):
        return self.review_native_observation(state,operation,frame)['valid_for_execution']

    def bind_monitor(self, identity):
        """Local CLI configuration only; not exposed to the model as a tool."""
        from observation_contract import IDENTITY,validate_shape
        validate_shape(identity,IDENTITY)
        if self.monitor_directory is None:raise Rejected('monitor_directory_required')
        binding=dict(directory=str(Path(self.monitor_directory).resolve()),identity=deepcopy(identity))
        with self.store.transaction() as db:
            s=self.store.state(db);self._check_plan(s);self._sync_stop(db,s)
            if s['pending_operation'] or s['phase'] in TERMINAL:raise Rejected('collector_binding_requires_idle_session')
            if s.get('collector_binding')!=binding:
                s.update(collector_binding=binding,collector_watermark=None,state_version=s['state_version']+1)
                self.store.save(db,s);self.store.event(db,'collector_identity_bound',binding=binding)
        return self.get_state()

    def get_evidence(self, evidence_id):
        # Allowlist IDs only; never arbitrary filesystem paths from the model.
        paths={'capabilities':Path(__file__).parent/'capabilities.json',
               'sl_acceptance':ROOT/'dev/fgo_automata/evidence/bbq_sl_20261021/ACCEPTANCE.md',
               'bridge_acceptance':ROOT/'docs/BRIDGE06_ACCEPTANCE_2026-10-23.md',
               'observation_contract':ROOT/'docs/BRIDGE06_OBSERVATION_CONTRACT_2026-10-24.md',
               'connection_guide':Path(__file__).parent/'README.md',
               'local_acceptance':ROOT/'docs/BRIDGE06_ACCEPTANCE_2026-10-24.md',
               'protocol_result':Path(__file__).parent/'evidence/20261023/protocol-final/result.json',
               'codex_readonly_result':Path(__file__).parent/'evidence/20261023/codex-final/result.json',
               'source_baseline':Path(__file__).parent/'evidence/20261024/source-baseline.json',
               'integration_acceptance':ROOT/'docs/BRIDGE06_INTEGRATION_2026-10-25.md',
               'integration_contract':ROOT/'docs/BRIDGE06_R1_R3_HANDOFF_2026-10-24.md',
               'integration_result':Path(__file__).parent/'evidence/20261024-r1r3/integration-final/result.json'}
        paths.update(task_service_contract=ROOT/'docs/GENERAL_TASK_SERVICE06_2026-10-26.md',
            task_service_demo=Path(__file__).parent/'evidence/general_tasks_20261026/demo-final/result.json')
        paths.update(stage06_acceptance=ROOT/'docs/STAGE06_API_ACCEPTANCE_2026-10-29.md',
            stage06_result=Path(__file__).parent/'evidence/stage06_20261029/replay-02/result.json')
        paths.update(t1_session_contract=ROOT/'docs/T1_TASK_SESSION06_2026-10-30.md',
            t1_session_result=Path(__file__).parent/'evidence/t1_session06_20261030/integration-summary.json')
        paths.update(owner_bootstrap_contract=ROOT/'docs/TASK_OWNER_BOOTSTRAP06_2026-10-30.md',
            owner_bootstrap_result=Path(__file__).parent/'evidence/bootstrap06_20261030/result.json')
        if evidence_id not in paths: raise Rejected('unknown_evidence_id')
        path=paths[evidence_id]; raw=path.read_bytes()
        return dict(evidence_id=evidence_id,path=str(path.relative_to(ROOT)),
                    sha256=hashlib.sha256(raw).hexdigest(),text=raw.decode('utf-8-sig')[:24000],
                    truncated=len(raw.decode('utf-8-sig'))>24000,device_dispatch=False)
