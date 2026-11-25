"""Fixed T1 native pixel producer. No capture, controller, Store or registration.

Outputs original observation-contract field leaves plus diagnostics. A routing
stage, roster alias or requested action never supplies observed values. Missing
native evidence is unknown, not a guessed enabled state.
"""
from copy import deepcopy
from pathlib import Path
from io import BytesIO
import hashlib,json,time
from PIL import Image

APP=Path(__file__).resolve().parent
ROOT=APP.parents[1]
VERSION='current-t1-fields03-alice08-candidate'
PROFILE='alice-t1-native-2560x1440-1'
MANIFEST=APP/'recognition/current_t1_fields03/manifest.json'
STAGES=('support','team','formation','master_detail','battle','inspect','skill','target','swap','result','recovery')

def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def digest(value):return hashlib.sha256(json.dumps(value,sort_keys=True,allow_nan=False).encode()).hexdigest()
def check_pins():
    meta=json.loads(MANIFEST.read_text(encoding='utf8'))
    for entry in meta['dependencies']:
        if sha(ROOT/entry['path'])!=entry['sha256']:raise ValueError('current_t1_dependency_changed:'+entry['path'])
    for path in meta.get('absent_dependencies',[]):
        if (ROOT/path).exists():raise ValueError('current_t1_unreviewed_optional_asset:'+path)
    return meta

def observed_members(slots,roster):
    """IDs are namespaced aliases, never an initial-slot fallback."""
    result={};seen=set()
    count=len(roster)
    if count not in (3,6):return None
    slots=[r for r in slots if type(r.get('slot'))is int and 1<=r['slot']<=count]
    if len(slots)!=count or sorted(r.get('slot',0) for r in slots)!=list(range(1,count+1)):return None
    for row in slots:
        atlas=row.get('atlas_id')
        matches=[r['party_member_id'] for r in roster if (r.get('data_ref') or {}).get('svt_id')==atlas and atlas is not None]
        if len(matches)!=1 or matches[0] in seen:return None
        seen.add(matches[0]);result[matches[0]]=row['slot']
    return result if set(result)=={r['party_member_id'] for r in roster} else None

def observed_front_members(fronts,roster):
    """Partial CURRENT names only; unseen rear is null, no expected swap fill."""
    result={r['party_member_id']:None for r in roster}
    ids=[r.get('appearance_atlas_id') for r in fronts]
    slots=[r.get('front_slot') for r in fronts]
    if len(fronts)!=3 or sorted(slots)!=[1,2,3]:return None
    for row in fronts:
        atlas=row.get('appearance_atlas_id')
        if atlas is None or ids.count(atlas)!=1:continue
        names=[r['party_member_id'] for r in roster if (r.get('data_ref') or {}).get('svt_id')==atlas]
        if len(names)==1:result[names[0]]=row['front_slot']
    return result if any(v is not None for v in result.values()) else None

def put(packet,name,value,method,diagnostic=None):
    if value is None:return
    frame=packet['frame'];ev=dict(evidence_id=digest([frame['sha256'],name,method,value,packet['resources_sha256']]),
        frame_id=frame['frame_id'],frame_sha256=frame['sha256'],producer_id=VERSION,
        method=method,model_sha256=packet['resources_sha256'],confidence=None)
    packet['fields'][name]=dict(status='candidate',value=deepcopy(value),evidence=[ev],verified_by=None)
    packet['reasons'][name]='pixel_candidate_not_independently_accepted'
    if diagnostic is not None:packet['diagnostics'][name]=diagnostic


def current_action_party(runtime,frame,packet):
    """Six-member identity join using an original observed party source."""
    from t1_event_evidence03 import get
    from execution_pages import digest as effect_digest
    state=runtime._check();pixel=packet['diagnostics'].get('calibrated_pixel') or {}
    previous=state.get('native_v2_observation') or {}
    pending=runtime.bridge.get_operation(state['pending_operation']) if state.get('pending_operation') else None
    if state.get('pending_operation') and (not pending or pending.get('status') not in ('intent','dispatched','returned')):
        raise ValueError('party_pending_input_uncertain')
    now=frame.get('capture_started') or {}
    pending_source=bool(pending and previous.get('operation_id') in (None,pending['operation_id']))
    if pending_source:
        from pending_party_source import choose_pending_party_source
        request_kind=pending['action']['kind']
        purpose=request_kind if request_kind in ('inspect_cards','back_from_cards') else 'next'
        request=dict(frame=previous,purpose=purpose)
        policy=runtime.scope.get('attack_observation_policy')
        if policy is not None:
            from execution_native_v2 import attack_observation_policy
            request['observation_policy']=attack_observation_policy(policy)
        previous=choose_pending_party_source(pending,previous,request_signature=effect_digest(request),
            context=state,current_clock=now)
        original=pending
    else:
        original=runtime.bridge.get_operation(previous.get('operation_id')) if previous.get('operation_id') else None
        commit=(original or {}).get('native_v2_commit') or {}
        if (not original or original.get('status')!='effect_confirmed' or
                commit.get('frame_sha')!=effect_digest(previous) or
                commit.get('receipt',{}).get('frame_id')!=previous.get('frame_id')):
            raise ValueError('party_original_effect_commit_required')
        if original['action']['kind'] not in ('skill','sl_skill','swap','inspect_cards','back_from_cards'):
            raise ValueError('party_intervening_event_requires_new_identity_evidence')
        changed=original['action']['kind']=='swap'
        for key in ('party_generation','card_generation'):
            if original['context'].get(key)+(1 if changed else 0)!=state[key]:
                raise ValueError('party_original_effect_generation_changed')
    for key in ('session_id','plan_sha256','quest_attempt_id','wave','turn'):
        if original['context'].get(key)!=state[key] or packet['context'].get(key)!=state[key]:
            raise ValueError('party_original_effect_context_changed')
    old=previous.get('clock') or {}
    if any(now.get(k)!=old.get(k) or now.get(k) is None for k in ('host_id','boot_id','domain_id','source','unit')) or not old.get('captured_ms',float('inf'))<now.get('now_ms',-1):
        raise ValueError('party_original_effect_clock_changed')
    scene=get(pixel,'scene')
    roster=state['handoff']['plan']['party']
    stem='swap' if scene=='swap_selection' and get(pixel,'swap.complete') is True else 'ally'
    visible={i:get(pixel,f'{stem}.{i}.atlas_id') for i in range(1,7)}
    if scene=='target_selection':
        for i in (1,2,3):
            atlas=get(pixel,f'target.{i}.atlas_id')
            if visible[i] is not None and atlas is not None and visible[i]!=atlas:
                raise ValueError('party_current_target_portrait_conflict')
            if atlas is not None:visible[i]=atlas
    report=packet['diagnostics'].get('battle') or {}
    if scene=='battle_attack_marker' and report.get('scene')==scene and report.get('front_appearances'):
        if report.get('frame_id')!=packet['frame']['frame_id'] or report.get('frame_sha256')!=packet['frame']['sha256']:
            raise ValueError('party_current_battle_portrait_frame_changed')
        for row in report['front_appearances']:
            slot,atlas=row.get('front_slot'),row.get('appearance_atlas_id')
            if type(slot) is int and slot in (1,2,3) and atlas is not None:
                if visible[slot] is not None and visible[slot]!=atlas:
                    raise ValueError('party_current_battle_portrait_conflict')
                visible[slot]=atlas
    party=observed_members([dict(slot=i,atlas_id=atlas) for i,atlas in visible.items()],roster)
    if party is None:
        if any(packet['context'].get(pk)!=state[k] for pk,k in
                (('identity_generation','party_generation'),('card_generation','card_generation'))):
            raise ValueError('party_current_frame_generation_changed')
        if pending and any(pending.get('context',{}).get(k)!=state[k] for k in (
                'session_id','plan_sha256','quest_attempt_id','wave','turn','party_generation','card_generation')):
            raise ValueError('party_current_pending_context_changed')
        kind=pending['action']['kind'] if pending else None
        if kind=='attack' and pending['status']!='intent':
            raise ValueError('party_formation_after_attack_unknown')
        if kind=='swap':
            roles=[r.get('role') for r in pending.get('native_steps',[])]
            route=['master_menu','swap_skill','swap_out','swap_in']
            if (pending['status'] not in ('intent','dispatched') or len(roles)>len(route) or roles!=route[:len(roles)] or
                    any(r.get('status')!='returned' for r in pending.get('native_steps',[]))):
                raise ValueError('party_swap_confirmation_requires_six_current_identities')
            # Only controls before confirm have returned. No exchange could have committed here.
            kind=None
        from stable_party_continuity import hold_party
        held=hold_party(previous.get('party_slots'),roster,visible,
            committed_kind='bound_pre_observation' if pending_source else original['action']['kind'],pending_kind=kind,scene=scene)
        return dict(held,basis='original_bound_party_and_current_front',operation_id=original['operation_id'],
            source_kind='pending_original_party' if pending_source else 'committed_effect',
            effect_frame_id=previous['frame_id'],current_frame_id=packet['frame']['frame_id'])
    if party!=previous.get('party_slots'):
        if not (pending and pending['action']['kind']=='swap' and pending['status']=='returned'):
            raise ValueError('party_current_identity_change_unexplained')
        steps=pending.get('native_steps') or []
        confirm=steps[-1] if steps else {}
        pre=pending.get('pre_observation') or {}
        before=pre.get('party_slots')
        if (any(pending.get('context',{}).get(k)!=state[k] for k in
                    ('session_id','plan_sha256','quest_attempt_id','wave','turn','party_generation','card_generation')) or
                not pre.get('frame_id') or pre.get('field_evidence',{}).get('party_slots')!=pre['frame_id'] or
                before!=previous.get('party_slots')):
            raise ValueError('party_pending_swap_original_evidence_changed')
        if (confirm.get('role')!='swap_confirm' or confirm.get('status')!='returned' or
                not confirm.get('frame_id') or confirm.get('clock_domain')!=now['domain_id'] or
                confirm.get('receipt',{}).get('actual_device_dispatch') is not True or
                type(confirm.get('returned_ms')) not in (int,float) or
                not old['captured_ms']<=confirm['returned_ms']<now['now_ms']):
            raise ValueError('party_pending_swap_confirm_return_required')
        from swap_evidence_candidate import validate_swap_party_change
        semantic=pending['action'].get('semantic') or {}
        validate_swap_party_change(before,party,semantic.get('out_ref'),semantic.get('in_ref'))
    return dict(party_slots=party,operation_id=original['operation_id'],effect_frame_id=previous['frame_id'],
        current_frame_id=packet['frame']['frame_id'],rear_identity_basis='six_current_physical_identities_not_skill_prediction')

def card_page_operation(runtime,state):
    """A not-yet-dispatched remaining-card intent keeps its reviewed prefix."""
    checkpoint=state.get('battle_continuation_checkpoint') or {}
    opid=state.get('pending_operation') or (state.get('native_v2_observation') or {}).get('operation_id')
    proof=checkpoint.get('remaining_attack')
    op=(proof['original_operation'] if not opid and proof else runtime.bridge.get_operation(
        opid or (checkpoint.get('historical_observation') or {}).get('operation_id')))
    if op and op.get('status')=='intent' and op.get('attack_continuation') and not op.get('native_steps'):
        from execution_attack_continue import card_bindings,ROUTE
        old=op['attack_continuation']['original_operation'];selected=card_bindings(old)
        if (op['attack_continuation']!=proof or op['action']!=old['action'] or op['context']!=old['context'] or
                len(selected) not in (1,2) or op.get('native_route')!=ROUTE[len(selected):]):
            raise ValueError('card_page_remaining_intent_prefix_changed')
        return old
    return op


def original_card_page_party(runtime,frame,packet):
    """Hold the original returned card-open party; not three new NP portraits."""
    from t1_event_evidence03 import get
    state=runtime._check();op=card_page_operation(runtime,state)
    if not op or op.get('status') not in ('intent','dispatched','returned','effect_confirmed'):
        raise ValueError('card_page_original_operation_missing')
    original=op;kind=op['action']['kind']
    if kind=='back_from_cards' or kind=='attack' and op.get('attack_origin_scene')=='battle_cards':
        original=runtime.bridge.get_operation(op.get('inspection_operation_id') if kind=='back_from_cards' else op.get('attack_inspection_id'))
        if not original or original.get('status')!='effect_confirmed':raise ValueError('card_page_original_inspect_commit_missing')
    elif kind not in ('inspect_cards','attack'):raise ValueError('card_page_original_open_required')
    for row in (op,original):
        if any(row.get('context',{}).get(k)!=state.get(k) or
                packet['context'].get('identity_generation' if k=='party_generation' else k)!=state.get(k)
                for k in ('session_id','plan_sha256','quest_attempt_id','wave','turn','party_generation','card_generation')):
            raise ValueError('card_page_original_context_changed')
    pre=original.get('pre_observation') or {};party=pre.get('party_slots') or {};roster=state['handoff']['plan']['party']
    if (pre.get('scene')!='battle_attack_marker' or not pre.get('frame_id') or
            pre.get('field_evidence',{}).get('party_slots')!=pre.get('frame_id')):
        raise ValueError('card_page_original_observed_party_missing')
    role='inspect_cards' if original['action']['kind']=='inspect_cards' else 'attack_open'
    steps=original.get('native_steps') or [];opened=[r for r in steps if r.get('role')==role]
    now=frame.get('capture_started') or {};clock=pre.get('clock') or {}
    if (len(opened)!=1 or opened[0].get('status')!='returned' or opened[0].get('frame_id')!=pre.get('frame_id') or
            any(now.get(k) is None or now.get(k)!=clock.get(k) for k in ('host_id','boot_id','domain_id','source','unit')) or
            any(r.get('status')!='returned' or r.get('clock_domain')!=now.get('domain_id') or
                type(r.get('returned_ms')) not in (int,float) or not r['returned_ms']<now.get('now_ms',-1)
                for r in steps+(op.get('native_steps') or []))):
        raise ValueError('card_page_original_open_return_or_clock_missing')
    pixel=packet['diagnostics']['calibrated_pixel']
    from card_page_roster import validate_card_page_roster
    validate_card_page_roster(party,roster,{
        (kind,slot):get(pixel,f'{kind}.{slot}.atlas_id')
        for kind in ('np_card','ally') for slot in (1,2,3)})
    selected_np=[]
    if kind=='attack' and op.get('status')=='dispatched':
        from execution_attack_continue import card_bindings,semantic
        bindings=card_bindings(op)
        if len(bindings) in (1,2) and all(row['kind']=='np' for row in bindings):
            current=[]
            for slot in range(1,6):
                atlas=get(pixel,f'card.{slot}.atlas_id')
                names=[m['party_member_id'] for m in roster if m['data_ref']['svt_id']==atlas]
                current.append((slot,names[0] if len(names)==1 else None,get(pixel,f'card.{slot}.color')))
            expected=[(r['slot'],r['owner'],r['color']) for r in op['pre_observation']['cards']]
            if current==expected and all(get(pixel,f'card.{slot}.order')==0 for slot in range(1,6)):
                for order,row in enumerate(bindings,1):
                    if party.get(row['owner'])!=row['slot'] or get(pixel,f'np_card.{row["slot"]}.order')!=order:break
                    selected_np.append(dict(semantic(row),order=order))
                if len(selected_np)!=len(bindings):selected_np=[]
    return dict(basis='original_returned_card_open',current_pixels=False,party_slots=deepcopy(party),
        operation_id=original['operation_id'],open_frame_id=pre['frame_id'],open_step_id=opened[0]['step_id'],
        context=deepcopy(original['context']),current_frame_id=packet['frame']['frame_id'],
        selected_np=selected_np,selection_operation_id=op['operation_id'] if selected_np else None)


def join_attack_card_context(runtime,frame,packet):
    from execution_native import require,BIND
    from execution_attack_continue import card_bindings,prefix,current_hand,FIELDS,ROUTE
    from t1_event_evidence03 import get
    from current_t1_fields03 import put
    if packet['fields']['scene'].get('value')!='battle_cards' or packet['fields']['battle_context'].get('value') is not None:return
    state=runtime._check();op=card_page_operation(runtime,state)
    if not op or op.get('action',{}).get('kind')!='attack':return
    selected=card_bindings(op)
    if len(selected) not in (1,2):return
    rows=packet['fields'];fid=packet['frame']['frame_id'];sha=packet['frame']['sha256']
    names=[k for k in FIELDS if k!='battle_context']
    if any(rows[k].get('status')!='candidate' or rows[k].get('value') is None or not rows[k].get('evidence') for k in names):return
    require(frame['frame_id']==fid and frame['sha256']==sha and all(
        e.get('frame_id')==fid and e.get('frame_sha256')==sha for k in names for e in rows[k]['evidence']),
        'attack_context_current_fields_source_changed')
    pre=op['pre_observation'];context=pre.get('battle_context');steps=op.get('native_steps') or []
    require(op.get('status')=='dispatched' and op.get('attack_origin_scene')=='battle_cards' and steps and
        op.get('native_route')==ROUTE[len(prefix(op)):] and
        [s['role'] for s in steps]==op['native_route'][:len(steps)] and
        pre.get('field_evidence',{}).get('battle_context')==pre['frame_id'] and
        context==dict(wave=op['context']['wave'],turn=op['context']['turn']) and
        all(op['context'].get(k)==state.get(k) and packet['context'].get('identity_generation' if k=='party_generation' else k)==state.get(k) for k in BIND),
        'attack_context_original_prefix_changed')
    clock=frame['capture_started']
    require(all(clock.get(k)==pre['clock'].get(k) for k in ('host_id','boot_id','domain_id','source','unit')) and
        all(s['status']=='returned' and s['receipt'].get('actual_device_dispatch') is True and
            s['dispatched_ms']<=s['returned_ms']<clock['now_ms'] and s['clock_domain']==clock['domain_id'] for s in steps),
        'attack_context_original_return_or_clock_changed')
    pixel=packet['diagnostics']['calibrated_pixel']
    current={k:get(pixel,'battle.'+k) for k in ('wave','turn')}
    require(all(current[k] is None or current[k]==context[k] for k in current),'attack_context_current_HUD_conflict')
    if current['turn'] is not None or current['wave'] is None:return
    hand={k:deepcopy(rows[k]['value']) for k in names};hand.update(frame_id=fid,card_evidence_frame=fid,
        front={k:v for k,v in hand['party_slots'].items() if v<=3})
    require(hand['party_slots']==pre['party_slots'],'attack_context_current_party_changed')
    current_hand(hand,op,entities=False)
    evidence=dict(basis='same_open_hand_and_returned_NP_prefix_before_third_selection',current_pixels=False,
        original_operation_id=op['operation_id'],source_frame_id=pre['frame_id'],source_context=deepcopy(context),
        returned_step_ids=[s['step_id'] for s in steps],selected_prefix=deepcopy(hand['card_selection']),
        current_frame_id=fid,current_frame_sha256=sha,current_HUD=current,third_card_dispatched=False)
    put(packet,'battle_context',deepcopy(context),'original_returned_card_prefix_not_current_HUD',evidence)


def original_entry_master(runtime,state):
    from repeat_entry01 import is_entry
    entry=getattr(runtime,'entry_session',None)
    code=entry.state.get('observed_mystic_code') if entry else None
    if code is not None:
        context=entry.state['context']
        if (context.get('run_id')!=state.get('session_id') or context.get('quest_attempt_id')!=state.get('quest_attempt_id') or
                type(code.get('id'))is not int or type(code.get('level'))is not int):
            raise ValueError('original_entry_master_context_or_fact_invalid')
        return dict(basis='current_original_entry',current_pixels=False,entry_context=deepcopy(context),value=deepcopy(code))
    handoff=state.get('battle_entry_handoff') or {};fact=handoff.get('master_equipment')
    if fact is None:return None
    code=fact.get('value') or {};effect=handoff.get('entry_effect') or {}
    if (handoff.get('status')!='prepared' or effect.get('effect_verified') is not True or
            not is_entry(effect.get('action')) or
            any(handoff.get('after_context',{}).get(k)!=state[k] for k in ('session_id','plan_sha256','quest_attempt_id')) or
            effect.get('after_context')!=handoff['after_context'] or
            fact.get('source_entry_context')!=effect['action'].get('context') or
            fact.get('basis')!='original_verified_entry_equipment' or fact.get('current_pixels') is not False or
            type(code.get('id'))is not int or type(code.get('level'))is not int):
        raise ValueError('original_entered_master_context_or_fact_invalid')
    return dict(basis='current_original_entry',provenance='original_committed_entry_handoff',current_pixels=False,value=deepcopy(code),
        entry_context=dict(run_id=state['session_id'],quest_attempt_id=state['quest_attempt_id'],
            identity_generation=handoff['after_context']['party_generation']),
        entry_action_id=effect['action']['action_id'],source_entry_context=deepcopy(fact['source_entry_context']),
        entered_context=deepcopy(handoff['after_context']))


def control_values(controls):
    # Original protocol forbids extra reader-specific metadata in controls.
    return [{k:deepcopy(c[k]) for k in ('role','rect','frame_id','binding','evidence_id','enabled')}
            for c in controls if isinstance(c.get('binding'),dict)]

def plan_actions(plan):
    """Original IDs only, including the two recovery skills; no new cursor."""
    turn=plan['turns'][0]
    actions=deepcopy(turn['regular_actions']+turn.get('sl_actions',[]))
    ids=[a['action_id'] for a in actions]
    if len(ids)!=len(set(ids)):raise ValueError('duplicate_original_T1_action_id')
    return actions


def action_coverage(plan,*,include_sl=False):
    """Scope inventory only; never merged into pixel fields."""
    result=[]
    for action in (plan_actions(plan) if include_sl else plan['turns'][0]['regular_actions']):
        result.append(dict(action=deepcopy(action),basis='frozen_plan_scope_not_observation',
            required=['current_actor_identity','positive_ready','current_controls','operation_bound_posteffect'],
            current_evidence='unknown',registered=False))
    return result

def skill_action_fields(rows,party,actions):
    """Join observed physical CD to original action IDs. Plan is only a key map.

    No single-target claim, positive ready or swap effect is inferred here.
    Covers every regular/SL servant skill, not just the first action.
    """
    result={}; seen={}
    for row in rows:
        key=(row.get('front_slot'),row.get('skill_slot'))
        seen.setdefault(key,[]).append(row)
    for action in actions:
        if action.get('kind')!='skill':continue
        position=party.get(action.get('actor_ref'))
        candidates=seen.get((position,action.get('skill')),[]) if position in (1,2,3) else []
        if len(candidates)!=1:continue
        row=candidates[0]
        # The reused reader only establishes cooldown marker/disabled evidence.
        # In particular absence of CD cannot become ready through this join.
        result[action['action_id']]=dict(available=False if row.get('available') is False else None,
            cooldown=row.get('cooldown'),target_semantics_confirmed=None)
    return result

class CurrentT1Fields03:
    def __init__(self,*,damage=False):
        self.meta=check_pins();self.resources_sha256=sha(MANIFEST)
        self.damage=damage;self._readers={}

    def close(self):
        for r in self._readers.values():
            close=getattr(r,'close',None)
            if close:close()
    def __enter__(self):return self
    def __exit__(self,*args):self.close()

    def _reader(self,name):
        if name not in self._readers:
            if name=='team':
                from team_navigation03_v2 import TeamNavigation03
                obj=TeamNavigation03()
            elif name=='formation':
                from team_formation03_v3 import FormationNavigation03
                obj=FormationNavigation03()
            elif name=='battle':
                from battle_marker03_v1 import BattleMarker03
                obj=BattleMarker03()
            elif name=='result':
                from alice_t1_vision import AliceT1Vision
                obj=AliceT1Vision(damage=self.damage)
            elif name=='card_state':
                from current_t1_card_components03 import NativeCardComponents03
                obj=NativeCardComponents03()
            elif name=='native_command_cards':
                from native_command_cards03 import NativeCommandCards03
                obj=NativeCommandCards03()
            elif name=='native_np_cards':
                from native_np_cards03 import NativeNPCards03
                obj=NativeNPCards03()
            elif name=='target_faces':
                from target_face_pixels03 import TargetFacePixels03
                obj=TargetFacePixels03()
            elif name=='support':
                from support_fields03_v4 import SupportFields03
                obj=SupportFields03()
            elif name=='master_surface':
                from team_master_surface03_v1 import TeamMasterSurface03
                obj=TeamMasterSurface03()
            elif name=='calibrated_pixels':
                from t1_pixel_evidence03 import PixelEvidence03
                obj=PixelEvidence03()
            elif name=='basic_battle_pixels':
                from basic_battle_pixels03 import BasicBattlePixels03
                obj=BasicBattlePixels03()
            elif name=='settlement_pixels':
                from settlement_pixels03 import SettlementPixels03
                obj=SettlementPixels03()
            elif name=='np_digits':
                from np_digits_pixels03 import NpDigitsPixels03
                obj=NpDigitsPixels03()
            else:raise ValueError('fixed_reader_required')
            self._readers[name]=obj
        return self._readers[name]

    def analyze(self,path,*,frame_id,stage,roster,context,previous_path=None,actions=(),plan=None,list_generation=None):
        """Read full native pixels. Context is routing, never observed identity.

        No `verified`, `ready`, `party_slots`, card IDs or effect input accepted.
        Production must call the owned adapter, not promote this file API.
        """
        from contract_v2 import ENVELOPE_V2
        start=time.perf_counter();raw=Path(path).read_bytes();hsh=hashlib.sha256(raw).hexdigest()
        basic_plan=bool(plan and plan.get('plan_id')=='bbc-basic-np-np-q-20261105')
        native_cards=None
        with Image.open(BytesIO(raw)) as image:size=list(image.size)
        if stage not in STAGES:raise ValueError('explicit_T1_stage_required')
        fields={k:dict(status='unknown',value=None,evidence=[],verified_by=None)
                for k in ENVELOPE_V2['properties']['fields']['properties']}
        packet=dict(version=VERSION,profile=PROFILE,frame=dict(frame_id=frame_id,sha256=hsh,width=size[0],height=size[1]),
            fields=fields,context=deepcopy(context),stage=stage,resources_sha256=self.resources_sha256,
            diagnostics={},reasons={k:'current_native_evidence_missing' for k in fields},
            accepted=False,device_dispatch=False,source_admission_performed=False,current_clock=None)
        if size!=[2560,1440]:
            packet.update(status='unsupported',reason='exact_native_geometry_required_no_reference_video_stretch')
            return packet
        packet['status']='candidate'
        packet['diagnostics']['result_component_execution']=dict(damage_enabled=self.damage,
            source='AliceT1Vision(damage=explicit_constructor_option)',
            availability='explicit_opt_in_requires_model_and_fusion_acceptance' if self.damage else 'disabled_no_inference',
            production_acceptance=False)
        if stage=='support':
            from current_t1_native03 import support_projection
            if plan is None:raise ValueError('frozen_plan_required_for_support_requirements')
            report=self._reader('support').analyze(path,plan,list_generation=list_generation)
            rows,value=support_projection(report,plan,frame_sha256=hsh,list_generation=list_generation)
            packet['diagnostics'].update(support=report,support_fields=rows)
            if report.get('scene')=='support_list':put(packet,'scene','support_list','original_native_support_page_anchor')
            put(packet,'support_list',value,'same_native_frame_row_field_ROI_and_original_list_generation')
            if value is not None:
                # Frame-local tracks only. A refresh/scroll/new frame yields new
                # occurrences; the binder is the sole source of executable IDs.
                import cv2
                from support_vision import read_image,crop
                im=read_image(path);tracks=[]
                for row in report['support_rows']:
                    box=[round(v*2) for v in row['box']]
                    appearance=hashlib.sha256(crop(im,box).tobytes()).hexdigest()
                    tracks.append(dict(row_id=row['row_id'],track_key=digest([frame_id,list_generation,row['row_id']]),
                        appearance_sha256=appearance))
                put(packet,'support_tracks',dict(list_generation=list_generation,rows=tracks),
                    'current_frame_row_occurrences_no_cross_frame_friend_claim')
            packet['reasons']['support_list']=('same_row_candidates_selectability_and_continuity_unaccepted' if value is not None
                else 'original_entry_list_generation_or_support_page_missing')
            packet['reasons']['support_tracks']='no_stable_friend_track_from_row_or_servant_identity'
        elif stage in ('team','formation'):
            report=(self._reader('team').analyze(path) if stage=='team' else
                    self._reader('formation').analyze(path,frame_id=frame_id,previous_path=previous_path))
            # Team report default uses SHA ID, preserve original current ID for controls.
            for c in report.get('controls',[]):c['frame_id']=frame_id
            packet['diagnostics']['navigation']=report
            put(packet,'scene',report.get('scene'),'original_team_or_formation_positive_anchors')
            party=observed_members(report.get('slots',[]),roster) if report.get('scene') else None
            put(packet,'party_slots',party,'six_current_portraits_unique_roster_alias_not_initial_slot')
            # Navigation controls keep their original entry API; not battle aliases.
            packet['diagnostics']['entry_controls']=deepcopy(report.get('controls',[]))
            packet['reasons']['controls']='entry_navigation_controls_remain_original_entry_API'
            packet['reasons']['mystic_code']='master_entry_or_anonymous_icon_is_not_210_level10_equipped'
            if stage=='team':
                surface=self._reader('master_surface').analyze(path,frame_id=frame_id)
                packet['diagnostics']['master_surface']=surface
                packet['diagnostics']['entry_controls'].extend(deepcopy(surface.get('controls',[])))
        elif stage=='master_detail':
            packet['reasons']['mystic_code']='no_real_native_master_detail_name_level_equipped_reference'
            packet['diagnostics']['required_pixels']=['full_detail_name','full_level','equipped_marker','return_operation']
        else:
            report=self._reader('battle').analyze(path,frame_id=frame_id)
            packet['diagnostics']['battle']=report
            put(packet,'scene',report.get('scene'),'original_battle_marker_competition')
            bc=report['battle_context']
            if report.get('scene') and all(type(bc[k]) is int for k in ('wave','turn')):
                put(packet,'battle_context',bc,'current_HUD_glyphs_not_plan_wave_turn')
            controls=control_values(report.get('controls',[]))
            if controls:put(packet,'controls',controls,'current_attack_or_Back_positive_marker_and_color')
            packet['diagnostics']['physical_skills']=deepcopy(report['skill_page'].get('skills',[]))
            fronts=observed_front_members(report.get('front_appearances',[]),roster) if report.get('scene')=='battle_attack_marker' else None
            if fronts:
                put(packet,'party_slots',fronts,'current_unique_front_name_aliases_unseen_rear_null')
                partial_skills=skill_action_fields(report['skill_page'].get('skills',[]),fronts,actions)
                if partial_skills:put(packet,'skills',partial_skills,'current_front_name_and_physical_CD_to_original_action_id')
            packet['diagnostics']['action_fields']=[dict(action_id=a['action_id'],kind=a['kind'],
                actor_observed_slot=(fronts or {}).get(a.get('actor_ref')),ready=None,
                single_target_required_by_plan=a.get('target_ref') is not None,
                target_window_observed=None,target_selected=None,effect_confirmed=None,
                reason='plan_only_defines_join_keys;current_target_ready_and_posteffect_not_proven') for a in actions]
            packet['reasons']['skills']='nine_physical_CD_candidates_require_current_member_join;ready_never_from_no_CD'
            packet['reasons']['party_slots']='original_entry_or_inspect_continuity_required;rear_not_visible'
            if report.get('scene')=='battle_cards':
                from PIL import Image as PILImage
                import numpy as np
                if basic_plan:
                    with PILImage.open(BytesIO(raw)) as image:
                        native_cards=self._reader('native_command_cards').analyze_rgb(np.array(image.convert('RGB')),
                            frame_id=frame_id,frame_sha256=hsh,context=context)
                    packet['diagnostics']['native_command_cards']=native_cards
                else:
                    with PILImage.open(BytesIO(raw)) as image:fast=self._reader('battle').card_page.predict(image.convert('RGB'))
                    packet['diagnostics']['five_cards']=fast
                    with PILImage.open(BytesIO(raw)) as image:
                        packet['diagnostics']['native_card_state']=self._reader('card_state').analyze(
                            np.array(image.convert('RGB')),fast,frame_id=frame_id,frame_sha256=hsh)
                    if len(fast.get('cards',[]))==5:
                        put(packet,'cards',[dict(slot=c['slot'],owner=None,color=c['color'],selectable=None,entity_id=None)
                            for c in fast['cards']],'current_five_physical_color_ROIs_owner_and_availability_unknown')
                    packet['reasons']['selected_entities']='native_order_and_unselected_coverage_missing;no_entity_allocation'
            if stage in ('target','swap'):
                packet['reasons']['selected_members']='native_target_or_swap_panel_not_calibrated;no_expected_slot_fill'
                packet['reasons']['previous_step_effect']='current_window_and_original_leaf_receipt_both_required'
                packet['diagnostics']['requested_panel']=dict(stage=stage,status='unknown',
                    historical_profile_not_used=True,controls_emitted=False)
            basic_result=bool(plan and plan['turns'][0]['result_requirements'].get('require_settlement'))
            if stage=='result' and not basic_result:
                result=self._reader('result').analyze(path,context,frame_id=frame_id,
                    source=dict(kind='saved_native_pixels',time_source='not_established_by_file_reader'))
                packet['diagnostics']['result_components']=result
                count=result['diagnostics']['t1']['fields']['enemy_count']['value']
                if count is not None:
                    put(packet,'enemy',dict(count=count,binding_id=None,hp=None,bar_index=None,break_observed=None),
                        'complete_enemy_count_text_only_not_Boss_identity_or_Break')
                # Actual critical needs ordinal+CRITICAL+v4+full hit actor binding;
                # existing component windows intentionally do not supply that proof.
                packet['reasons']['attack_result']='component_hits_not_complete_operation_bound_three_card_Extra_result'
                packet['reasons']['enemy']='count_or_Break_popup_not_unique_Boss_binding_and_complete_bar_lifecycle'
            if stage=='recovery':
                packet['diagnostics']['recovery']=dict(status='partial_candidates_only',
                    original_consumer='execution_recovery',used_actions_source='original_Store_only_never_pixels',
                    compare_fields=['party_slots','cards','skills','hp','np','enemy','effects','battle_context'],
                    unsupported=['HP_NP_digits','buff_semantics','Boss_bar_identity','post_restore_cursor_visual_proof'],
                    resume_allowed=False,reason='original_recovery_fresh_reconciliation_required')
        # Additional fields use SEALED scene/ROI/font calibration, never guessed
        # locations or the old reference video's geometry. Missing calibration
        # abstains but the numeric/state/event algorithms remain callable offline.
        from current_t1_native03 import calibrated_projection
        pixel=self._reader('calibrated_pixels').read(path,stage=stage,frame_id=frame_id,context=context)
        if plan and plan.get('plan_id')=='bbc-basic-np-np-q-20261105' and stage in ('battle','inspect','skill','target','result'):
            basic=self._reader('basic_battle_pixels').read(path,stage=stage,frame_id=frame_id,context=context)
            packet['diagnostics']['basic_reference_pixels']=basic
            for key,value in basic['values'].items():
                if key in pixel['values'] and pixel['values'][key]!=value:
                    pixel['values'][key]=None
                    pixel['evidence'][key]=dict(value=None,reason='independent_pixel_readers_disagree')
                else:
                    pixel['values'][key]=value
                    if key in basic['evidence']:pixel['evidence'][key]=deepcopy(basic['evidence'][key])
        if basic_plan and stage=='result':
            settlement=self._reader('settlement_pixels').read(path,frame_id=frame_id,context=context)
            packet['diagnostics']['settlement_pixels']=settlement
            for key,value in settlement['values'].items():
                if key in pixel['values'] and pixel['values'][key]!=value:
                    pixel['values'][key]=None
                    pixel['evidence'][key]=dict(value=None,reason='independent_pixel_readers_disagree')
                else:
                    pixel['values'][key]=value
                    pixel['evidence'][key]=deepcopy(settlement['evidence'][key])
        if basic_plan and pixel['values'].get('target.window') is True:
            pixel['values']['scene']='target_selection'
            pixel['evidence']['scene']=deepcopy(pixel['evidence']['target.window'])
        if basic_plan and pixel['values'].get('special_option.window') is True:
            # A positively identified foreground dialog occludes the battle page.
            pixel['values']['scene']='special_option_selection'
            pixel['evidence']['scene']=deepcopy(pixel['evidence']['special_option.window'])
        if basic_plan and pixel['values'].get('master.menu') is True:
            pixel['values']['scene']='master_menu'
            pixel['evidence']['scene']=deepcopy(pixel['evidence']['master.menu'])
        if basic_plan and pixel['values'].get('scene')=='target_selection':
            import numpy as np
            with Image.open(BytesIO(raw)) as image:
                target=self._reader('target_faces').analyze_rgb(np.array(image.convert('RGB')),pixel=pixel)
            packet['diagnostics']['native_target_faces']=target
            for key,value in target['values'].items():
                old=pixel['values'].get(key)
                if old is not None and value is not None and old!=value:
                    pixel['values'][key]=None
                    pixel['evidence'][key]=dict(value=None,reason='independent_pixel_readers_disagree')
                elif value is not None:
                    pixel['values'][key]=value;pixel['evidence'][key]=deepcopy(target['evidence'][key])
        if native_cards is not None:
            for key,value in native_cards['values'].items():
                old=pixel['values'].get(key)
                if old is not None and value is not None and old!=value:
                    pixel['values'][key]=None
                    pixel['evidence'][key]=dict(value=None,reason='independent_pixel_readers_disagree')
                elif value is not None:
                    pixel['values'][key]=value
                    pixel['evidence'][key]=deepcopy(native_cards['evidence'][key])
            if native_cards['values'].get('scene')=='battle_cards':
                import numpy as np
                with Image.open(BytesIO(raw)) as image:
                    native_np=self._reader('native_np_cards').analyze_rgb(np.array(image.convert('RGB')),
                        frame_id=frame_id,frame_sha256=hsh,context=context,card_page_visible=True)
                packet['diagnostics']['native_np_cards']=native_np
                for key,value in native_np['values'].items():
                    old=pixel['values'].get(key)
                    if old is not None and value is not None and old!=value:
                        pixel['values'][key]=None
                        pixel['evidence'][key]=dict(value=None,reason='independent_pixel_readers_disagree')
                    elif value is not None:
                        pixel['values'][key]=value;pixel['evidence'][key]=deepcopy(native_np['evidence'][key])
        scene=pixel['values'].get('scene')
        if scene in ('battle_attack_marker','battle_cards'):
            numbers=self._reader('np_digits').analyze(path,frame_id=frame_id,battle_visible=True,scene=scene)
            if numbers['frame_sha256']!=pixel['frame_sha256']:raise ValueError('np_frame_changed')
            pixel['values'].update(numbers['values']);pixel['evidence'].update(numbers['evidence'])
            packet['diagnostics']['np_digits']=numbers
        skill_state=(packet['diagnostics'].get('battle') or {}).get('native_skill_state')
        if skill_state is not None:
            from native_skill_state03 import merge_skill_state
            merge_skill_state(pixel,skill_state)
        if basic_plan and pixel['values'].get('master.menu') is True:
            import numpy as np
            from native_skill_state03 import merge_skill_state
            with Image.open(BytesIO(raw)) as image:
                master_skill=self._reader('battle').native_skills.analyze_master_rgb(np.array(image.convert('RGB')),pixel=pixel)
            packet['diagnostics']['native_master_skill']=master_skill
            merge_skill_state(pixel,master_skill)
        packet['diagnostics']['calibrated_pixel']=pixel
        values,details=calibrated_projection(pixel,packet['fields']['party_slots']['value'],roster,actions)
        packet['diagnostics']['calibrated_join']=details
        from t1_evidence_fields03 import evidence_fields
        packet['diagnostics']['evidence_fields03']=evidence_fields(pixel,roster)
        for name,value in values.items():
            if name=='skills' and packet['fields'][name]['value']:
                value=dict(packet['fields'][name]['value'],**value)
            if name=='controls':
                roles={c['role'] for c in value}
                value=[c for c in packet['fields'][name]['value'] or [] if c['role'] in ('inspect_cards','back_from_cards') and c['role'] not in roles]+value
            put(packet,name,value,'sealed_native_scene_field_glyphs_and_current_identity_join')
        if sha(path)!=hsh:raise ValueError('current_native_pixels_changed')
        check_pins()
        packet['algorithm_ms']=(time.perf_counter()-start)*1000
        return packet

    def _read_original_inspect(self,runtime,frame,operation_id):
        from inspect_card_skill03_v2 import inspect_card_candidates
        pin=next(e['sha256'] for e in self.meta['dependencies'] if e['path']=='dev/fgo_automata/inspect_card_skill03_v2.py')
        op=runtime.bridge.get_operation(operation_id)
        if not op or op['action']['kind']!='inspect_cards':raise ValueError('original_single_inspect_required')
        stage='back' if op['status']=='effect_confirmed' else 'inspect_effect'
        return inspect_card_candidates(runtime,frame,self._reader('battle'),inspect_operation_id=operation_id,
            expected_code_sha256=pin,stage=stage)

    def join_original_continuity(self,runtime,frame,packet,operation_id=None):
        """Only called inside owned adapter after original source admission.

        Original private validators recompute pixels and journal. A supplied
        operation ID is just a lookup key, never a caller identity dictionary.
        """
        navigation=packet['diagnostics'].get('navigation')
        if navigation and packet['stage']=='team':
            entry=getattr(runtime,'entry_session',None)
            if entry is not None:
                from team_navigation03_v2 import selection_continuity
                packet['diagnostics']['support_selection_continuity']=selection_continuity(navigation,entry)
            else:packet['diagnostics']['support_selection_continuity']=dict(status='unknown',
                reason='original_entry_session_and_selected_row_receipt_missing',accepted=False)
        report=packet['diagnostics'].get('battle')
        if report is None:return packet
        party=None;bound_action=None;bound_master=None;bound_card_party=None;joined=None
        try:
            from t1_event_evidence03 import get
            state=runtime._check();roster=state['handoff']['plan']['party']
            pixel=packet['diagnostics'].get('calibrated_pixel') or {}
            scene=get(pixel,'scene') or packet['fields']['scene']['value']
            master_fact=original_entry_master(runtime,state)
            if master_fact is not None:
                bound_master={k:master_fact['value'][k] for k in ('id','level')}
                packet['diagnostics']['original_entry_master']=master_fact
            if scene in ('skill_confirmation','special_option_selection'):
                op=runtime.bridge.get_operation(state['pending_operation']) if state.get('pending_operation') else None
                option_proof=(op or {}).get('option_continuation') or (state.get('battle_continuation_checkpoint') or {}).get('remaining_option')
                if option_proof:op=option_proof['original_operation']
                if (not op or op.get('status')!='dispatched' or op.get('action',{}).get('kind') not in ('skill','sl_skill') or
                        any(op.get('context',{}).get(k)!=state.get(k) or packet['context'].get('identity_generation' if k=='party_generation' else k)!=state.get(k)
                            for k in ('session_id','plan_sha256','quest_attempt_id','wave','turn','party_generation','card_generation'))):
                    raise ValueError('modal_original_pending_skill_context_missing')
                action=deepcopy(op['action']);semantic=action['semantic'];actor=semantic.get('actor_ref')
                step=[s for s in op.get('native_steps',[]) if s.get('role')=='skill']
                if len(step)!=1 or step[0].get('status')!='returned':raise ValueError('modal_original_skill_return_missing')
                slot=semantic.get('observed_front_slot')
                original=(op.get('pre_observation') or {}).get('party_slots',{}).get(actor)
                if slot is None:slot=original
                if ((actor!='master' and (slot not in (1,2,3) or original not in (None,slot))) or
                        step[0].get('binding')!=dict(actor=actor,skill=semantic.get('skill'),slot=slot)):
                    raise ValueError('modal_original_actor_slot_binding_changed')
                semantic['observed_front_slot']=slot;bound_action=action
                packet['diagnostics']['modal_binding']=dict(operation_id=op['operation_id'],
                    skill_frame_id=step[0]['frame_id'],binding=deepcopy(step[0]['binding']),
                    basis='original_returned_skill_control_not_current_party_pixels')
            elif scene=='master_menu' and len(roster)!=3:
                pass  # Current menu controls use the original entry equipment fact.
            elif scene=='battle_cards' and len(roster)==6:
                from card_page_route_candidate import join_six_card_page
                def read_open():
                    return original_card_page_party(runtime,frame,packet)
                read_inspect=None
                if operation_id is not None:
                    op=runtime.bridge.get_operation(operation_id)
                    if not op or op['action']['kind']!='inspect_cards':
                        raise ValueError('original_single_inspect_required')
                    if state.get('cursor')==0 and not state.get('used_actions') and state['wave']==state['turn']==1:
                        def read_inspect(inspect_id):
                            return self._read_original_inspect(runtime,frame,inspect_id)
                bound_card_party,joined=join_six_card_page(operation_id,read_open,read_inspect)
                packet['diagnostics']['original_card_page_party']=bound_card_party
                party=bound_card_party['party_slots']
            elif len(roster)==3:
                stem={'battle_cards':'np_card','target_selection':'target','battle_attack_marker':'ally','master_menu':'ally'}.get(scene)
                if stem is None:raise ValueError('current_three_identity_page_unknown')
                if stem=='ally' and report.get('scene')=='battle_attack_marker':
                    if report.get('frame_id')!=packet['frame']['frame_id'] or report.get('frame_sha256')!=packet['frame']['sha256']:
                        raise ValueError('battle_name_frame_changed')
                    for row in report.get('front_appearances',[]):
                        atlas=row.get('appearance_atlas_id');slot=row.get('front_slot')
                        if atlas is None or slot not in (1,2,3):continue
                        key=f'ally.{slot}.atlas_id';other=get(pixel,key)
                        if other is not None and other!=atlas:raise ValueError('current_front_identity_sources_conflict')
                        pixel['values'][key]=atlas
                        pixel['evidence'][key]=dict(frame_id=packet['frame']['frame_id'],frame_sha256=packet['frame']['sha256'],
                            roi_original_xyxy=row.get('roi_original_xyxy'),method='same_frame_BattleMarker_name',
                            evidence_id=digest([packet['frame']['sha256'],key,atlas,row.get('roi_original_xyxy')]))
                party=observed_members([dict(slot=i,atlas_id=get(pixel,f'{stem}.{i}.atlas_id')) for i in (1,2,3)],roster)
                if party is None and stem=='np_card':
                    bound_card_party=original_card_page_party(runtime,frame,packet)
                    packet['diagnostics']['original_card_page_party']=bound_card_party
                    party=bound_card_party['party_slots']
                if party is None:raise ValueError('current_three_active_identities_missing')
            elif operation_id:
                joined=self._read_original_inspect(runtime,frame,operation_id)
                party=joined['continuity']['party_slots']
            elif state.get('native_v2_observation') and (state['native_v2_observation'].get('operation_id') or
                    state.get('pending_operation')):
                proof=current_action_party(runtime,frame,packet)
                packet['diagnostics']['original_action_party']=proof;party=proof['party_slots']
            else:
                from battle_marker03_v1 import original_team_continuity
                proof=original_team_continuity(runtime,frame,report)
                packet['diagnostics']['original_entry']=proof;party=proof['party_slots']
            if joined is not None:
                packet['diagnostics']['original_inspect']=joined
                put(packet,'cards',[{k:c.get(k) for k in ('slot','owner','color','selectable','entity_id')} for c in joined['cards']],
                    'original_single_inspect_current_faces_02_identity_join')
            if party:put(packet,'party_slots',party,'original_returned_card_open_party_semantic_not_current_three_portraits'
                if bound_card_party else 'original_operation_continuity_and_current_visible_identities')
        except (ValueError,KeyError,OSError) as error:
            packet['reasons']['party_slots']='original_continuity_rejected:'+str(error)
            packet['fields']['party_slots']=dict(status='unknown',value=None,evidence=[],verified_by=None)
        if party or bound_action or bound_master:
            plan=runtime._check()['handoff']['plan']
            actions=plan_actions(plan)
            if party:
                skills=skill_action_fields(report['skill_page'].get('skills',[]),party,actions)
                if skills:put(packet,'skills',skills,'current_physical_CD_joined_to_original_observed_party')
            # Rejoin calibrated pixels AFTER original continuity resolved aliases.
            # Preserve unknown conflicts; never derive an identity from a plan slot.
            from current_t1_native03 import calibrated_projection
            values,details=calibrated_projection(packet['diagnostics'].get('calibrated_pixel',{}),party,plan['party'],actions,
                bound_action=bound_action,bound_master=bound_master,bound_card_party=bound_card_party)
            packet['diagnostics']['calibrated_owned_join']=details
            for name,value in values.items():
                if name=='skills' and packet['fields'][name]['value']:
                    value=dict(packet['fields'][name]['value'],**value)
                if name=='controls':
                    roles={c['role'] for c in value}
                    value=[c for c in packet['fields'][name]['value'] or [] if c['role'] in ('inspect_cards','back_from_cards') and c['role'] not in roles]+value
                # Original inspect binder owns card entities; a separate pixel
                # row may refine states only before binding, never erase its IDs.
                if name=='cards' and operation_id:
                    prior={c['slot']:c for c in packet['fields']['cards']['value'] or []}
                    if any(prior.get(c['slot'],{}).get(k) not in (None,c[k]) for c in value for k in ('owner','color')):
                        raise ValueError('calibrated_card_conflicts_with_original_inspect_identity')
                    if bound_card_party and joined is not None:
                        for row in value:
                            original=prior[row['slot']]
                            for key in ('owner','color','selectable','entity_id'):
                                if original[key] is not None:
                                    if row[key] not in (None,original[key]):
                                        raise ValueError('calibrated_card_conflicts_with_original_inspect_field:'+key)
                                    row[key]=original[key]
                method=('current_ordinal_marks_bound_to_original_returned_NP_selection'
                    if name in ('np_cards','card_selection') and bound_card_party and bound_card_party.get('selected_np') else
                    'original_entry_verified_master_return_same_attempt_not_current_pixels'
                    if name=='mystic_code' and bound_master else 'sealed_pixels_joined_after_original_continuity')
                put(packet,name,value,method)
        join_attack_card_context(runtime,frame,packet)
        return packet
