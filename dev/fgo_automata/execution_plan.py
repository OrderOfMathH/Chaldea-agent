"""01 generic plan consumer over the original 06 Bridge and SQLite journal.

Creates offline or inert supervised-trial tasks. NativeStepRunner remains the
primitive executor; no raw handle, lifecycle or worker is constructed.
"""
from copy import deepcopy
import hashlib
import json
from itertools import permutations
from pathlib import Path
import sys

BRIDGE = Path(__file__).resolve().parents[1] / 'codex_bridge'
if str(BRIDGE) not in sys.path:
    sys.path.insert(0, str(BRIDGE))
from core import Bridge, Rejected, TERMINAL, uid, finite, same
from legacy import digest, validate, build_request, match_groups, RetryCursor, evaluate_result
from plan_semantics import review, transition, diagnostic
from step_preflight import check_step
from execution_pages import planning_state, identity

PRODUCTION_BLOCKERS = ['native_v2_input_effect_not_accepted',
    'current_card_identity_evidence_not_accepted', 'owned_device_runtime_not_accepted',
    'production_visual_and_control_evidence_not_accepted', 'game_action_authorization_missing']


def capability_matrix():
    supported = ['skill', 'party_target', 'skill_confirmation', 'swap', 'normal_cards', 'np',
        'candidate_priority', 'actual_per_card_critical', 'break_after_extra', 'sl_order',
        'strict_support_reentry', 'turn_transition', 'success_stop', 'wave_local_turn', 'stop_and_journal',
        'lilith_no_instant_death', 'master_210_skill1', 'pause_on_missing', 'battle_settlement_observation']
    unsupported = ['enemy_skill_target', 'hp_condition',
        'arbitrary_branch', 'multi_enemy_break', 'dynamic_party_death']
    return dict(schema_version='automata-plan-capabilities-1', plan_features=supported,
        capabilities=[dict(feature=f, status='offline_supported', production_accepted=False) for f in supported] +
                     [dict(feature=f, status='unsupported', production_accepted=False) for f in unsupported],
        device_dispatch=False, live_adapter_available=False, executor='NativeStepRunner',
        scoped_trial_adapter_available=True, trial_api='OwnedRuntime',
        trial_production_accepted=False,
        production_blockers=list(PRODUCTION_BLOCKERS))


def _rules_supported(turn):
    rules = turn.get('editor_rules') or {}
    return (not set(rules)-{'success','failure','unknown','hp_compare','hp_target','hp_value'} and
            rules.get('hp_compare') in (None, '不添加') and
            rules.get('failure') in (None, '沿用原SL顺序', '暂停核对') and
            rules.get('unknown') in (None, '暂停核对') and
            rules.get('success') in (None, '沿用原计划', '下一回合', '停止'))


def plan_preflight(plan, scope):
    """Recompute shared review; return structured unsupported, never permission."""
    caps = capability_matrix()
    report = review(plan, capabilities=caps, allowed_scope=scope)
    errors = []
    valid = (isinstance(scope, dict) and type(scope.get('first_turn')) is int and
             type(scope.get('last_turn')) is int and
             1 <= scope['first_turn'] <= scope['last_turn'] <= len(plan.get('turns', [])))
    for d in report['diagnostics']:
        i = d.get('turn_index')
        if valid and i is not None and not scope['first_turn'] <= i+1 <= scope['last_turn']:
            continue
        if d['code'] == 'editor_rules_unsupported' and i is not None and _rules_supported(plan['turns'][i]):
            continue  # 01 now consumes only these exact 02 projections.
        if d['layer'] in ('structure','configuration','executor_support','scope'):
            errors.append(deepcopy(d))
    if not valid:
        errors.append(dict(code='scope_required', layer='scope', path='requested_scope', message='Explicit bound range required'))
    if valid:
        for i in range(scope['first_turn']-1, scope['last_turn']):
            for key in ('regular_actions','sl_actions'):
                for ai,a in enumerate(plan['turns'][i].get(key) or []):
                    master_supported=(plan.get('mystic_code',{}).get('id')==210 and a.get('skill')==1 and a.get('target_ref') is None)
                    feature = ('master_skill' if a.get('actor_ref') == 'master' and not master_supported else
                               'enemy_skill_target' if a.get('target_ref') in ('enemy1','enemy2','enemy3') else None)
                    if feature:
                        errors.append(diagnostic(plan, 'turns[%d].%s[%d]'%(i,key,ai),
                            feature+'_unsupported', feature+' has no accepted native route', 'executor_support',i,ai))
    return dict(schema_version='automata-execution-plan-review-1',
        status='unsupported' if any(d.get('layer')=='executor_support' for d in errors) else 'blocked' if errors else 'offline_ready',
        plan_sha256=digest(plan), plan_id=plan.get('plan_id'), revision=plan.get('revision'),
        requested_scope=deepcopy(scope), diagnostics=errors, shared_review=report,
        capabilities=caps, device_dispatch=False, production_ready=False,
        production_blockers=list(PRODUCTION_BLOCKERS))


def _turn(s):
    return s['handoff']['plan']['turns'][s['turn_index']]


def _attack_binding(obs, seq):
    normals = [c for c in seq if c['card_kind']=='normal']
    selected = next((chosen for chosen in permutations(obs['cards'], len(normals)) if all(
        c.get('owner')==a['owner_ref'] and c.get('color')==a['color'] and c.get('selectable') is True
        for c,a in zip(chosen,normals))), None)
    if selected is None:
        return None
    slots = iter(c['slot'] for c in selected)
    return [next(slots) if c['card_kind']=='normal' else obs['front'].get(c['owner_ref']) for c in seq]


class PlanBridge(Bridge):
    """Plan strategy for the original Bridge, not a parallel state machine.

    Inherits submit_decision, operation/event storage, owner lock, STOP,
    uncertainty, native validation and skill/restore cursor acknowledgement.
    Overrides fixed-T1 plan selection, matching and attack/turn completion only.
    """
    def initialize_plan(self, plan, scope, file_sha256=None, *, result_review_only=False, task_mode='offline_fake_only'):
        if task_mode not in ('offline_fake_only','supervised_trial'):raise Rejected('task_mode_unsupported')
        if result_review_only and task_mode!='offline_fake_only':raise Rejected('review_must_remain_offline')
        checked=plan_preflight(plan,scope)
        # A review task consumes incomplete/unaccepted result contracts only.
        # It never advertises an executable plan or permits _next/native input.
        review_errors=[d for d in checked['diagnostics'] if d.get('layer') in ('structure','scope')]
        if (not result_review_only and checked['status']!='offline_ready') or (result_review_only and review_errors):
            raise Rejected('plan_not_supported:'+json.dumps(checked['diagnostics'],ensure_ascii=False))
        request=build_request(plan,scope)
        t=plan['turns'][scope['first_turn']-1]
        with self.store.transaction() as db:
            if db.execute('SELECT 1 FROM state').fetchone():raise Rejected('session_exists: never reset progress in place')
            if self.store.stop_file.exists():raise Rejected('stop_latched')
            s=dict(schema_version='automata-bridge-state-1',session_id=uid(),
                plan_sha256=request['plan_sha256'],plan_file_sha256=file_sha256,
                plan_id=plan['plan_id'],plan_revision=plan.get('revision'),requested_scope=deepcopy(scope),
                run_binding_sha256=digest(dict(plan_sha256=request['plan_sha256'],scope=scope,revision=plan.get('revision'))),
                quest_attempt_id=uid(),wave=t['wave'],turn=t.get('battle_turn',t['turn']),
                turn_index=scope['first_turn']-1,turn_id=t['turn_id'],phase='awaiting_observation',
                state_version=0,party_generation=0,card_generation=0,frame_id=None,captured_at=None,
                observation=None,handoff=request,cursor=0,retry=None,used_actions=[],
                pending_operation=None,restore_checkpoint=None,collector_binding=None,collector_watermark=None,
                mode='offline_fake_only',device_dispatch=False,game_actions=0,fake_dispatches=0,
                reason='no_current_observation',observation_profile='synthetic-pages-1',
                plan_consumer='01-general-1',card_snapshot=None,retry_groups_revision=0)
            if result_review_only:s.update(result_review_only=True,reason='offline_result_review_no_execution')
            if task_mode=='supervised_trial':s.update(mode=task_mode,observation_profile='owned-v2',reason='trial_authorization_required')
            self.store.save(db,s);self.store.event(db,'general_plan_bound',binding=s['run_binding_sha256'],
                plan_sha256=s['plan_sha256'],scope=scope)
        return self.get_state()

    def initialize(self):
        raise Rejected('explicit_plan_and_scope_required')

    def _check_plan(self,s):
        super()._check_plan(s)
        p=s['handoff']['plan'];scope=s['requested_scope']
        if s['plan_consumer']!='01-general-1' or digest(dict(plan_sha256=s['plan_sha256'],scope=scope,
                revision=p.get('revision')))!=s['run_binding_sha256'] or scope!=s['handoff']['requested_scope']:
            raise Rejected('immutable_run_binding_changed')
        if (p['plan_id'],p.get('revision'))!=(s['plan_id'],s['plan_revision']):raise Rejected('plan_revision_changed')
        if not scope['first_turn']-1<=s['turn_index']<scope['last_turn'] or _turn(s)['turn_id']!=s['turn_id']:
            raise Rejected('turn_outside_bound_scope')
        if (s['wave'],s['turn'])!=(_turn(s)['wave'],_turn(s).get('battle_turn',_turn(s)['turn'])):
            raise Rejected('persisted_battle_context_mismatch')

    def validate_plan(self):
        with self.store.connect() as db:s=self.store.state(db);self._check_plan(s)
        return plan_preflight(s['handoff']['plan'],s['requested_scope'])

    def get_capabilities(self):
        return capability_matrix()

    def load_plan_snapshot(self):
        from execution_contract import build_contract
        with self.store.connect() as db:s=self.store.state(db);self._check_plan(s)
        return dict(handoff=s['handoff'],review=self.validate_plan(),
                    predicted_contract=build_contract(s['handoff'],s['turn_index']))

    def _ack_pause(self):
        with self.store.transaction() as db:
            s=self.store.state(db);self._sync_stop(db,s)
            if s.get('pause_requested') and not s['pending_operation'] and s['phase'] not in TERMINAL:
                s.update(phase='paused',reason='pause_at_boundary',state_version=s['state_version']+1)
                self.store.save(db,s);self.store.event(db,'pause_boundary_acknowledged')

    def _validate_observation(self,db,s,obs,after=None):
        # Same original envelope/clock/source/generation/evidence protections;
        # party cardinality now follows the actual bound plan, never padded.
        if (not isinstance(obs,dict) or obs.get('evidence_kind')!='synthetic_test_double' or
                obs.get('schema_version')!='automata-bridge-observation-1'):
            raise Rejected('only_explicit_synthetic_observations_supported')
        for k in ('session_id','plan_sha256','quest_attempt_id','wave','turn'):
            if not same(obs.get(k),s[k]):raise Rejected('observation_context_mismatch:'+k)
        if not self._fresh(obs.get('captured_at')):raise Rejected('stale_or_future_observation')
        if not obs.get('frame_id') or db.execute('SELECT 1 FROM frames WHERE id=?',(obs['frame_id'],)).fetchone():
            raise Rejected('duplicate_or_missing_frame')
        if s['captured_at'] is not None and obs['captured_at']<=s['captured_at']:raise Rejected('out_of_order_frame')
        inc=1 if after and after['kind'] in ('swap','restore') else 0
        for k in ('party_generation','card_generation'):
            if not same(obs.get(k),s[k]+inc):raise Rejected('observation_generation_mismatch:'+k)
        identity(obs)
        if set(obs['party_slots'])!={m['party_member_id'] for m in s['handoff']['plan']['party']}:
            raise Rejected('party_identity_unknown')
        if s['observation'] and not inc and obs['party_slots']!=s['observation']['party_slots']:
            raise Rejected('unannounced_identity_change')
        fields=('party_slots','skills') if obs.get('scene')=='battle_attack_marker' and (
            after is None or after['kind'] in ('skill','sl_skill','swap')) else ('party_slots','cards')
        if after and after['kind'] in ('attack','restore'):fields=('party_slots','cards','skills','enemy','hp_np')
        if any(obs.get('field_evidence',{}).get(k)!=obs['frame_id'] for k in fields):
            raise Rejected('missing_corresponding_field_evidence')

    def ingest_fake_observation(self,obs):
        with self.store.transaction() as db:
            s=self.store.state(db);self._check_plan(s);self._sync_stop(db,s)
            if s['pending_operation'] or s['phase'] in TERMINAL:raise Rejected('pending_or_terminal_session')
            if s['phase']=='awaiting_turn_observation':
                target=s['next_turn'];candidate=deepcopy(s)
                candidate.update(turn_index=target['index'],turn_id=target['turn_id'],wave=target['wave'],
                    turn=target['battle_turn'],card_generation=s['card_generation']+1)
                self._validate_observation(db,candidate,obs)
                candidate.update(cursor=0,retry=None,restore_checkpoint=None,card_snapshot=None,
                    retry_groups_revision=0,next_turn=None,phase='regular',reason='next_turn_observed')
                self._apply_observation(db,candidate,obs);s=candidate
                self.store.event(db,'turn_transition_confirmed',turn_id=s['turn_id'],turn_index=s['turn_index'])
            else:
                self._validate_observation(db,s,obs)
                if s['observation'] is None and s['turn_index']==0:
                    expected={m['party_member_id']:m['initial_slot'] for m in s['handoff']['plan']['party']}
                    if obs['party_slots']!=expected:raise Rejected('initial_party_mismatch')
                self._apply_observation(db,s,obs)
                if s['phase']=='awaiting_observation':s['phase']='regular'
            self.store.save(db,s)
        return self.get_state()

    def _match(self,s, *, current_view=False):
        s=s if current_view else self._planning_view(s)
        cards=s['observation'].get('cards')
        if not isinstance(cards,list) or any(c.get('owner') is None or c.get('color') is None or
                c.get('selectable') is not True for c in cards):raise Rejected('five_complete_selectable_cards_required')
        groups=_turn(s)['groups'];matched=match_groups(cards,groups)
        for row,g in zip(matched['groups'],groups):
            slots=_attack_binding(s['observation'],g['attack_sequence'])
            row['attack_complete']=len(g['attack_sequence'])==3 and slots is not None
            row['slots']=slots
        return matched

    def _retry(self,s,match):
        if s['retry'] is not None:
            cur=RetryCursor.__new__(RetryCursor);cur.__dict__.update(deepcopy(s['retry']));return cur
        return RetryCursor([g['group_id'] for g in match['groups'] if g['status']=='available'],
            [a['action_id'] for a in _turn(s)['sl_actions']])

    def _next(self,s):
        if s.get('native_v2_active') or s['mode']=='supervised_trial':raise Rejected('use_owned_v2_entry_no_legacy_seconds')
        if s.get('result_review_only'):raise Rejected('result_review_task_cannot_execute')
        if s.get('pause_requested'):raise Rejected('pause_requested_at_boundary')
        if s['phase']=='awaiting_turn_observation':raise Rejected('next_turn_observation_required')
        if s['phase'] in TERMINAL or s['pending_operation']:raise Rejected('pending_or_terminal_session')
        if not self._fresh(s['captured_at']) or not s['observation']:raise Rejected('fresh_observation_required')
        restore=(s.get('retry') or {}).get('phase')=='restore'
        view=s if restore else planning_state(s,self.clock())
        return self._choose_from_view(s,view,restore)

    def _choose_from_view(self,s,view,restore=False,from_card_page=False):
        """Shared policy for legacy seconds and owner v2 milliseconds alike."""
        turn=_turn(s);obs=view['observation']
        if restore:return dict(kind='restore',semantic={'rule':'same_turn_checkpoint_no_regular_replay'}),None
        match=self._match(view,current_view=True)
        if match['status']=='missing':raise Rejected('plan_pause_missing_cards' if s['handoff']['plan'].get('recovery',{}).get('missing_cards')=='pause_for_review' else 'local_reentry_required_missing_cards')
        if match['status']!='available' or any(g['status']=='unknown' for g in match['groups']):raise Rejected('card_group_unknown')
        if s['cursor']<len(turn['regular_actions']):
            a=turn['regular_actions'][s['cursor']];checked=check_step(s['handoff']['plan'],a,obs)
            if checked['blockers']:raise Rejected(','.join(checked['blockers']))
            if a['action_id'] in s['used_actions']:raise Rejected('used_skill_must_not_replay')
            return dict(kind=a['kind'],source_action_id=a['action_id'],semantic=checked['action']),match
        cur=self._retry(s,match);kind,ident=cur.next_action()
        if kind=='attack':
            g=next(g for g in turn['groups'] if g['group_id']==ident)
            m=next(g for g in match['groups'] if g['group_id']==ident)
            if m['status']!='available' or not m['attack_complete']:raise Rejected('complete_attack_entities_unavailable')
            if obs.get('scene')!='battle_attack_marker' and not (from_card_page and obs.get('scene')=='battle_cards'):raise Rejected('attack_scene_unverified')
            if turn['result_requirements']['require_break'] and (obs.get('enemy',{}).get('count')!=1 or
                    not obs['enemy'].get('binding_id')):raise Rejected('unique_boss_binding_unknown')
            return dict(kind='attack',group_id=ident,slots=m['slots'],semantic=deepcopy(g['attack_sequence'])),match
        if kind=='skill':
            a=next(a for a in turn['sl_actions'] if a['action_id']==ident)
            checked=check_step(s['handoff']['plan'],a,obs)
            if checked['blockers']:raise Rejected(','.join(checked['blockers']))
            return dict(kind='sl_skill',source_action_id=ident,semantic=checked['action']),match
        raise Rejected(('plan_pause_exhausted' if s['handoff']['plan'].get('recovery',{}).get('exhausted')=='pause_for_review' else 'local_reentry_required_exhausted') if kind=='retreat_required' else 'retry_'+kind)

    def choose_observed_retry_skill(self,s,obs):
        """Original RetryCursor chooses the skill; v2 supplies its audited gate."""
        cur=self._retry(s,None);kind,ident=cur.next_action()
        if kind!='skill':raise Rejected('retry_skill_not_due')
        a=next(a for a in _turn(s)['sl_actions'] if a['action_id']==ident)
        if ident in s['used_actions']:raise Rejected('used_skill_must_not_replay')
        checked=check_step(s['handoff']['plan'],a,obs)
        if checked['blockers']:raise Rejected(','.join(checked['blockers']))
        return dict(kind='sl_skill',source_action_id=ident,semantic=checked['action'])

    def confirm_effect(self,operation_id,effect,reconciliation=False):
        with self.store.connect() as db:
            state=self.store.state(db)
        if state.get('result_review_only'):raise Rejected('result_review_task_cannot_commit_effect')
        if state.get('result_checkpoints') or state['handoff']['plan'].get('status_rules'):
            from execution_results import guard_effect_commit
            guard_effect_commit(state,operation_id)
        op=self.get_operation(operation_id)
        if op['action']['kind']!='attack':
            result=super().confirm_effect(operation_id,effect,reconciliation)
            self._ack_pause()
            return result
        # Only attack completion differs from fixed T1; keep the SAME pending
        # operation, RetryCursor, transaction, events and uncertainty semantics.
        with self.store.transaction() as db:
            s=self.store.state(db);self._check_plan(s);self._sync_stop(db,s)
            op=self.store.operation(db,operation_id=operation_id)
            if s['pending_operation']!=operation_id or op['status'] not in ('returned','uncertain','dispatched'):
                raise Rejected('effect_has_no_pending_operation')
            if op['status']!='returned' and not reconciliation:raise Rejected('explicit_reconciliation_required')
            if s['phase']=='stopped':raise Rejected('stop_latched_effect_requires_manual_review')
            if effect.get('operation_id')!=operation_id or effect.get('action_id')!=op['action_id'] or effect.get('confirmed') is not True:
                raise Rejected('effect_not_confirmed_or_correlated')
            obs=effect['observation'];self._validate_observation(db,s,obs,op['action'])
            if not finite(op.get('dispatched_at')) or obs['captured_at']<=op['dispatched_at']:
                raise Rejected('effect_frame_predates_dispatch')
            r=effect.get('result',{});a=op['action'];turn=_turn(s)
            if r.get('group_id')!=a['group_id'] or r.get('slots')!=a['slots']:raise Rejected('result_card_binding_mismatch')
            if r.get('enemy_binding_id')!=s['observation'].get('enemy',{}).get('binding_id'):raise Rejected('result_enemy_unbound')
            required=[c['require_critical'] if c['card_kind']=='normal' else False for c in a['semantic']]
            finished=r.get('attack_finished') is True and r.get('extra_finished') is True
            outcome=evaluate_result(required,r.get('actual_critical',[]),turn['result_requirements']['require_break'],
                r.get('break_observed'),finished)
            cur=self._retry(s,None);cur.acknowledge('attack',outcome);s['retry']=deepcopy(cur.__dict__)
            s['reason']='local_result_'+outcome
            if outcome=='passed':
                tr=transition(s['handoff']['plan'],s['turn_index'])
                if tr['on_success']=='stop':s.update(phase='succeeded',reason='plan_success_stop')
                else:
                    i=s['turn_index']+1
                    if i>=s['requested_scope']['last_turn']:raise Rejected('next_turn_outside_bound_scope')
                    t=s['handoff']['plan']['turns'][i]
                    s.update(phase='awaiting_turn_observation',card_snapshot=None,
                        next_turn=dict(index=i,turn_id=t['turn_id'],wave=t['wave'],battle_turn=t.get('battle_turn',t['turn'])))
            elif outcome=='unknown' or transition(s['handoff']['plan'],s['turn_index'])['on_failure']=='pause':
                s['phase']='paused'
            else:s['phase']='reentry_required' if cur.phase=='retreat_required' else 'retry'
            self._apply_observation(db,s,obs);s['pending_operation']=None
            op.update(status='effect_confirmed',effect=deepcopy(effect),reconciled=reconciliation)
            self.store.save_operation(db,op);self.store.save(db,s)
            self.store.event(db,'effect_confirmed',operation_id=operation_id,frame_id=obs['frame_id'],
                cursor=s['cursor'],turn_id=s['turn_id'],phase=s['phase'],outcome=outcome)
        self._ack_pause()
        return op
