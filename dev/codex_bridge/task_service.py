"""06 durable task admission around 01's PlanBridge, never a second executor.

Registry rows contain control metadata only. Battle state/operations/effects stay
in the original per-task Store. Production has no initialization/dispatch route.
"""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import time
import uuid

from legacy import ROOT, digest
from store import Store, encode
from s1_grant import require_separate_authorization
from monitor_reader import read_monitor, load_json, bounded_read
from execution_plan import PlanBridge
from execution_service import GeneralPlanService
from turn_plan import load_plan

DEFAULT_ROOT = Path(__file__).parent/'runs/tasks'
TERMINAL_TASKS = ('completed','failed','stopped')

# Exact prep transitions already emitted by 01.prepare_team. No arbitrary
# caller-chosen scene/phase, battle action or master-equipment change.
PREP_EFFECTS = {
    'team_change_formation': ('team_formation_configuration','team_preparation'),
    'team_open_master_equipment': ('team_master_equipment_details','team_preparation'),
    'team_return_master_equipment': ('team_confirmation','team'),
    'team_swap_slots': ('team_formation_configuration','team_preparation'),
    'team_confirm_formation': ('team_confirmation','team'),
}

def entry_effect_contract(pending,review_kind='effect'):
    from repeat_entry01 import is_repeat_select
    if review_kind=='effect' and is_repeat_select(pending):
        if pending.get('dispatch_state')!='awaiting_effect':raise ValueError('repeat_selection_return_required')
        return ('quest_entered_start_verified','verify_start','owned_verified_battle_start')
    from apple_entry_review01 import REVIEW_KINDS as APPLE_REVIEWS,review_contract as apple_contract
    if review_kind in APPLE_REVIEWS:return apple_contract(pending,review_kind)
    from settlement_navigation01 import REVIEW_KINDS,review_contract
    if review_kind in REVIEW_KINDS:return review_contract(pending,review_kind)
    if review_kind=='support_search_boundary':
        if pending is not None:raise ValueError('support_search_review_requires_no_pending')
        return ('support_search_observed','support','owned_current_support_after_search')
    if review_kind=='player_support_restore':
        from execution_player_restore import effect_contract
        return effect_contract(pending)
    from home_navigation01 import NAV_REVIEWS
    if review_kind in NAV_REVIEWS:
        spec=NAV_REVIEWS[review_kind]
        if not pending or pending.get('kind')!=spec['role'] or pending.get('dispatch_state')!='awaiting_effect' or pending.get('after_scene')!=spec['after']:
            raise ValueError('navigation_review_requires_exact_returned_leaf')
        return (spec['status'],'entry_interrupted',spec['source'])
    role=(pending or {}).get('kind')
    if review_kind in ('support_refresh_opened','support_refresh_confirmed'):
        opened=review_kind=='support_refresh_opened'
        if (role!=('refresh_support' if opened else 'confirm_support_refresh') or
                pending.get('dispatch_state')!='awaiting_effect' or
                pending.get('after_scene')!=('support_refresh_confirmation' if opened else 'support_list') or
                pending.get('next_phase')!=('support_refresh_confirmation' if opened else 'support')):
            raise ValueError('support_refresh_review_requires_exact_returned_leaf')
        return (review_kind+'_verified','support_refresh_confirmation' if opened else 'support',
            'owned_verified_'+review_kind)
    if review_kind=='title_support':
        if (role!='title_touch' or pending.get('dispatch_state')!='awaiting_effect' or
                pending.get('after_scene')!='home' or pending.get('next_phase')!='entry_interrupted'):
            raise ValueError('title_support_requires_original_returned_title')
        return ('title_support_observed','support','owned_current_support_after_title')
    if review_kind=='support_expired_closed':
        if (role!='dismiss_support_expired' or pending.get('dispatch_state')!='awaiting_effect' or
                pending.get('after_scene')!='support_list' or pending.get('next_phase')!='support'):
            raise ValueError('support_expiry_close_requires_original_returned_leaf')
        return ('support_expired_title_verified','title','owned_verified_support_expiry_title')
    if review_kind=='support_expired':
        if role!='enter_quest' or pending.get('dispatch_state')!='awaiting_effect':
            raise ValueError('support_expiry_requires_original_returned_enter')
        entry_effect_contract(pending)
        return ('quest_entry_support_expired_verified','support_expired','owned_verified_support_expiry_rejection')
    if review_kind=='home_scroll':
        if (role!='home_list_scroll' or pending.get('dispatch_state')!='awaiting_effect' or
            pending.get('next_phase')!='entry_interrupted' or pending.get('after_scene')!='home'):
            raise ValueError('home_scroll_requires_returned_original_swipe')
        return ('home_scroll_verified','entry_interrupted','owned_verified_home_scroll')
    if review_kind=='notice_home':
        if (role!='dismiss_login_bonus' or pending.get('dispatch_state')!='awaiting_effect' or
            pending.get('next_phase')!='entry_interrupted' or
            pending.get('target',{}).get('popup_kind') not in ('waxing_moon_login_bonus','consecutive_login_bonus','winter_countdown_login_bonus','winter_special_login_bonus','friend_points_notice')):
            raise ValueError('notice_home_requires_returned_specific_dismiss')
        return ('login_notice_home_verified','entry_interrupted','owned_verified_login_notice_home')
    if review_kind=='notice_transition':
        from notice_contract01 import next_kind
        if (role!='dismiss_login_bonus' or pending.get('dispatch_state')!='awaiting_effect' or
            pending.get('next_phase')!='entry_interrupted'):
            raise ValueError('notice_transition_requires_returned_specific_dismiss')
        next_kind(pending.get('target',{}).get('popup_kind'))
        return ('login_notice_transition_verified','entry_interrupted','owned_verified_login_notice_transition')
    if review_kind=='login_interruption':
        from notice_contract01 import interruption_kind
        interruption_kind(pending or {})
        if role=='team_confirm_formation':entry_effect_contract(pending)
        return ('login_interruption_verified','entry_interrupted','owned_verified_login_interruption')
    if review_kind!='effect':raise ValueError('unsupported_entry_review_kind')
    if role=='select_support':return ('support_selected_team_verified','team','owned_verified_team')
    if role=='enter_quest':
        if pending.get('after_scene')!='battle_command' or pending.get('next_phase')!='verify_start':
            raise ValueError('entry_battle_effect_transition_mismatch')
        return ('quest_entered_start_verified','verify_start','owned_verified_battle_start')
    if role not in PREP_EFFECTS:raise ValueError('unsupported_entry_effect_role')
    scene,phase=PREP_EFFECTS[role]
    if pending.get('after_scene')!=scene or pending.get('next_phase')!=phase:
        raise ValueError('prep_effect_transition_mismatch')
    return ('team_preparation_verified',phase,'owned_verified_team_preparation')


def identifier(value):
    if not isinstance(value,str) or len(value)!=32 or any(c not in '0123456789abcdef' for c in value):
        raise ValueError('invalid_task_id')
    return value


def independent_stop(directory, task_id):
    """No SQLite/model/host dependency; directory is locally configured, not a model path."""
    from task_stop import stop_task
    return stop_task(directory,task_id)


class TaskService:
    def request_attack_prefix_reconciliation(self,task_id,request_id,operation_id,expected_operation_sha256,operator,authorization_ref):
        from execution_attack_continue import request
        return request(self,task_id,request_id,operation_id,expected_operation_sha256,operator,authorization_ref)

    def request_attack_effect_reconciliation(self,task_id,request_id,operation_id,expected_operation_sha256,operator,authorization_ref,terminal_frame_id):
        from execution_attack_reconcile import request
        return request(self,task_id,request_id,operation_id,expected_operation_sha256,operator,authorization_ref,terminal_frame_id)

    def request_target_page_reconciliation(self,task_id,request_id,operation_id,expected_operation_sha256,operator,authorization_ref):
        from execution_target_continue import request
        return request(self,task_id,request_id,operation_id,expected_operation_sha256,operator,authorization_ref)

    def request_option_page_reconciliation(self,task_id,request_id,operation_id,expected_operation_sha256,operator,authorization_ref):
        from execution_option_continue import request
        return request(self,task_id,request_id,operation_id,expected_operation_sha256,operator,authorization_ref)

    def request_master_close_reconciliation(self,task_id,request_id,operation_id,expected_operation_sha256,operator,authorization_ref):
        from execution_master_close_continue import request
        return request(self,task_id,request_id,operation_id,expected_operation_sha256,operator,authorization_ref)

    def request_master_menu_reconciliation(self,task_id,request_id,operation_id,expected_operation_sha256,operator,authorization_ref):
        from execution_master_menu_continue import request
        return request(self,task_id,request_id,operation_id,expected_operation_sha256,operator,authorization_ref)

    def request_skill_effect_reconciliation(self,task_id,request_id,operation_id,expected_operation_sha256,operator,authorization_ref):
        from execution_skill_reconcile import request
        return request(self,task_id,request_id,operation_id,expected_operation_sha256,operator,authorization_ref)

    def request_inspect_effect_reconciliation(self,task_id,request_id,operation_id,expected_operation_sha256,operator,authorization_ref):
        from execution_inspect_reconcile import request
        return request(self,task_id,request_id,operation_id,expected_operation_sha256,operator,authorization_ref)

    def create_unstarted_settlement_continuation(self,parent_task_id,request_id,authorization_ref):
        from execution_unstarted_settlement import create
        return create(self,parent_task_id,request_id,authorization_ref)

    def create_battle_continuation(self,parent_task_id,request_id,authorization_ref):
        from execution_battle_continue import create
        return create(self,parent_task_id,request_id,authorization_ref)

    def inspect_battle_continuation(self,request_id):
        from execution_battle_continue import inspect
        return inspect(self,request_id)

    def reserve_child_support_observation(self,request):
        from continuation_support06 import reserve
        from clock_contract import read_clock
        return reserve(self,request,read_clock())

    def inspect_child_support_observation(self,request_id):
        from continuation_support06 import inspect
        return inspect(self,request_id)

    def claim_child_support_observation(self,request_id,session):
        from continuation_support06 import claim_locked
        return claim_locked(self,request_id,session)

    def begin_child_support_capture(self,request_id,session):
        from continuation_support06 import begin_capture_locked
        return begin_capture_locked(self,request_id,session)

    def review_child_support_observation(self,request_id,session,frame,*,fixture_reader=None):
        from continuation_support06 import review_locked
        return review_locked(self,request_id,session,frame,fixture_reader=fixture_reader)

    def commit_child_support_observation(self,request_id,session):
        from continuation_support06 import commit_locked
        return commit_locked(self,request_id,session)

    def consume_child_support_checkpoint(self,request_id,session):
        from continuation_support06 import consume_locked
        return consume_locked(self,request_id,session)

    def settle_child_support_observation(self,request_id,session_id,outcome,now):
        from continuation_support06 import settle_locked
        return settle_locked(self,request_id,session_id,outcome,now)

    def prepare_recovery_authorization(self,task_id,runtime,purpose):
        from recovery_auth06 import prepare
        return prepare(self,task_id,runtime,purpose)

    def request_recovery_authorization(self,task_id,request_id,runtime,request):
        from recovery_auth06 import request as install
        return install(self,task_id,request_id,runtime,request)

    def inspect_recovery_authorization(self,task_id,request_id,runtime):
        from recovery_auth06 import inspect
        return inspect(self,task_id,request_id,runtime)

    def consume_recovery_authorization(self,task_id,runtime,purpose):
        from recovery_auth06 import consume_launch
        return consume_launch(self,task_id,runtime,purpose)

    def select_support_policy(self,task_id,request_id,mode,user_source,overrides,issued,expires):
        from t1_policy06 import select
        return select(self,task_id,request_id,mode,user_source,overrides,issued,expires)

    def support_policy_status(self,task_id,now=None):
        from t1_policy06 import status
        return status(self,task_id,now)

    def transfer_entry_trial(self,task_id,request_id,runtime):
        from entry_trial06 import transfer
        return transfer(self,task_id,request_id,runtime)

    def inspect_entry_trial_transfer(self,task_id,request_id,runtime):
        from entry_trial06 import inspect
        return inspect(self,task_id,request_id,runtime)
    def __init__(self,directory=DEFAULT_ROOT,clock=time.time,monitor_directory=None,*,s0_time_source=None):
        self.s0_time_source=s0_time_source  # Trusted local operator integration, never an RPC argument.
        self.directory=Path(directory).resolve();self.clock=clock;self.monitor_directory=monitor_directory
        self.registry=Store(self.directory/'registry')
        self.executor=GeneralPlanService(self.directory/'tasks',clock=clock)
        self._stage05={}
        with self.registry.connect() as db:
            db.executescript('''CREATE TABLE IF NOT EXISTS tasks(id TEXT PRIMARY KEY, run_key TEXT NOT NULL, body TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS starts(request_id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, task_id TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS device_tasks(device TEXT PRIMARY KEY, task_id TEXT UNIQUE NOT NULL);''')

    def path(self,task_id):return self.directory/'tasks'/identifier(task_id)

    def _entry_snapshot(self,task_id):
        with self.registry.connect() as db:t=self._row(db,task_id)
        b=self._bridge(task_id)
        with b.store.connect() as db:s=b.store.state(db);b._check_plan(s)
        folder=Path(s['entry_session_path']).resolve()
        if not folder.is_relative_to(self.path(task_id).resolve()):raise ValueError('entry_path_outside_parent_task')
        entry=load_json((folder/'state.json').read_bytes())
        return t,s,entry

    def _require_released_entry_owner(self,parent_task_id):
        path=self.directory/'session-host/state.json'
        if path.exists():
            h=load_json(path.read_bytes())
            if h.get('phase')!='stopped' or h.get('owner_released') is not True or h.get('device_connected') or h.get('lease_held'):
                raise ValueError('entry_reconciliation_owner_not_released')
            if h.get('task_id') not in (None,parent_task_id):raise ValueError('entry_reconciliation_different_owner_task')

    def request_entry_effect_reconciliation(self,parent_task_id,request_id,action_id,expected_pending_sha256,operator,authorization_ref,*,review_kind='effect',restored_process=None):
        """Persist a CAS request, never confirm effect or clear the old STOP."""
        if not all(isinstance(x,str) and x.strip() for x in (request_id,action_id,operator,authorization_ref)):
            raise ValueError('explicit_entry_reconciliation_reference_required')
        with Store(self.directory/'session-host').owner():
            self._require_released_entry_owner(parent_task_id)
            t,s,entry=self._entry_snapshot(parent_task_id)
            if not (self.path(parent_task_id)/'STOP').exists():raise ValueError('entry_reconciliation_parent_STOP_required')
            with self.registry.transaction() as db:
                db.execute('CREATE TABLE IF NOT EXISTS entry_reconciliation_requests(id TEXT PRIMARY KEY,body TEXT NOT NULL)')
                old=db.execute('SELECT body FROM entry_reconciliation_requests WHERE id=?',(request_id,)).fetchone()
                if old:
                    old=json.loads(old[0])
                    if old.get('restored_process')!=restored_process:raise ValueError('restored_process_request_conflict')
                    if old.get('review_kind','effect')!=review_kind:raise ValueError('entry_reconciliation_review_kind_conflict')
                    if any(old[k]!=v for k,v in dict(parent_task_id=parent_task_id,action_id=action_id,
                        pending_sha256=expected_pending_sha256,operator=operator,authorization_ref=authorization_ref).items()):
                        raise ValueError('entry_reconciliation_request_conflict')
                    return old
                pending=entry.get('pending')
                entry_effect_contract(pending,review_kind)
                search_boundary=review_kind=='support_search_boundary'
                if search_boundary:
                    from execution_entry_reconcile import support_search_boundary
                    historical=support_search_boundary(self._bridge(parent_task_id),s,entry)
                    if historical['action_id']!=action_id or expected_pending_sha256!=digest(None):
                        raise ValueError('support_search_historical_action_changed')
                elif (not pending or pending.get('action_id')!=action_id or
                    pending.get('dispatch_state') not in ('awaiting_effect','uncertain') or digest(pending)!=expected_pending_sha256):
                    raise ValueError('original_dispatched_entry_ticket_required')
                if s['pending_operation'] or s.get('owned_runtime',{}).get('pending'):
                    raise ValueError('unrelated_operation_requires_reconciliation')
                request=dict(schema='automata-entry-effect-request06-1',parent_task_id=parent_task_id,request_id=request_id,
                    action_id=action_id,pending_sha256=expected_pending_sha256,original_pending=deepcopy(pending),
                    task_binding={k:s[k] for k in ('session_id','plan_sha256','quest_attempt_id')},
                    cursor=s['cursor'],used_actions=deepcopy(s['used_actions']),retry=deepcopy(s['retry']),
                    run_family=t['run_family'],binding=deepcopy(t['binding']),operator=operator,authorization_ref=authorization_ref,
                    status='awaiting_original_01_effect',STOP_preserved=True,device_dispatch=False,
                    stop_mtime_ns=(self.path(parent_task_id)/'STOP').stat().st_mtime_ns)
                if review_kind!='effect':request['review_kind']=review_kind
                if restored_process is not None:
                    if (review_kind!='effect' or pending.get('kind')!='enter_quest' or pending.get('dispatch_state')!='awaiting_effect'
                            or s['cursor']!=0 or s['used_actions'] or not isinstance(restored_process,dict)
                            or set(restored_process)!={'previous_pid','current_pid','action_id','quest_attempt_id'}
                            or restored_process['action_id']!=action_id or restored_process['quest_attempt_id']!=s['quest_attempt_id']
                            or not all(isinstance(v,str) and v.isascii() and v.isdecimal() and int(v)>0 for v in
                                (restored_process['previous_pid'],restored_process['current_pid']))
                            or restored_process['previous_pid']==restored_process['current_pid']):
                        raise ValueError('restored_process_requires_exact_initial_enter_and_processes')
                    request['restored_process']=deepcopy(restored_process)
                if review_kind=='player_support_restore':
                    from execution_player_restore import notice_action,validate_notice_restoration
                    if notice_action(pending):
                        validate_notice_restoration(entry)
                        from current_support06 import declarations,declaration_snapshot
                        bridge=self._bridge(parent_task_id)
                        with bridge.store.connect() as history:declared=declarations(history)
                        if not declared:raise ValueError('player_restore_explicit_support_declaration_required')
                        seq,row=declared[-1]
                        request['declaration']=declaration_snapshot(bridge,parent_task_id,seq,digest(row))
                if search_boundary:request['historical_action']=historical
                db.execute('INSERT INTO entry_reconciliation_requests VALUES(?,?)',(request_id,encode(request)))
            self._event(t,'entry_effect_reconciliation_requested',request=request)
            return request

    def request_committed_entry_effect_reconciliation(self,parent_task_id,request_id,expected_entry_sha256,expected_effect_receipt_sha256,operator,authorization_ref):
        """Register historical committed swap CAS; never reapply effect or run."""
        from committed_entry06 import request
        return request(self,parent_task_id,request_id,expected_entry_sha256,expected_effect_receipt_sha256,operator,authorization_ref)

    def reconcile_failed_entry_capture(self,parent_task_id,request_id,operator,authorization_ref):
        """Original released-owner/read journal only; never reconnect or grant input."""
        with Store(self.directory/'session-host').owner():
            self._require_released_entry_owner(parent_task_id)
            from execution_entry_reconcile import reconcile_failed_capture
            return reconcile_failed_capture(self._bridge(parent_task_id),request_id,operator,authorization_ref)

    def declare_player_support_restoration(self,parent_task_id,declaration_id,text,source_ref):
        """Persist user provenance only; no visual truth or execution authority."""
        from current_support06 import declare
        return declare(self,parent_task_id,declaration_id,text,source_ref)

    def request_current_support_reconciliation(self,parent_task_id,request_id,historical_request_id,
            declaration_event_seq,declaration_sha256,expected_entry_sha256,expected_effect_receipt_sha256,
            operator,authorization_ref):
        from current_support06 import request
        return request(self,parent_task_id,request_id,historical_request_id,declaration_event_seq,
            declaration_sha256,expected_entry_sha256,expected_effect_receipt_sha256,operator,authorization_ref)

    def entry_reconciliation_request(self,parent_task_id,request_id):
        with self.registry.connect() as db:
            row=db.execute('SELECT body FROM entry_reconciliation_requests WHERE id=?',(request_id,)).fetchone()
        if not row:raise ValueError('entry_reconciliation_request_missing')
        request=json.loads(row[0])
        if request['parent_task_id']!=parent_task_id:raise ValueError('entry_reconciliation_parent_changed')
        return request

    def reserve_current_support_review(self,parent_task_id,request_id,scope,expected_budget_sha256):
        """Charge one bounded read-only window; never connect or grant input."""
        from support_review_window06 import reserve
        return reserve(self,parent_task_id,request_id,scope,expected_budget_sha256)

    def inspect_current_support_review(self,parent_task_id,request_id):
        from support_review_window06 import inspect
        return inspect(self,parent_task_id,request_id)

    def _verified_entry_receipt(self,parent_task_id,request_id,*,s0_history=False):
        request=self.entry_reconciliation_request(parent_task_id,request_id)
        from current_support06 import CONTRACT as SUPPORT_CONTRACT, reject_old_scene
        current_support=request.get('registration_kind')==SUPPORT_CONTRACT
        if not current_support and request.get('review_kind')!='player_support_restore':
            reject_old_scene(self._bridge(parent_task_id))
        t,s,entry=self._entry_snapshot(parent_task_id)
        candidates={digest(value):value for value in s.get('entry_effect_reconciliations',{}).values()
            if isinstance(value,dict) and value.get('request_id')==request_id}
        if len(candidates)>1:raise ValueError('original_01_entry_effect_receipt_ambiguous')
        receipt=next(iter(candidates.values()),None)
        if not isinstance(receipt,dict) or receipt.get('schema')!='automata-entry-effect-reconciliation01-1':
            raise ValueError('original_01_entry_effect_receipt_missing')
        expected={k:request[k] for k in ('request_id','action_id','pending_sha256','task_binding','original_pending')}
        outcome,phase,source=(('player_support_restored','support','owned_player_support_restoration') if current_support
            else entry_effect_contract(request['original_pending'],request.get('review_kind','effect')))
        if any(receipt.get(k)!=v for k,v in expected.items()) or receipt.get('outcome')!=outcome:
            raise ValueError('original_01_entry_effect_receipt_mismatch')
        if (not (self.path(parent_task_id)/'STOP').exists() or any(s[k]!=v for k,v in request['task_binding'].items()) or
            s['cursor']!=request['cursor'] or s['used_actions']!=request['used_actions'] or s['retry']!=request['retry'] or
            t['binding']!=request['binding'] or t['run_family']!=request['run_family']):
            raise ValueError('entry_reconciliation_parent_progress_changed')
        if (self.path(parent_task_id)/'STOP').stat().st_mtime_ns!=request['stop_mtime_ns']:
            raise ValueError('new_STOP_invalidates_entry_reconciliation')
        checkpoint=receipt.get('verified_checkpoint',{})
        verified_entry=checkpoint.get('entry_state',{})
        if verified_entry.get('pending') or verified_entry.get('phase')!=phase:raise ValueError('verified_team_checkpoint_required')
        unchanged=entry.get('pending')==request['original_pending'] and digest(entry.get('pending'))==request['pending_sha256']
        if current_support:
            from current_support06 import verify_receipt
            verify_receipt(self,request,s,entry,receipt,s0_history=s0_history)
        elif request.get('registration_kind')=='owned_live_formation_checkpoint_v1':
            from committed_entry06 import validate
            from execution_entry_live import validate_registered
            validate(self,request,t,s,entry)
            review=s.get('entry_selection_reviews',{}).get(request_id,{})
            commit=s.get('entry_selection_commits',{}).get(request_id,{})
            validate_registered(self._bridge(parent_task_id),s,entry,review,commit,receipt)
            if review.get('request')!=request or review.get('action')!=request['original_pending']:
                raise ValueError('committed_effect_registered_request_changed')
        elif not unchanged:
            # Compatibility for a real 01 commit applied BEFORE the immutable
            # parent migration contract. Audit it; never rewrite/revert it.
            commit=s.get('entry_selection_commits',{}).get(request_id,{})
            review=s.get('entry_selection_reviews',{}).get(request_id,{})
            before_hash=commit.get('before_sha256')
            before_proven=bool(before_hash and ((review.get('original_entry_text') is not None and
                hashlib.sha256(review['original_entry_text'].encode('utf-8')).hexdigest()==before_hash) or
                (review.get('entry_sha256')==before_hash and commit.get('review_sha256')==review.get('sha256'))))
            if (commit.get('contract')=='parent_immutable_checkpoint_v2' or commit.get('status')!='committed' or
                commit.get('after_digest')!=digest(entry) or commit.get('after_state')!=entry or verified_entry!=entry or
                review.get('request')!=request or review.get('action')!=request['original_pending'] or
                review.get('sha256')!=digest({k:v for k,v in review.items() if k!='sha256'}) or
                receipt.get('evidence',{}).get('review_sha256')!=review.get('sha256') or not before_proven):
                raise ValueError('original_parent_entry_ticket_must_remain_unchanged_or_audited_01_commit')
        from execution_entry_reconcile import checkpoint_context_matches
        if not checkpoint_context_matches(s,entry,receipt):raise ValueError('verified_team_checkpoint_generation_changed')
        for key in (('contract',) if request.get('review_kind') in ('player_support_restore','support_expired_closed','title_support') else ('contract','last_support')):
            if verified_entry.get(key)!=entry.get(key):raise ValueError('verified_team_checkpoint_identity_changed')
        evidence=receipt.get('evidence',{})
        if (evidence.get('schema')!='automata-entry-effect-evidence01-1' or evidence.get('source')!=source or
            not evidence.get('owner') or not evidence.get('verifier') or not isinstance(evidence.get('frames'),list) or not evidence['frames']):
            raise ValueError('verified_owned_entry_evidence_required')
        from execution_timing import valid_clock,CLOCK
        from plan_semantics import frame_max_age_ms
        frame_limit=frame_max_age_ms(s['handoff']['plan'])
        for frame in evidence['frames']:
            clocks=[frame.get(k) for k in ('capture_started','consumer_readable','verified_at')]
            if not all(valid_clock(c) for c in clocks) or any(any(c[k]!=clocks[0][k] for k in CLOCK) for c in clocks):
                raise ValueError('entry_effect_evidence_clock_invalid')
            times=[c['now_ms'] for c in clocks]
            if not times[0]<=times[1]<=times[2] or times[2]-times[0]>frame_limit:raise ValueError('entry_effect_evidence_stale')
            path=Path(frame['original_path']).resolve()
            if not path.is_relative_to(self.path(parent_task_id).resolve()) or hashlib.sha256(bounded_read(path,32*1024*1024)).hexdigest()!=frame['sha256']:
                raise ValueError('entry_effect_evidence_bytes_changed')
        return request,t,s,receipt

    def create_entry_continuation(self,parent_task_id,request_id,continuation_request_id):
        """Invoke original 01 initializer once. A lost reply is reconciled, never resent."""
        if not isinstance(continuation_request_id,str) or not continuation_request_id.strip():raise ValueError('continuation_request_id_required')
        with Store(self.directory/'session-host').owner():
            self._require_released_entry_owner(parent_task_id)
            request,t,s,receipt=self._verified_entry_receipt(parent_task_id,request_id)
            with self.registry.transaction() as db:
                db.execute('CREATE TABLE IF NOT EXISTS entry_continuations(id TEXT PRIMARY KEY,parent TEXT UNIQUE NOT NULL,body TEXT NOT NULL)')
                row=db.execute('SELECT body FROM entry_continuations WHERE id=? OR parent=?',(continuation_request_id,parent_task_id)).fetchone()
                if row:
                    intent=json.loads(row[0])
                    if intent['parent_task_id']!=parent_task_id or intent['receipt_sha256']!=digest(receipt):raise ValueError('continuation_request_conflict')
                else:
                    intent=dict(schema='automata-entry-continuation-intent06-1',request_id=continuation_request_id,
                        parent_task_id=parent_task_id,reconciliation_request_id=request_id,receipt_sha256=digest(receipt),
                        target_task_id=uuid.uuid4().hex,status='blocked',task_created=False,device_dispatch=False)
                    db.execute('INSERT INTO entry_continuations VALUES(?,?,?)',(continuation_request_id,parent_task_id,encode(intent)))
                if intent['status']!='blocked':return dict(intent,retry_allowed=False)
                consumer=getattr(self.executor,'start_entry_continuation',None)
                if not callable(consumer):return dict(intent,error='01_entry_continuation_consumer_missing',retry_allowed=False)
                if request.get('registration_kind')=='owned_live_formation_checkpoint_v1':
                    import execution_entry_continue as entry_consumer
                    if getattr(entry_consumer,'COMMITTED_EFFECT_CONTRACT',None)!=request['registration_kind']:
                        return dict(intent,error='01_committed_effect_consumer_not_integrated',retry_allowed=False)
                intent['status']='uncertain'
                db.execute('UPDATE entry_continuations SET body=? WHERE id=?',(encode(intent),intent['request_id']))
            # Durable uncertain BEFORE calling 01. No automatic second invocation.
            try:
                consumer(parent_task_id,intent['target_task_id'],deepcopy(receipt))
                return self._finish_entry_continuation(intent,request,t,s,receipt)
            except Exception as exc:
                intent['last_error']=type(exc).__name__+':'+str(exc)
                with self.registry.transaction() as db:db.execute('UPDATE entry_continuations SET body=? WHERE id=?',(encode(intent),intent['request_id']))
                return dict(intent,retry_allowed=False)

    def inspect_entry_continuation(self,continuation_request_id):
        """Read existing target only; never invokes an initializer or device."""
        with Store(self.directory/'session-host').owner():
            with self.registry.connect() as db:
                row=db.execute('SELECT body FROM entry_continuations WHERE id=?',(continuation_request_id,)).fetchone()
            if not row:raise ValueError('continuation_request_missing')
            from continuation_support06 import is_b1_child,released_for_child
            intent=json.loads(row[0]);s0_history=is_b1_child(intent)
            if continuation_request_id=='continue-b1-support-stage04-20261105-1' and not s0_history:
                raise ValueError('B1_existing_continuation_changed')
            if s0_history:released_for_child(self,intent)
            else:self._require_released_entry_owner(intent['parent_task_id'])
            if intent.get('kind')=='unissued_preleaf':
                request,t,s,receipt=self._unissued_entry_material(intent['parent_task_id'],intent['review'])
                if digest(receipt)!=intent['receipt_sha256']:raise ValueError('unissued_review_changed')
                if self._continuation_stop_stamp(intent['parent_task_id'])!=intent['stop_mtime_ns']:raise ValueError('new_STOP_invalidates_unissued_continuation')
            else:
                request,t,s,receipt=self._verified_entry_receipt(intent['parent_task_id'],intent['reconciliation_request_id'],s0_history=s0_history)
                if (request.get('registration_kind')=='owned_live_formation_checkpoint_v1' and
                        not (self.path(intent['target_task_id'])/'bridge.sqlite3').exists()):
                    return dict(intent,error='01_continuation_target_absent_reconcile_required',retry_allowed=False)
            if not (self.path(intent['target_task_id'])/'bridge.sqlite3').exists():return dict(intent,retry_allowed=False)
            return self._finish_entry_continuation(intent,request,t,s,receipt)

    def _finish_entry_continuation(self,intent,request,parent,state,receipt):
        if intent.get('status')=='continuation_created' and request.get('registration_kind')=='committed_swap_player_support_restore_v1':
            from continuation_successor06 import inspect_created
            return inspect_created(self,intent,request,parent,state,receipt)
        if (request.get('registration_kind')=='owned_live_formation_checkpoint_v1' and
                not (self.path(intent['target_task_id'])/'bridge.sqlite3').exists()):
            raise ValueError('01_committed_continuation_target_missing')
        target=intent['target_task_id'];bridge=self.executor._bridge(target)
        with bridge.store.connect() as db:child=bridge.store.state(db);bridge._check_plan(child)
        provenance=dict(task_id=parent['task_id'],action_id=request['action_id'],reconciliation_request_id=request['request_id'],receipt_sha256=digest(receipt))
        if child.get('continuation_parent')!=provenance or child.get('task_id')!=target:
            raise ValueError('01_continuation_provenance_required')
        for key in ('session_id','plan_sha256','quest_attempt_id','cursor','used_actions','retry','party_generation','card_generation','wave','turn','turn_id','game_actions','native_v2_dispatches'):
            if child.get(key)!=state.get(key):raise ValueError('01_continuation_progress_changed:'+key)
        if ('owned_runtime' in child or child.get('pending_operation') or child.get('collector_binding') or
            child.get('observation') or child.get('native_v2_observation') or child.get('supervised_trial') or child.get('t1_lifecycle_trial') or
            child.get('card_snapshot') or child.get('native_v2_snapshot') or child.get('native_v2_active') or
            child.get('temporary_support_policy') or child.get('player_entry_declaration')):
            raise ValueError('01_continuation_requires_new_owner_scope_and_observation')
        folder=Path(child['entry_session_path']).resolve()
        if not folder.is_relative_to(self.path(target).resolve()):raise ValueError('01_continuation_entry_store_outside_target')
        entry=load_json((folder/'state.json').read_bytes())
        from current_support06 import CONTRACT as SUPPORT_CONTRACT
        current_support=request.get('registration_kind')==SUPPORT_CONTRACT
        phase=('support' if current_support else receipt['verified_checkpoint']['entry_state']['phase'] if intent.get('kind')=='unissued_preleaf' else entry_effect_contract(request['original_pending'],request.get('review_kind','effect'))[1])
        player_restore=(request.get('review_kind')=='player_support_restore' and
            receipt.get('outcome')=='player_support_restored') or receipt.get('kind')=='player_restore_setup_rejected_before_capture' or receipt.get('support_preview_discarded') is True
        if phase not in ('team','team_preparation','entry_interrupted','support_expired','title','support_refresh_confirmation','settlement','ap_refill','ap_refill_confirm') and not ((player_restore or receipt.get('outcome') in ('title_support_observed','support_search_observed','support_refresh_confirmed_verified','repeat_support_verified','apple_confirmed_verified')) and phase=='support') and not (
                (receipt.get('outcome')=='quest_entered_start_verified' or
                    (intent.get('kind')=='unissued_preleaf' and state.get('continuation_checkpoint',{}).get('outcome')=='quest_entered_start_verified')) and phase=='verify_start'):
            raise ValueError('01_verified_entry_preparation_phase_required')
        if entry.get('pending') or entry.get('phase')!=phase or child.get('phase')!='entry':raise ValueError('01_continuation_team_required')
        if intent.get('kind')=='unissued_preleaf':
            _,_,_,review=self._unissued_entry_material(parent['task_id'],receipt)
            expected_entry=review['verified_checkpoint']['entry_state'] if review.get('support_preview_discarded') else self._entry_snapshot(parent['task_id'])[2]
        else:expected_entry=receipt['verified_checkpoint']['entry_state']
        if (current_support or request.get('registration_kind')=='owned_live_formation_checkpoint_v1') and entry!=expected_entry:
            raise ValueError('01_committed_checkpoint_changed')
        for key in ('context','contract','last_support'):
            if entry.get(key)!=expected_entry.get(key):raise ValueError('01_continuation_entry_identity_changed')
        with bridge.store.connect() as db:
            if any(json.loads(r[0]).get('event') in ('trial_leaf_reserved','t1_lifecycle_intent') for r in db.execute('SELECT body FROM events')):
                raise ValueError('01_continuation_must_not_copy_budget_events')
        if bridge.store.stop_file.exists():raise ValueError('01_continuation_target_stopped')
        raw=(self.path(parent['task_id'])/'frozen-plan.json').read_bytes()
        if hashlib.sha256(raw).hexdigest()!=parent['binding']['file_sha256']:raise ValueError('continuation_frozen_plan_changed')
        (self.path(target)/'frozen-plan.json').write_bytes(raw)
        (self.path(target)/'task-marker.json').write_text(encode(dict(task_id=target,plan_sha256=parent['binding']['plan_sha256'])),encoding='utf-8')
        metadata=dict(parent,task_id=target,request_id=intent['request_id'],run_generation=parent.get('run_generation',0)+1,
            previous_task_id=parent['task_id'],continuation_parent=provenance,continuation_kind=intent.get('kind','verified_effect'),status='trial_waiting_owner',pause_requested=False,
            requires_reconciliation=False,checkpoint=None,model_invocation=None,session_reserved_ms=0,
            frozen_path=str(self.path(target)/'frozen-plan.json'),game_actions=child.get('game_actions',0),created_at=self.clock(),updated_at=self.clock())
        if request.get('registration_kind')=='owned_live_formation_checkpoint_v1':
            metadata.update(historical_checkpoint_only=True,current_scene=None,execution_authorized=False,
                requires_current_scene_reconciliation=True)
        if current_support:
            metadata.update(current_scene=None,current_scene_checkpoint='support_list',execution_authorized=False,
                requires_current_scene_reconciliation=True,historical_swap_preserved=True)
        for key in ('startup','owner_launch_claimed','execution_budget','launch_diagnostic','error','host_error'):metadata.pop(key,None)
        with self.registry.transaction() as db:
            old=db.execute('SELECT body FROM tasks WHERE id=?',(target,)).fetchone()
            if old:
                if json.loads(old[0]).get('continuation_parent')!=provenance:raise ValueError('continuation_target_registry_conflict')
            else:db.execute('INSERT INTO tasks VALUES(?,?,?)',(target,digest(provenance),encode(metadata)))
            intent=dict(intent,status='continuation_created',task_created=True,continuation_parent=provenance,requires_current_owner_revalidation=True)
            db.execute('UPDATE entry_continuations SET body=? WHERE id=?',(encode(intent),intent['request_id']))
        return dict(intent,retry_allowed=False,requires_current_owner_revalidation=True)

    def _continuation_stop_stamp(self,task_id):
        path=self.path(task_id)/'STOP'
        return path.stat().st_mtime_ns if path.exists() else None

    def _unissued_entry_material(self,parent_task_id,review):
        t,s,entry=self._entry_snapshot(parent_task_id)
        pending=entry.get('pending') or {}
        from home_navigation01 import unissued_home_ticket
        home_unissued=unissued_home_ticket(pending,review.get('reason'))
        from execution_player_restore import unissued_support_ticket
        from execution_support_precommand import eligible as support_precommand_eligible
        support_precommand=support_precommand_eligible(s,entry) and bool(review.get('support_precommand_checkpoint'))
        support_unissued=(unissued_support_ticket(s,entry) or support_precommand) and review.get('support_preview_discarded') is True
        precommand=review.get('reserved_precommand_proof') if home_unissued or support_precommand else None
        connect_only=review.get('kind')=='owner_connect_failed_before_binding'
        setup_only=review.get('kind') in ('player_restore_setup_rejected_before_capture','entry_projection_rejected_before_ticket')
        if setup_only:
            from execution_player_restore import restored_checkpoint,observation_deadline_rejection,team_projection_rejection,entered_reader_setup_rejection,entered_publication_rejection
            if (not (self.path(parent_task_id)/'STOP').exists() or s['phase']!='stopped' or
                not ((team_projection_rejection(s,entry) or entered_reader_setup_rejection(s,entry) or entered_publication_rejection(s,entry)) if review.get('kind')=='entry_projection_rejected_before_ticket' else restored_checkpoint(s,entry) or observation_deadline_rejection(s,entry)) or entry.get('pending') is not None or review.get('entry_action') is not None or
                review.get('action_id') is not None or (s.get('supervised_trial') or {}).get('used')):
                raise ValueError('original_player_restore_setup_failure_required')
        if connect_only:
            from execution_entry_reconcile import completed_enter_proof
            if ((self.path(parent_task_id)/'STOP').exists() or s['phase']!='paused' or s.get('reason')!='pause_at_boundary' or
                s.get('owned_runtime') or s.get('supervised_trial') or s.get('t1_lifecycle_trial') or
                (entry.get('phase') not in ('team','team_preparation') and not completed_enter_proof(s,entry)) or
                entry.get('phase')!=review.get('verified_checkpoint',{}).get('entry_state',{}).get('phase') or
                entry.get('pending') is not None or review.get('entry_action') is not None or
                review.get('action_id') is not None):raise ValueError('original_unbound_connect_failure_required')
        if (s.get('unissued_entry_review')!=review or review.get('kind') not in ('entry_rejected_before_input','owner_connect_failed_before_binding','player_restore_setup_rejected_before_capture','entry_projection_rejected_before_ticket') or
            review.get('input_dispatched') is not False or review.get('pending_ticket_preserved') is not True or
            review.get('budget_refunded') is not False or (not s.get('continuation_parent') and not support_precommand) or (not connect_only and not setup_only and (
            not (self.path(parent_task_id)/'STOP').exists() or s['phase']!='stopped' or (pending.get('dispatch_state')!='uncertain' and not home_unissued) or
            (pending.get('kind') not in ('team_change_formation','team_open_master_equipment','team_return_master_equipment','team_swap_slots','team_confirm_formation') and not home_unissued and not support_unissued) or
            pending!=review.get('entry_action') or pending.get('action_id')!=review.get('action_id') or
            s.get('supervised_trial',{}).get('used')!=(precommand.get('total_reservations',1) if precommand else 0))) or
            s.get('pending_operation') or s.get('owned_runtime',{}).get('pending')):
            raise ValueError('original_unissued_team_ticket_proof_required')
        for current,baseline,key in (('current_game_actions','inherited_game_actions','game_actions'),
                                    ('current_native_v2_dispatches','inherited_native_v2_dispatches','native_v2_dispatches')):
            delta=(precommand or {}).get('game_counter_delta' if key=='game_actions' else 'native_counter_delta',0)
            if review.get(current)!=review.get(baseline)+delta or review.get(current)!=s.get(key):raise ValueError('current_ticket_added_dispatch_or_reservation')
        entry_path=Path(s['entry_session_path'])/'state.json'
        if hashlib.sha256(entry_path.read_bytes()).hexdigest()!=review.get('entry_state_sha256'):raise ValueError('unissued_entry_state_changed')
        log=self.path(parent_task_id)/'owner01/events.jsonl'
        if hashlib.sha256(bounded_read(log,32*1024*1024)).hexdigest()!=review.get('owner_log_sha256'):raise ValueError('unissued_owner_log_changed')
        request=dict(request_id='unissued:'+digest(review),action_id=review['action_id'])
        return request,t,s,deepcopy(review)

    def create_unissued_entry_continuation(self,parent_task_id,continuation_request_id,authorization_ref):
        """Explicit recovery of only a proven pre-leaf rejected TEAM ticket."""
        if not all(isinstance(x,str) and x.strip() for x in (continuation_request_id,authorization_ref)):
            raise ValueError('explicit_unissued_continuation_reference_required')
        with Store(self.directory/'session-host').owner():
            self._require_released_entry_owner(parent_task_id)
            with self.registry.transaction() as db:
                db.execute('CREATE TABLE IF NOT EXISTS entry_continuations(id TEXT PRIMARY KEY,parent TEXT UNIQUE NOT NULL,body TEXT NOT NULL)')
                old=db.execute('SELECT body FROM entry_continuations WHERE id=? OR parent=?',(continuation_request_id,parent_task_id)).fetchone()
                intent=json.loads(old[0]) if old else None
            if intent:
                if intent['parent_task_id']!=parent_task_id or intent.get('kind')!='unissued_preleaf':raise ValueError('continuation_request_conflict')
                if intent['request_id']==continuation_request_id and intent['authorization_ref']!=authorization_ref:raise ValueError('unissued_continuation_authority_conflict')
                request,t,s,review=self._unissued_entry_material(parent_task_id,intent['review'])
                if self._continuation_stop_stamp(parent_task_id)!=intent['stop_mtime_ns']:raise ValueError('new_STOP_invalidates_unissued_continuation')
                if intent['status']!='blocked':return dict(intent,retry_allowed=False)
            else:
                from execution_entry import review_unissued_entry
                review=review_unissued_entry(self._bridge(parent_task_id),self.path(parent_task_id)/'owner01',authorization_ref)
                request,t,s,review=self._unissued_entry_material(parent_task_id,review)
                intent=dict(schema='automata-entry-continuation-intent06-1',kind='unissued_preleaf',request_id=continuation_request_id,
                    parent_task_id=parent_task_id,reconciliation_request_id=request['request_id'],receipt_sha256=digest(review),
                    target_task_id=uuid.uuid4().hex,status='blocked',review=review,authorization_ref=authorization_ref,
                    stop_mtime_ns=self._continuation_stop_stamp(parent_task_id),task_created=False,device_dispatch=False)
                with self.registry.transaction() as db:db.execute('INSERT INTO entry_continuations VALUES(?,?,?)',(continuation_request_id,parent_task_id,encode(intent)))
            consumer=getattr(self.executor,'start_unissued_entry_continuation',None)
            if not callable(consumer):return dict(intent,error='01_unissued_entry_continuation_consumer_missing',retry_allowed=False)
            intent['status']='uncertain'
            with self.registry.transaction() as db:db.execute('UPDATE entry_continuations SET body=? WHERE id=?',(encode(intent),intent['request_id']))
            try:
                consumer(parent_task_id,intent['target_task_id'],deepcopy(review))
                if self._continuation_stop_stamp(parent_task_id)!=intent['stop_mtime_ns']:raise ValueError('new_STOP_invalidates_unissued_continuation')
                return self._finish_entry_continuation(intent,request,t,s,review)
            except Exception as exc:
                intent['last_error']=type(exc).__name__+':'+str(exc)
                with self.registry.transaction() as db:db.execute('UPDATE entry_continuations SET body=? WHERE id=?',(encode(intent),intent['request_id']))
                return dict(intent,retry_allowed=False)

    def family_budget(self,task_id):
        """Original reservations with append-only AP ceiling amendments; no refund."""
        from task_runs import summary
        with self.registry.connect() as db:
            t=self._row(db,task_id)
            db.execute('CREATE TABLE IF NOT EXISTS family_ap_amendments(id TEXT PRIMARY KEY, family TEXT NOT NULL, body TEXT NOT NULL)')
            amendments=[json.loads(r[0]) for r in db.execute('SELECT body FROM family_ap_amendments WHERE family=? ORDER BY rowid',(t['run_family'],))]
            authorities=[]
            if db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='normal_entry_authorities'").fetchone():
                authorities=[json.loads(r[0]) for r in db.execute('SELECT body FROM normal_entry_authorities') if json.loads(r[0])['run_family']==t['run_family']]
        result=summary(self,t)
        if amendments:
            result['total']['ap']=amendments[-1]['ap_total']
            result['remaining']['ap']=max(0,result['total']['ap']-result['used']['ap'])
            result['total']['refills']=amendments[-1].get('refills_total',t['frozen_budget']['refills'])
            result['remaining']['refills']=max(0,result['total']['refills']-result['used']['refills'])
        result['ap_amendments']=amendments
        result['resource_amendments']=deepcopy(amendments)  # legacy ap_amendments remains compatible
        # 01 may legally enter a normal quest before its exact AP cost is visible.
        # Correlate its cost record with its ORIGINAL entry reservation; never
        # turn absent/unknown AP into a zero charge or count a cost twice.
        from task_runs import family_rows
        unknown=[];extra_ap=0
        with self.registry.connect() as db:family=family_rows(db,t['run_family'])
        for row in family:
            original=Store(self.path(row['task_id']))
            with original.connect() as db:
                state=original.state(db);charges={}
                for (raw,) in db.execute("SELECT body FROM events WHERE json_type(body)!='object' OR json_type(body,'$.event') IS NULL OR json_extract(body,'$.event')='trial_leaf_reserved'"):
                    event=json.loads(raw)
                    if event.get('event')=='trial_leaf_reserved' and event.get('costs',{}).get('entries'):
                        charges[event['request_id']]=event['costs']
                for action,cost in state.get('normal_entry_costs',{}).items():
                    if action not in charges:continue
                    if cost.get('schema')!='automata-normal-entry-cost01-1' or cost.get('action_id')!=action:
                        raise ValueError('original_normal_entry_cost_contract_invalid')
                    ap=cost.get('actual_ap_cost')
                    if ap is None:unknown.append(dict(task_id=row['task_id'],action_id=action,record=deepcopy(cost)))
                    elif type(ap) is not int or ap<0:raise ValueError('original_normal_entry_cost_invalid')
                    else:extra_ap+=max(0,ap-charges[action].get('ap',0))
                for action,charge in charges.items():
                    if 'ap' not in charge and action not in state.get('normal_entry_costs',{}):
                        unknown.append(dict(task_id=row['task_id'],action_id=action,record=None,reason='original_AP_cost_receipt_missing'))
        result['known_ap_used']=result['used']['ap']+extra_ap
        result['unknown_ap_costs']=unknown
        result['ap_cost_status']='unknown' if unknown else 'known_reserved_costs'
        result['normal_entry_authorities']=authorities
        result['ap_numeric_limit_status']='normal_entry_authority_existing_AP' if authorities else 'numeric_ceiling'
        result['used']['ap']=None if unknown else result['known_ap_used']
        result['remaining']['ap']=None if unknown else max(0,result['total']['ap']-result['known_ap_used'])
        return result

    def authorize_normal_quest_entry(self,task_id,authorization_id,max_entries,operator,authorization_ref):
        """Explicit normal existing-AP authority; no fabricated AP amount/refill."""
        require_separate_authorization(authorization_ref)
        if type(max_entries) is not int or not 1<=max_entries<=2 or not all(isinstance(x,str) and x.strip() for x in (authorization_id,operator,authorization_ref)):
            raise ValueError('bounded_normal_entry_authority_required')
        with Store(self.directory/'session-host').owner():
            hpath=self.directory/'session-host/state.json'
            if hpath.exists():
                h=load_json(hpath.read_bytes())
                if h.get('owner_released') is not True or h.get('device_connected') or h.get('lease_held'):raise ValueError('normal_entry_authority_owner_release_required')
            shared=self.family_budget(task_id)
            with self.registry.transaction() as db:
                t=self._row(db,task_id)
                from current_entry_grant import authorize
                authorize(self,db,t,authorization_id,max_entries,operator,authorization_ref)
                payload=dict(schema='automata-normal-quest-entry-authority06-1',authorization_id=authorization_id,
                    run_family=t['run_family'],plan_sha256=t['binding']['plan_sha256'],scope=t['binding']['scope'],
                    max_entries=max_entries,operator=operator,authorization_ref=authorization_ref,
                    permission='normal_quest_entry',ap_cost_may_be_unknown=True,existing_ap_only=True,
                    quartz_allowed=False,command_spells_allowed=False,apple_input_granted=False)
                db.execute('CREATE TABLE IF NOT EXISTS normal_entry_authorities(id TEXT PRIMARY KEY,body TEXT NOT NULL)')
                old=db.execute('SELECT body FROM normal_entry_authorities WHERE id=?',(authorization_id,)).fetchone()
                if old:
                    if json.loads(old[0])!=payload:raise ValueError('normal_entry_authority_id_conflict')
                    return payload
                if max_entries>shared['remaining']['entries']:raise ValueError('normal_entry_family_limit_exceeded')
                db.execute('INSERT INTO normal_entry_authorities VALUES(?,?)',(authorization_id,encode(payload)))
            self._event(t,'normal_quest_entry_authorized',authority=payload,ap_amount=None)
            return payload

    def normal_quest_entry_authority(self,task_id,authorization_id):
        with self.registry.connect() as db:
            t=self._row(db,task_id)
            if not db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='normal_entry_authorities'").fetchone():raise ValueError('normal_entry_authority_missing')
            row=db.execute('SELECT body FROM normal_entry_authorities WHERE id=?',(authorization_id,)).fetchone()
        if not row:raise ValueError('normal_entry_authority_missing')
        value=json.loads(row[0])
        if value['run_family']!=t['run_family'] or value['plan_sha256']!=t['binding']['plan_sha256'] or value['scope']!=t['binding']['scope']:
            raise ValueError('normal_entry_authority_family_changed')
        return value

    def amend_family_ap(self,task_id,amendment_id,expected_ap,ap_total,operator,authorization_ref):
        return self.amend_family_resources(task_id,amendment_id,expected_ap,ap_total,0,0,operator,authorization_ref)

    def append_control_time_batch(self,task_id,batch_id,expected_total_ms,expected_used_ms,additional_ms,operator,authorization_ref):
        """Explicit operator additions; never renew a scope or refund usage."""
        require_separate_authorization(authorization_ref)
        from task_runs import (control_time_total,ensure_time_batch_table,family_rows,time_batches)
        if (not isinstance(batch_id,str) or not batch_id.strip() or
            type(additional_ms) is not int or additional_ms<=0 or
            type(expected_total_ms) is not int or expected_total_ms<0 or
            type(expected_used_ms) is not int or expected_used_ms<0 or
            not all(isinstance(x,str) and x.strip() for x in (operator,authorization_ref))):
            raise ValueError('explicit_positive_control_time_addition_required')
        control=Store(self.directory/'session-host')
        with control.owner():
            health=control.directory/'state.json'
            if health.exists():
                h=load_json(health.read_bytes())
                if h.get('phase')!='stopped' or h.get('owner_released') is not True or h.get('device_connected') or h.get('lease_held'):
                    raise ValueError('time_batch_owner_release_required')
            current=self.family_budget(task_id)
            with self.registry.transaction() as db:
                t=self._row(db,task_id)
                if t['mode'] in ('s0_observation','s1_support'):raise ValueError(t['mode'][:2]+'_single_grant_budget_is_immutable')
                payload=dict(batch_id=batch_id,run_family=t['run_family'],plan_sha256=t['binding']['plan_sha256'],
                    scope=deepcopy(t['binding']['scope']),expected_total_ms=expected_total_ms,expected_used_ms=expected_used_ms,
                    additional_ms=additional_ms,effective_total_ms=expected_total_ms+additional_ms,
                    operator=operator,authorization_ref=authorization_ref,automatic_renewal=False,resources_added=False)
                exists=db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='family_time_batches'").fetchone()
                old=db.execute('SELECT body FROM family_time_batches WHERE id=?',(batch_id,)).fetchone() if exists else None
                if old:
                    if json.loads(old[0])!=payload:raise ValueError('time_batch_id_conflict')
                    return payload
                if current['total']['timeout_ms']!=expected_total_ms or current['used']['timeout_ms']!=expected_used_ms:
                    raise ValueError('time_batch_CAS_changed')
                for row in family_rows(db,t['run_family']):
                    if row['frozen_budget']!=t['frozen_budget'] or row['binding']['plan_sha256']!=t['binding']['plan_sha256'] or row['binding']['scope']!=t['binding']['scope']:
                        raise ValueError('time_batch_family_binding_changed')
                    if hashlib.sha256((self.path(row['task_id'])/'frozen-plan.json').read_bytes()).hexdigest()!=row['binding']['file_sha256']:
                        raise ValueError('time_batch_frozen_plan_changed')
                control_time_total(time_batches(db,t['run_family'])+[payload],t['frozen_budget']['timeout_ms'],
                    t['run_family'],t['binding']['plan_sha256'],t['binding']['scope'])
                ensure_time_batch_table(db,self.directory/'registry'/'time-batch-migrations')
                db.execute('INSERT INTO family_time_batches VALUES(?,?,?)',(batch_id,t['run_family'],encode(payload)))
            self._event(t,'family_control_time_batch_added',batch=payload,budget_refunded=False,scope_renewed=False)
            return payload

    def append_entry_batch(self,task_id,batch_id,expected_total_entries,expected_used_entries,additional_entries,operator,authorization_ref):
        """One explicit retry entry after the recorded support-expiry rejection.

        The old entry reservation and unknown AP stay charged. This does not
        grant input, restart a task, or increase AP/refill/control-time limits.
        """
        require_separate_authorization(authorization_ref)
        from task_runs import ENTRY_BASIC_BATCH_ID,entry_batches,entry_total,family_rows
        if (batch_id!=ENTRY_BASIC_BATCH_ID or
                any(type(v) is not int or v!=1 for v in (expected_total_entries,expected_used_entries,additional_entries)) or
                not all(isinstance(v,str) and v.strip() for v in (operator,authorization_ref))):
            raise ValueError('explicit_single_entry_batch_required')
        control=Store(self.directory/'session-host')
        with control.owner():
            health=load_json((control.directory/'state.json').read_bytes())
            if (health.get('phase')!='stopped' or health.get('owner_released') is not True or
                    health.get('device_connected') or health.get('lease_held')):
                raise ValueError('entry_batch_owner_release_required')
            current=self.family_budget(task_id)
            with self.registry.transaction() as db:
                t=self._row(db,task_id)
                payload=dict(batch_id=batch_id,run_family=t['run_family'],plan_sha256=t['binding']['plan_sha256'],
                    scope=deepcopy(t['binding']['scope']),expected_total_entries=expected_total_entries,
                    expected_used_entries=expected_used_entries,additional_entries=additional_entries,effective_total_entries=2,
                    operator=operator,authorization_ref=authorization_ref,reason='support_selection_expired_before_battle',
                    automatic_renewal=False,resources_added=False,budget_refunded=False)
                old_batches=entry_batches(db,t['run_family'])
                if old_batches:
                    if old_batches!=[payload]:raise ValueError('entry_batch_id_conflict')
                    return payload
                entry_total([payload],t['frozen_budget']['entries'],t['run_family'],t['binding']['plan_sha256'],t['binding']['scope'])
                if current['total']['entries']!=expected_total_entries or current['used']['entries']!=expected_used_entries:
                    raise ValueError('entry_batch_CAS_changed')
                rejected=False
                for row in family_rows(db,t['run_family']):
                    if (row['frozen_budget']!=t['frozen_budget'] or row['binding']['plan_sha256']!=t['binding']['plan_sha256'] or
                            row['binding']['scope']!=t['binding']['scope'] or
                            hashlib.sha256((self.path(row['task_id'])/'frozen-plan.json').read_bytes()).hexdigest()!=row['binding']['file_sha256']):
                        raise ValueError('entry_batch_family_binding_changed')
                    store=Store(self.path(row['task_id']))
                    with store.connect() as journal:
                        state=store.state(journal)
                        for proof in state.get('entry_effect_reconciliations',{}).values():
                            if proof.get('outcome')=='quest_entry_support_expired_verified':
                                rejected=True
                if not rejected:raise ValueError('entry_batch_verified_support_rejection_required')
                db.execute('CREATE TABLE IF NOT EXISTS family_entry_batches(id TEXT PRIMARY KEY,family TEXT NOT NULL,body TEXT NOT NULL)')
                db.execute('INSERT INTO family_entry_batches VALUES(?,?,?)',(batch_id,t['run_family'],encode(payload)))
            self._event(t,'family_entry_batch_added',batch=payload,budget_refunded=False,scope_renewed=False)
            return payload

    def append_control_input_batch(self,task_id,batch_id,expected_total,expected_used,additional,operator,authorization_ref):
        """One basic-run input/search addition; old scopes and all usage remain."""
        require_separate_authorization(authorization_ref)
        from task_runs import CONTROL_INPUT_BASIC_BATCH_ID,control_input_batches,control_input_totals,family_rows
        keys={'max_inputs','support_refreshes'}
        if (batch_id!=CONTROL_INPUT_BASIC_BATCH_ID or
                not all(isinstance(v,dict) and set(v)==keys and all(type(n) is int for n in v.values())
                    for v in (expected_total,expected_used,additional)) or
                expected_total!=dict(max_inputs=50,support_refreshes=1) or additional!=dict(max_inputs=50,support_refreshes=3) or
                not all(isinstance(v,str) and v.strip() for v in (operator,authorization_ref))):
            raise ValueError('explicit_single_control_input_batch_required')
        control=Store(self.directory/'session-host')
        with control.owner():
            health=load_json((control.directory/'state.json').read_bytes())
            if (health.get('phase')!='stopped' or health.get('owner_released') is not True or
                    health.get('device_connected') or health.get('lease_held')):
                raise ValueError('control_input_batch_owner_release_required')
            current=self.family_budget(task_id)
            with self.registry.transaction() as db:
                t=self._row(db,task_id)
                payload=dict(batch_id=batch_id,run_family=t['run_family'],plan_sha256=t['binding']['plan_sha256'],
                    scope=deepcopy(t['binding']['scope']),expected_total=deepcopy(expected_total),expected_used=deepcopy(expected_used),
                    additional=deepcopy(additional),effective_total={k:expected_total[k]+additional[k] for k in keys},
                    operator=operator,authorization_ref=authorization_ref,automatic_renewal=False,
                    resources_added=False,budget_refunded=False)
                old=control_input_batches(db,t['run_family'])
                if old:
                    if old!=[payload]:raise ValueError('control_input_batch_id_conflict')
                    return payload
                control_input_totals([payload],t['frozen_budget'],t['run_family'],t['binding']['plan_sha256'],t['binding']['scope'])
                if (any(current['total'][k]!=expected_total[k] for k in keys) or
                        any(current['used'][k]!=expected_used[k] for k in keys)):
                    raise ValueError('control_input_batch_CAS_changed')
                for row in family_rows(db,t['run_family']):
                    if (row['frozen_budget']!=t['frozen_budget'] or row['binding']['plan_sha256']!=t['binding']['plan_sha256'] or
                            row['binding']['scope']!=t['binding']['scope']):raise ValueError('control_input_batch_family_binding_changed')
                db.execute('CREATE TABLE IF NOT EXISTS family_control_input_batches(id TEXT PRIMARY KEY,family TEXT NOT NULL,body TEXT NOT NULL)')
                db.execute('INSERT INTO family_control_input_batches VALUES(?,?,?)',(batch_id,t['run_family'],encode(payload)))
            self._event(t,'family_control_input_batch_added',batch=payload,budget_refunded=False,scope_renewed=False)
            return payload

    def amend_family_resources(self,task_id,amendment_id,expected_ap,ap_total,expected_refills,refills_total,operator,authorization_ref):
        """Operator API only. Same family; no input/refill authorization or restart."""
        require_separate_authorization(authorization_ref)
        if not all(isinstance(x,str) and x.strip() for x in (amendment_id,operator,authorization_ref)):
            raise ValueError('explicit_cost_amendment_reference_required')
        if type(ap_total) is not int or type(expected_ap) is not int or not 0<=expected_ap<=ap_total:
            raise ValueError('monotone_integer_ap_ceiling_required')
        if type(refills_total) is not int or type(expected_refills) is not int or not 0<=expected_refills<=refills_total:
            raise ValueError('monotone_integer_apple_ceiling_required')
        control=Store(self.directory/'session-host')
        with control.owner():
            health=control.directory/'state.json'
            if health.exists():
                h=load_json(health.read_bytes())
                if h.get('owner_released') is not True or h.get('lease_held') or h.get('device_connected') or h.get('phase')!='stopped':raise ValueError('owner_release_required_for_cost_amendment')
            current=self.family_budget(task_id)
            with self.registry.transaction() as db:
                t=self._row(db,task_id)
                if t['mode'] in ('s0_observation','s1_support'):raise ValueError(t['mode'][:2]+'_single_grant_budget_is_immutable')
                payload=dict(id=amendment_id,family=t['run_family'],expected_ap=expected_ap,ap_total=ap_total,
                    expected_refills=expected_refills,refills_total=refills_total,operator=operator,authorization_ref=authorization_ref)
                old=db.execute('SELECT body FROM family_ap_amendments WHERE id=?',(amendment_id,)).fetchone()
                if old:
                    if json.loads(old[0])!=payload:raise ValueError('cost_amendment_id_conflict')
                    return payload
                if current['total']['ap']!=expected_ap or current['total']['refills']!=expected_refills:raise ValueError('cost_amendment_version_changed')
                if ap_total<current['known_ap_used'] or refills_total<current['used']['refills']:
                    raise ValueError('cost_ceiling_below_reserved_use')
                from task_runs import family_rows
                for row in family_rows(db,t['run_family']):
                    if hashlib.sha256((self.path(row['task_id'])/'frozen-plan.json').read_bytes()).hexdigest()!=row['binding']['file_sha256']:
                        raise ValueError('cost_amendment_frozen_plan_changed')
                    with Store(self.path(row['task_id'])).connect() as original:
                        s=Store(self.path(row['task_id'])).state(original)
                        if s['plan_sha256']!=row['binding']['plan_sha256']:raise ValueError('cost_amendment_plan_binding_changed')
                        if s['pending_operation'] or any(json.loads(x[0])['status'] in ('intent','dispatched','returned','uncertain')
                            for x in original.execute('SELECT body FROM operations')):raise ValueError('cost_amendment_pending_reconcile')
                db.execute('INSERT INTO family_ap_amendments VALUES(?,?,?)',(amendment_id,t['run_family'],encode(payload)))
            self._event(t,'family_ap_ceiling_amended',amendment=payload,budget_refunded=False)
            return payload

    def register_completed_batch_origin(self,new_task_id,previous_task_id,completed_task_id,operator,authorization_ref):
        require_separate_authorization(authorization_ref)
        from completed_batch06 import register
        return register(self,new_task_id,previous_task_id,completed_task_id,operator,authorization_ref)

    def _row(self,db,task_id):
        identifier(task_id);row=db.execute('SELECT body FROM tasks WHERE id=?',(task_id,)).fetchone()
        if not row:raise ValueError('unknown_task_id')
        return json.loads(row[0])

    def _save(self,db,t):
        t['updated_at']=self.clock()
        db.execute('UPDATE tasks SET body=? WHERE id=?',(encode(t),t['task_id']))

    def _event(self,t,name,**data):
        store=Store(self.path(t['task_id']))
        with store.transaction() as db:store.event(db,name,task_id=t['task_id'],**data)

    def capabilities(self):
        return dict(schema_version='automata-task-service-capabilities-1',executor=self.executor.capabilities(),
            device=self.executor.device_capabilities(),owned_runtime=self.executor.owned_runtime_capabilities(),
            result_consumer=self.executor.result_capabilities(),
            methods=['preflight','start_task','task_status','list_tasks','events','pause_at_boundary','stop_task','reconcile',
                     'start_result_review','bind_stage05_handle','stage05_call','open_checkpoint','apply_checkpoint_decision'],production_start=False,
            default_mode='production',offline_requires_explicit_mode=True,device_dispatch=False,
            model_host='bounded local subprocess; one explicitly authorized checkpoint per invocation',
            model_actual_acceptance=False,owner_scope='registry reservation only; 01 retains independent DeviceSession/lease')

    def preflight(self,saved,scope,expected=None,device_id=None,authorization=None):
        checked=self.executor.preflight(saved,scope,expected)
        blockers=deepcopy(checked.get('review',{}).get('diagnostics',checked.get('errors',[])))
        for b in blockers:
            b.setdefault('owner','02 / 01');b.setdefault('message',b['code'])
        def block(code,owner,message):blockers.append(dict(code=code,owner=owner,message=message))
        caps=self.executor.capabilities()
        runtime_caps=self.executor.owned_runtime_capabilities();result_caps=self.executor.result_capabilities()
        for code in caps['production_blockers']:block(code,'01 / 03 / 06',code)
        # Evidence is read from configured publication, never supplied as ready=true by a client.
        try:observation=read_monitor(self.monitor_directory)
        except (ValueError,OSError) as exc:observation=dict(status='invalid',blockers=[str(exc)],live_observation=False)
        block('current_session_observation_not_verified','03 / 01','当前会话、身份与控件尚无已验收观测。')
        owner=None
        if device_id:
            with self.registry.connect() as db:
                row=db.execute('SELECT task_id FROM device_tasks WHERE device=?',(device_id,)).fetchone()
                if row:owner=row[0]
        if owner:block('device_task_busy','06','该设备任务保留中，必须先核对旧任务：'+owner)
        block('owned_device_runtime_not_bound','01','尚未绑定01独立DeviceSession/owner及已验收运行通路。')
        # Claims may be recorded for review; no client-controlled authorization enables production.
        block('action_scope_not_authorized','授权范围','本服务当前没有已核验的游戏动作授权。')
        return dict(schema_version='automata-managed-preflight-1',status='blocked',binding=checked.get('binding'),
            owned_runtime_capabilities=runtime_caps,result_capabilities=result_caps,device_capabilities=self.executor.device_capabilities(),
            executor_review=checked,capabilities=caps,observation=observation,device_id=device_id,
            existing_device_task=owner,authorization_review=dict(status='unverified',claim=authorization),
            blockers=blockers,task_created=False,execution_session_created=False,device_dispatch=False,
            model_connected=False,game_actions=0,actual_calls=['GeneralPlanService.preflight',
                'execution_plan.plan_preflight','GeneralPlanService.capabilities','monitor_reader.read_monitor','device_task_registry'])

    def start_task(self,saved,scope,expected,request_id,device_id=None,authorization=None,mode='production'):
        if mode not in ('production','offline'):raise ValueError('invalid_task_mode')
        if not isinstance(request_id,str) or not 1<=len(request_id)<=128:raise ValueError('request_id_required')
        if not isinstance(expected,dict):raise ValueError('saved_binding_required')
        if mode=='offline' and (not isinstance(device_id,str) or not device_id.startswith('offline:')):
            raise ValueError('offline_device_namespace_required')
        # Path is not identity: UI snapshots of identical saved bytes share the same run key.
        identity={k:v for k,v in expected.items() if k!='saved_path'}
        fingerprint=digest(dict(binding=identity,device_id=device_id,mode=mode,authorization=authorization))
        with self.registry.transaction() as db:
            row=db.execute('SELECT fingerprint,task_id FROM starts WHERE request_id=?',(request_id,)).fetchone()
            if row:
                if row[0]!=fingerprint:raise ValueError('start_idempotency_conflict')
                task_id=row[1]
            else:
                # Never restart a previously completed/stopped run by an accidental second click.
                old=db.execute('SELECT id FROM tasks WHERE run_key=? ORDER BY rowid LIMIT 1',(fingerprint,)).fetchone()
                if old:task_id=old[0]
                else:
                    task_id=None
            if task_id:
                db.execute('INSERT OR IGNORE INTO starts VALUES(?,?,?)',(request_id,fingerprint,task_id))
        if task_id:return dict(self.task_status(task_id),deduplicated=True)
        checked=self.preflight(saved,scope,expected,device_id,authorization)
        binding=checked['binding']
        if binding!=expected:
            return dict(checked,errors=[dict(code='saved_binding_changed')],request_record_created=False)
        # Capture exact bytes once; parse and hash THESE bytes, not a second racing load_plan.
        raw=Path(saved).read_bytes();plan=load_json(raw)
        if hashlib.sha256(raw).hexdigest()!=binding['file_sha256'] or digest(plan)!=binding['plan_sha256']:
            raise ValueError('saved_binding_changed')
        created=False
        with self.registry.transaction() as db:
            # Repeat checks under write lock: concurrent CLI/MCP/editor requests cannot double start.
            row=db.execute('SELECT fingerprint,task_id FROM starts WHERE request_id=?',(request_id,)).fetchone()
            if row:
                if row[0]!=fingerprint:raise ValueError('start_idempotency_conflict')
                task_id=row[1]
            else:
                old=db.execute('SELECT id FROM tasks WHERE run_key=? LIMIT 1',(fingerprint,)).fetchone()
                task_id=old[0] if old else None
            if task_id:
                db.execute('INSERT OR IGNORE INTO starts VALUES(?,?,?)',(request_id,fingerprint,task_id))
            else:
                created=True
                task_id=uuid.uuid4().hex;folder=self.path(task_id);folder.mkdir(parents=True)
                (folder/'frozen-plan.json').write_bytes(raw)
                (folder/'task-marker.json').write_text(encode(dict(task_id=task_id,plan_sha256=binding['plan_sha256'])),encoding='utf-8')
                status='blocked';session=False
                if mode=='offline' and checked['executor_review']['status']=='offline_ready':
                    busy=db.execute('SELECT task_id FROM device_tasks WHERE device=?',(device_id,)).fetchone()
                    if not busy:
                        db.execute('INSERT INTO device_tasks VALUES(?,?)',(device_id,task_id));status='initializing'
                    else:checked['blockers'].append(dict(code='device_task_busy',owner='06',message=busy[0]))
                t=dict(task_id=task_id,request_id=request_id,mode=mode,status=status,binding=binding,
                    frozen_path=str(folder/'frozen-plan.json'),preflight=checked,device_id=device_id,
                    execution_session_created=session,task_created=False,request_record_created=True,
                    checkpoint=None,model_invocation=None,created_at=self.clock(),updated_at=self.clock(),
                    admission_deadline=self.clock()+10,
                    pause_requested=False,requires_reconciliation=False,device_dispatch=False,game_actions=0)
                db.execute('INSERT INTO tasks VALUES(?,?,?)',(task_id,fingerprint,encode(t)))
                db.execute('INSERT INTO starts VALUES(?,?,?)',(request_id,fingerprint,task_id))
        # A crash between reservation and initialization is reconciled, never auto-replayed.
        with self.registry.connect() as db:t=self._row(db,task_id)
        if created and t['status']=='initializing':
            try:
                b=PlanBridge(self.path(task_id),clock=self.clock);b.initialize_plan(plan,scope,binding['file_sha256'])
                with b.store.transaction() as db:
                    s=b.store.state(db);s.update(task_id=task_id,saved_binding=binding);b.store.save(db,s)
                with self.registry.transaction() as db:
                    t=self._row(db,task_id);t.update(status='ready_offline',execution_session_created=True,task_created=True);self._save(db,t)
            except Exception as exc:
                with self.registry.transaction() as db:
                    t=self._row(db,task_id);t.update(status='reconciliation_required',requires_reconciliation=True,error=str(exc));self._save(db,t)
        if created:self._event(t,'task_admission',status=t['status'],plan_sha256=binding['plan_sha256'])
        return self.task_status(task_id)

    def _bridge(self,task_id):return self.executor._bridge(task_id)

    def start_s0_observation(self,saved,scope,expected,request_id,authorization_ref,device_binding,budget):
        from independent_s0_admission import admit
        return admit(self,saved,scope,expected,request_id,authorization_ref,device_binding,budget)

    def start_s1_support(self,saved,scope,expected,request_id,authorization_ref,device_binding,budget):
        from independent_s0_admission import admit
        return admit(self,saved,scope,expected,request_id,authorization_ref,device_binding,budget,support=True)

    def start_current_team_entry(self,saved,scope,expected,request_id,authorization_ref,device_binding,budget):
        from independent_s0_admission import admit
        return admit(self,saved,scope,expected,request_id,authorization_ref,device_binding,budget,current_entry=True)

    def inspect_s0_observation(self,request_id):
        return self._inspect_independent_stage(request_id,'s0_observation','s0_capture')

    def inspect_s1_support(self,request_id):
        return self._inspect_independent_stage(request_id,'s1_support','s1_attempt')

    def _inspect_independent_stage(self,request_id,mode,attempt_field):
        """Recover an admission reply by its original ID, even after the grant is withdrawn."""
        with self.registry.connect() as db:
            row=db.execute('SELECT s.fingerprint,t.run_key,t.id,t.body FROM starts s '
                'JOIN tasks t ON t.id=s.task_id WHERE s.request_id=?',(request_id,)).fetchone()
        stage=mode[:2]
        if not row:raise ValueError(f'{stage}_request_not_registered')
        fingerprint,run_key,task_id,body=row
        task=json.loads(body)
        if task['mode']!=mode:raise ValueError(mode+'_request_required')
        grant=task[mode]
        if task['task_id']!=task_id or fingerprint!=run_key or run_key!=grant['scope_id']:
            raise ValueError(stage+'_registered_grant_conflict')
        stopped=(self.path(task_id)/'STOP').is_file()
        details={mode:grant,attempt_field:task.get(attempt_field)}
        if mode=='s1_support':
            details.update(original_request_id=task['request_id'],game_actions=task['game_actions'])
        return dict(request_id=request_id,task_id=task_id,run_family=task['run_family'],
            **details,session_reserved_ms=task['session_reserved_ms'],
            status='stopped' if stopped else task['status'],stop_latched=stopped,inspect_only=True,device_dispatch=False)

    def start_t1_trial(self,saved,scope,expected,request_id,budget,mode='trial',run_generation=0,previous_task_id=None,*,fresh_after_abandoned_skill=None):
        if previous_task_id:
            with self._bridge(previous_task_id).store.connect() as db:prior=self._bridge(previous_task_id).store.state(db)
            if prior.get('entry_effect_reconciliations'):raise ValueError('verified_entry_requires_explicit_continuation')
            if prior.get('entry_session_path'):
                _,_,entry=self._entry_snapshot(previous_task_id)
                if entry.get('pending',{} ) and entry['pending'].get('dispatch_state')!='requested':
                    raise ValueError('dispatched_entry_requires_effect_reconciliation_not_new_attempt')
        from t1_admission import admit
        return admit(self,saved,scope,expected,request_id,budget,mode,run_generation,previous_task_id,
            fresh_after_abandoned_skill=fresh_after_abandoned_skill)

    def start_result_review(self,saved,scope,expected,request_id):
        """Explicit 01 review API, never fallback from a blocked production start."""
        if not isinstance(request_id,str) or not 1<=len(request_id)<=128:raise ValueError('request_id_required')
        pre=self.executor.preflight(saved,scope,expected)
        if pre.get('binding')!=expected:raise ValueError('saved_binding_changed')
        raw=Path(saved).read_bytes()
        if hashlib.sha256(raw).hexdigest()!=expected['file_sha256']:raise ValueError('saved_binding_changed')
        key=digest(dict(mode='offline_review',binding={k:v for k,v in expected.items() if k!='saved_path'}))
        with self.registry.transaction() as db:
            old=db.execute('SELECT fingerprint,task_id FROM starts WHERE request_id=?',(request_id,)).fetchone()
            if old and old[0]!=key:raise ValueError('start_idempotency_conflict')
            same=db.execute('SELECT id FROM tasks WHERE run_key=? LIMIT 1',(key,)).fetchone()
            task_id=old[1] if old else same[0] if same else None
            if not task_id:
                result=self.executor.start_result_review(saved,scope,expected)
                if result.get('status')!='offline_result_review_created':return result
                task_id=result['task_id'];folder=self.path(task_id)
                (folder/'frozen-plan.json').write_bytes(raw)
                (folder/'task-marker.json').write_text(encode(dict(task_id=task_id,plan_sha256=expected['plan_sha256'])),encoding='utf-8')
                t=dict(task_id=task_id,request_id=request_id,mode='offline_review',status='review_only',binding=deepcopy(expected),
                    frozen_path=str(folder/'frozen-plan.json'),preflight=self.preflight(saved,scope,expected),device_id=None,
                    execution_session_created=True,execution_enabled=False,task_created=False,request_record_created=True,
                    review_session_created=True,checkpoint=None,model_invocation=None,created_at=self.clock(),updated_at=self.clock(),
                    pause_requested=False,requires_reconciliation=False,device_dispatch=False,game_actions=0)
                # preflight registry lookup is read-only and device_id=None; no competing owner.
                db.execute('INSERT INTO tasks VALUES(?,?,?)',(task_id,key,encode(t)))
            db.execute('INSERT OR IGNORE INTO starts VALUES(?,?,?)',(request_id,key,task_id))
        return self.task_status(task_id)

    def bind_stage05_handle(self,task_id,runtime):
        """01 supplies its already attached handle. This method never constructs a DeviceSession."""
        from stage05_adapter import Stage05Adapter
        if task_id in self._stage05 and self._stage05[task_id].runtime is not runtime:raise ValueError('task_owner_already_bound')
        adapter=Stage05Adapter(self,task_id,runtime);self._stage05[task_id]=adapter
        self.executor._owned_runtimes[task_id]=runtime
        return adapter.snapshot()

    def stage05_call(self,task_id,method,**args):
        if task_id not in self._stage05:raise ValueError('01_owned_handle_required_no_automatic_reattach')
        return self._stage05[task_id].call(method,**args)

    def _open_result_checkpoint(self,task_id,key):
        if task_id not in self._stage05:raise ValueError('01_owned_handle_required_no_automatic_reattach')
        t=self.task_status(task_id)
        if t['stop_latched'] or t['requires_reconciliation']:raise ValueError('task_not_at_decision_boundary')
        view=self._stage05[task_id].checkpoint_view(key)
        if 'continue_local' in view['allowed_choices']:
            try:self._stage05[task_id].revalidate(key)
            except Exception as exc:
                view['allowed_choices']=['pause','stop'];view['revalidation_error']=str(exc);self.pause_at_boundary(task_id)
        s=self._bridge(task_id).get_state()
        cp=dict(checkpoint_id=uuid.uuid4().hex,result_key=key,stage05=True,feedback=view,
            binding={k:s[k] for k in ('session_id','plan_sha256','quest_attempt_id','turn_id','state_version','party_generation','card_generation')},
            allowed_choices=view['allowed_choices'],status='awaiting_model',created_at=self.clock())
        with self.registry.transaction() as db:
            t=self._row(db,task_id);old=t.get('checkpoint')
            if old and old['status']=='awaiting_model':
                if old.get('result_key')!=key or old['feedback']['result_sha256']!=view['result_sha256']:raise ValueError('checkpoint_pending_reconcile_first')
                return old
            t['checkpoint']=cp;self._save(db,t)
        self._event(t,'stage05_checkpoint_opened',checkpoint=cp)
        return cp

    def list_tasks(self,limit=50):
        if type(limit) is not int or not 1<=limit<=100:raise ValueError('task_list_limit')
        with self.registry.connect() as db:rows=db.execute('SELECT body FROM tasks ORDER BY rowid DESC LIMIT ?',(limit,)).fetchall()
        return dict(tasks=[{k:json.loads(row[0])[k] for k in ('task_id','status','binding','mode','created_at','execution_session_created')} for row in rows],
                    note='Use task_status for fresh STOP and runner state; this is the persisted index.')

    def task_status(self,task_id):
        with self.registry.connect() as db:t=self._row(db,task_id)
        stopped=(self.path(task_id)/'STOP').exists();progress=None
        if t['execution_session_created']:
            progress=self.executor.task_status(task_id)
            original=self._bridge(task_id)
            with original.store.connect() as db:
                state=original.store.state(db);original._check_plan(state)
                if state['plan_sha256']!=t['binding']['plan_sha256']:raise ValueError('public_progress_plan_binding_changed')
                for field in ('support_policy06','entry_trial_transfer06','temporary_support_policy','player_entry_declaration','entry_progress','supervised_trial','t1_lifecycle_trial','post_stop_observation','ap_recovery',
                    'local_execution_receipt','entry_readonly_poststates','entry_effect_reconciliations','continuation_parent','normal_entry_costs',
                    'unissued_entry_review','entry_continuation_receipt','unissued_continuation_receipt'):
                    progress[field]=deepcopy(state.get(field))
                progress['support_policy_status']=self.support_policy_status(task_id)
                progress['entry_pending']=None;progress['entry_counters']=None
                if state.get('entry_session_path'):
                    folder=Path(state['entry_session_path']).resolve()
                    if not folder.is_relative_to(self.path(task_id).resolve()):raise ValueError('public_entry_path_outside_task')
                    entry=load_json((folder/'state.json').read_bytes())
                    progress['entry_pending']=deepcopy(entry.get('pending'))
                    counters={k:entry[k] for k in ('retreat_count','reentry_count','support_refresh_count','semantic_dispatch_count','game_dispatch_count','entry_count') if k in entry}
                    progress['entry_counters']=deepcopy(entry.get('counters',counters or None))
                progress['public_state_binding']={k:state[k] for k in ('session_id','plan_sha256','quest_attempt_id','state_version')}
            t['game_actions']=progress['game_actions']
            if progress['status']=='succeeded':t['status']='completed'
            elif progress['pending_operation']:
                t['status']='awaiting_effect'
                if progress['pending_operation']['status']=='uncertain':t.update(status='reconciliation_required',requires_reconciliation=True)
            elif progress['status']=='paused':t['status']='paused'
            elif t['status']=='awaiting_effect':t['status']='ready_offline'
            owned=progress.get('owned_runtime') or {}
            if owned.get('reconciliation_required') or owned.get('recovery_required'):t['requires_reconciliation']=True
        if hashlib.sha256(Path(t['frozen_path']).read_bytes()).hexdigest()!=t['binding']['file_sha256']:
            t.update(status='reconciliation_required',requires_reconciliation=True)
        invocation=t.get('model_invocation')
        if invocation and invocation['status']=='running':
            from clock_contract import read_clock
            now=read_clock();host_clock=invocation.get('host_clock') or {}
            same_boot=bool(now['domain_id'] and now['domain_id']==host_clock.get('domain_id'))
            expired=(not same_boot or now['now_ms']>invocation.get('deadline_ms',-1) or
                     now['now_ms']-invocation.get('heartbeat_ms',-1)>2000 or self.clock()>invocation['deadline_at'])
            if expired:
                t.update(status='reconciliation_required',requires_reconciliation=True)
                invocation.update(status='expired',error='model_host_deadline_or_orphan')
        if t['status']=='initializing' and self.clock()>t['admission_deadline']:
            t.update(status='reconciliation_required',requires_reconciliation=True)
        if stopped:t['status']='stopped'
        with self.registry.transaction() as db:
            # Merge derived status without overwriting simultaneous checkpoint/model updates.
            current=self._row(db,task_id)
            if current['mode'] in ('s0_observation','s1_support'):
                # The owner can commit consumption while progress is read above.
                stopped=(self.path(task_id)/'STOP').exists()
                if stopped:current['status']='stopped'
                if t['requires_reconciliation']:current['requires_reconciliation']=True
            else:
                for key in ('status','requires_reconciliation','game_actions'):current[key]=t[key]
            if invocation and invocation['status']=='expired' and (current.get('model_invocation') or {}).get('invocation_id')==invocation['invocation_id']:
                current['model_invocation']=invocation
            self._save(db,current);t=current
        from task_runs import summary
        shared=self.family_budget(task_id) if t.get('run_family') else summary(self,t)
        resource_amendment=deepcopy(shared['resource_amendments'][-1]) if shared and shared.get('resource_amendments') else None
        return dict(t,shared_budget=shared,resource_amendment=resource_amendment,progress=progress,stop_latched=stopped,runner_stop_observed=bool(progress and progress['runner_stop_observed']),
            owner_handle_local=task_id in self._stage05,
            device_state='not_observed',model_connected=False,
            model_process_status=(t.get('model_invocation') or {}).get('status','not_started'),
            model_actual_evidence=t.get('model_invocation'),live_observation=False,
            blockers=t['preflight']['blockers'] if not t['execution_session_created'] else [],
            stop_entry=dict(directory=str(self.directory),task_id=task_id),schema_version='automata-managed-task-1')

    def events(self,task_id,after=0,limit=50):
        with self.registry.connect() as db:self._row(db,task_id)
        if type(after) is not int or after<0 or type(limit) is not int or not 1<=limit<=100:raise ValueError('event_cursor_invalid')
        store=Store(self.path(task_id))
        with store.connect() as db:rows=db.execute('SELECT seq,body FROM events WHERE seq>? ORDER BY seq LIMIT ?',(after,limit)).fetchall()
        return dict(task_id=task_id,events=[dict(json.loads(r[1]),seq=r[0]) for r in rows],next_cursor=rows[-1][0] if rows else after)

    def pause_at_boundary(self,task_id):
        with self.registry.connect() as db:t=self._row(db,task_id)
        if t['execution_session_created']:self.executor.pause_at_boundary(task_id)
        with self.registry.transaction() as db:
            t=self._row(db,task_id);t['pause_requested']=True
            if not t['execution_session_created'] and t['status'] not in TERMINAL_TASKS:t['status']='paused'
            self._save(db,t)
        self._event(t,'task_pause_requested')
        return self.task_status(task_id)

    def stop_task(self,task_id):
        result=independent_stop(self.directory,task_id)
        # No SQLite wait before the owner Event; cross-process STOP stays durable.
        if task_id in self._stage05:self._stage05[task_id].runtime.session.stop()
        return result

    def reconcile(self,task_id,*,readonly_entry_review=None):
        if readonly_entry_review is not None:
            with Store(self.directory/'session-host').owner():
                self._require_released_entry_owner(task_id)
                with self.registry.connect() as db:
                    from task_runs import family_rows
                    task=self._row(db,task_id)
                    if task.get('previous_task_id'):
                        previous=self._row(db,task['previous_task_id'])
                        if (previous.get('run_family')!=task.get('run_family') or
                                previous.get('run_generation',-1)+1!=task.get('run_generation') or
                                previous.get('frozen_budget')!=task.get('frozen_budget') or
                                {k:v for k,v in previous['binding'].items() if k!='saved_path'}!=
                                {k:v for k,v in task['binding'].items() if k!='saved_path'}):
                            raise ValueError('readonly_entry_family_changed')
                    family=family_rows(db,task.get('run_family'))
                    generations=[row.get('run_generation') for row in family]
                    if (not generations or any(type(g)is not int for g in generations) or
                            len(set(generations))!=len(generations) or task.get('run_generation')!=max(generations)):
                        raise ValueError('readonly_entry_not_latest_unique_generation')
                if hashlib.sha256(Path(task['frozen_path']).read_bytes()).hexdigest()!=task['binding']['file_sha256']:
                    raise ValueError('frozen_file_changed')
                from execution_entry_reconcile import review_readonly_entry
                host=load_json((self.directory/'session-host/state.json').read_bytes())
                receipt=review_readonly_entry(self._bridge(task_id),task,readonly_entry_review,host)
            return dict(task_id=task_id,status='reviewed_readonly_entry_new_run_required',blockers=[],
                readonly_entry_review=receipt,resumed=False,dispatches=0,device_dispatch=False,
                task_status=self.task_status(task_id))
        t=self.task_status(task_id);checks=[]
        if hashlib.sha256(Path(t['frozen_path']).read_bytes()).hexdigest()!=t['binding']['file_sha256']:checks.append('frozen_file_changed')
        if t['execution_session_created']:
            b=self._bridge(task_id)
            with b.store.connect() as db:
                s=b.store.state(db);b._check_plan(s)
                pending=[json.loads(r[0]) for r in db.execute('SELECT body FROM operations') if json.loads(r[0])['status'] in ('intent','dispatched','returned','uncertain')]
            if pending:checks.append('operation_effect_reconciliation_required')
            if s.get('pause_requested') or s['phase'] in ('paused','uncertain'):checks.append('01_resume_adapter_required')
        if t.get('model_invocation') and t['model_invocation']['status'] not in ('completed','cancelled'):checks.append('model_invocation_reconciliation_required')
        if not t['execution_session_created']:checks.append('production_prerequisites_still_blocked')
        if t['status']=='initializing':checks.append('admission_incomplete_no_automatic_replay')
        if t['stop_latched']:checks.append('stop_latched_new_run_review_required')
        owned_review=self.stage05_call(task_id,'reconciliation_status') if task_id in self._stage05 else None
        result=dict(task_id=task_id,status='blocked' if checks else 'reviewed_idle',blockers=checks,
                    owned_reconciliation=owned_review,owner_handle_local=task_id in self._stage05,
                    resumed=False,dispatches=0,device_dispatch=False,task_status=t)
        self._event(t,'reconciliation_reviewed',blockers=checks)
        return result

    def release_offline_reservation(self,task_id):
        t=self.task_status(task_id)
        if t['mode']!='offline' or t['status'] not in TERMINAL_TASKS:raise ValueError('terminal_offline_task_required')
        if t['progress'] and t['progress']['pending_operation']:raise ValueError('pending_operation_requires_reconciliation')
        with self.registry.transaction() as db:db.execute('DELETE FROM device_tasks WHERE task_id=?',(task_id,))
        return dict(task_id=task_id,released=True,device_lease_released=False)

    def open_checkpoint(self,task_id,reason='stage_boundary',result_key=None):
        if result_key is not None:return self._open_result_checkpoint(task_id,result_key)
        t=self.task_status(task_id)
        if not t['execution_session_created'] or t['stop_latched'] or t['requires_reconciliation'] or t['pause_requested']:
            raise ValueError('task_not_at_decision_boundary')
        b=self._bridge(task_id);s=b.get_state()
        with b.store.connect() as db:plan=b.store.state(db)['handoff']['plan']
        if plan.get('status_rules') or s.get('result_checkpoints'):
            raise ValueError('formal_result_checkpoint_required')
        if s['pending_operation'] or s['phase'] in ('paused','stopped','uncertain','succeeded'):raise ValueError('local_boundary_required')
        binding={k:s[k] for k in ('session_id','plan_sha256','quest_attempt_id','turn_id','state_version','party_generation','card_generation')}
        with b.store.connect() as db:
            rows=db.execute('SELECT body FROM operations ORDER BY rowid DESC LIMIT 1').fetchall()
        last=json.loads(rows[0][0]) if rows else None
        feedback=dict(phase=s['phase'],cursor=s['cursor'],used_actions=s['used_actions'],retry=s['retry'],
            frame_id=s['frame_id'],evidence_kind=s['field_evidence_kind'],live_observation=False,
            operation_id=last['operation_id'] if last else None,
            operation_status=last['status'] if last else None,
            effect=last.get('effect') if last and last['status']=='effect_confirmed' else None)
        # Native T1 commits have their own millisecond receipt; do not label
        # them legacy effects or manufacture a wall-clock observation.
        with b.store.connect() as db:native=b.store.state(db).get('native_v2_observation')
        if native is not None:
            feedback.update(native_v2_observation=deepcopy(native),
                native_v2_receipt=deepcopy(last.get('native_v2_commit')) if last else None,
                evidence_kind=native.get('native_evidence_kind',native.get('source','unknown')))
        checkpoint=dict(checkpoint_id=uuid.uuid4().hex,binding=binding,reason=reason,
                        allowed_choices=['continue_local','pause','stop'],status='awaiting_model',created_at=self.clock(),
                        feedback=feedback)
        with self.registry.transaction() as db:
            t=self._row(db,task_id)
            if t.get('checkpoint') and t['checkpoint']['status']=='awaiting_model':return t['checkpoint']
            t['checkpoint']=checkpoint;self._save(db,t)
        self._event(t,'checkpoint_opened',checkpoint=checkpoint)
        return checkpoint

    def apply_checkpoint_decision(self,task_id,decision,evidence_kind):
        if set(decision)!={'checkpoint_id','choice'}:raise ValueError('stage_decision_keys')
        if evidence_kind not in ('synthetic_process','actual_codex'):raise ValueError('decision_evidence_kind')
        with self.registry.connect() as db:before=self._row(db,task_id).get('checkpoint')
        if before and before.get('stage05') and decision.get('choice')=='continue_local':
            try:
                if task_id not in self._stage05:raise ValueError('01_owned_handle_required_no_automatic_reattach')
                checked=self._stage05[task_id].revalidate(before['result_key'])
                if digest(checked['record'])!=before['feedback']['result_sha256']:raise ValueError('checkpoint_evidence_changed')
            except Exception:
                self.pause_at_boundary(task_id);raise
        with self.registry.transaction() as db:
            t=self._row(db,task_id);cp=t.get('checkpoint')
            if not cp or cp['checkpoint_id']!=decision['checkpoint_id']:raise ValueError('checkpoint_mismatch')
            if cp.get('decision')==decision:return cp
            if cp['status']!='awaiting_model' or decision['choice'] not in cp['allowed_choices']:raise ValueError('decision_not_allowed')
            if (self.path(task_id)/'STOP').exists() or t['pause_requested']:raise ValueError('task_stopped_or_paused')
            s=self._bridge(task_id).get_state()
            if decision['choice']=='continue_local' and (s['pending_operation'] or any(s[k]!=v for k,v in cp['binding'].items())):raise ValueError('checkpoint_state_changed')
            cp.update(status='decided',decision=deepcopy(decision),evidence_kind=evidence_kind)
            self._save(db,t)
        if decision['choice']=='pause':self.pause_at_boundary(task_id)
        if decision['choice']=='stop':self.stop_task(task_id)
        self._event(t,'checkpoint_decided',decision=decision,evidence_kind=evidence_kind)
        return cp  # continue_local is NOT a game-action ticket; fresh native checks still required.

    def queue_local_next(self,task_id):
        t=self.task_status(task_id)
        if t['mode']!='offline' or not t['execution_session_created']:raise ValueError('production_runner_unavailable')
        if t['status'] in TERMINAL_TASKS or t['requires_reconciliation'] or t['pause_requested']:raise ValueError('task_requires_reconciliation')
        if t.get('checkpoint') and t['checkpoint']['status']!='decided':raise ValueError('checkpoint_pending')
        if t.get('model_invocation') and t['model_invocation']['status'] not in ('completed','cancelled'):raise ValueError('model_not_completed')
        b=self._bridge(task_id);p=b.preview_next_step()
        cp=t.get('checkpoint')
        if cp and cp.get('stage05'):
            if task_id not in self._stage05:raise ValueError('01_owned_handle_required_no_automatic_reattach')
            checked=self._stage05[task_id].revalidate(cp['result_key'])
            if digest(checked['record'])!=cp['feedback']['result_sha256']:raise ValueError('checkpoint_evidence_changed')
        if not p['allowed_actions']:raise ValueError(';'.join(p['blockers']))
        a=p['allowed_actions'][0]
        return b.submit_decision(dict(schema_version='automata-bridge-decision-1',choice='execute',
            context=p['context'],action_id=a['action_id'],idempotency_key=a['idempotency_key']))
