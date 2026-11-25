"""Local dispatch over the ORIGINAL runtime/entry/cursor. No device factory.

This is a consumer, not another state machine: every phase and pending leaf is
read from the original Store. Missing production fields remain blocking.
"""
from copy import deepcopy
from repeat_entry01 import is_entry,is_repeat_select
import hashlib
import importlib
import json
from pathlib import Path
import uuid
from execution_native import require

APP=Path(__file__).resolve().parent
_SUPPORT_READERS={}
_BATTLE_READERS={}
CARD_SKILL_VERSION='card-skill-consumer01-20261104-1'


def load_initial_inspect_reader():
    pins=json.loads((APP/'inspect_reader01.json').read_bytes())
    require(set(pins)=={'inspect_cards03_v1','inspect_continuity03_v1','card_appearance_join','inspect_card_skill03_v2'},
        'initial_inspect_fixed_modules_required')
    for module,sha in pins.items():
        require(hashlib.sha256((APP/(module+'.py')).read_bytes()).hexdigest()==sha,
            'initial_inspect_fixed_pin_changed:'+module)
    _,reader,battle_pins=load_native_battle_marker()
    return importlib.import_module('inspect_card_skill03_v2').inspect_card_candidates,reader,pins,battle_pins


def read_initial_inspect(runtime,raw,operation_id,*,stage='inspect_effect'):
    """Consume 03 once on this owner frame; unknown availability cannot commit.

    This diagnostic is kept beside the original operation, not as a competing
    card snapshot/entity book. The original trusted v2/effect path remains the
    only route to a committed inspect or an executable Back.
    """
    from execution_pages import digest
    from execution_trial import check
    with runtime.session.mutex:
        runtime.validate_frame(raw);check(runtime)
        state=deepcopy(runtime._check());event=deepcopy(runtime.event)
        op=runtime.bridge.get_operation(operation_id)
        require(stage in ('inspect_effect','back') and runtime.mode=='production' and
            state['cursor']==0 and not state['used_actions'] and op and
            op['action']['kind']=='inspect_cards' and
            op['status']==('returned' if stage=='inspect_effect' else 'effect_confirmed'),
            'initial_inspect_original_operation_required')
        fn,reader,pins,battle_pins=load_initial_inspect_reader()
        result=fn(runtime,raw,reader,inspect_operation_id=operation_id,
            expected_code_sha256=pins['inspect_card_skill03_v2'],stage=stage)
        proof=result.get('continuity') or {}
        require(result.get('pinned') is False and result.get('accepted') is False and
            result.get('production_accepted') is False and result.get('physical_entities_created') is False and
            result.get('device_dispatch') is False and proof.get('inspect_operation_id')==operation_id and
            proof.get('frame_id')==raw['frame_id'] and proof.get('frame_sha256')==raw['sha256'],
            'initial_inspect_candidate_source_or_authority_changed')
        rows=result.get('cards') or []
        require(len(rows)==5 and sorted(c.get('slot',0) for c in rows)==[1,2,3,4,5] and
            all(c.get('selectable') is None and c.get('entity_id') is None for c in rows),
            'initial_inspect_candidate_contract_changed')
        runtime.validate_frame(raw);check(runtime)
        require(state==runtime._check() and event==runtime.event and op==runtime.bridge.get_operation(operation_id),
            'initial_inspect_state_changed')
        receipt=dict(schema='automata-initial-inspect-consumer01-1',status='blocked',stage=stage,
            operation_id=operation_id,frame_id=raw['frame_id'],source_sha256=raw['sha256'],
            blockers=deepcopy(result.get('unknown') or [])+[
                {'field':'current_card_selectability','reason':'03_candidate_only_unknown'},
                {'field':'physical_card_entities','reason':'original_verified_v2_entity_binding_required'}],
            reader_pins=pins,battle_pins=battle_pins,candidate_sha256=digest(result),candidate=result,
            effect_committed=False,game_input=False,clock=runtime.session.clock())
        record(runtime,'initial_inspect_candidates_blocked',receipt=receipt)
        return receipt


def project_current_battle_frame(runtime,raw):
    """No capture/input. Original verified registry only; no candidate promotion.

    03's diagnostic and 06's independent field acceptance remain separate.
    Current 03 native state evidence cannot satisfy the production contract.
    There is deliberately no caller fields/accepted/producer argument.
    """
    from device_session import DeviceError
    from execution_native_v2 import review
    with runtime.session.mutex:
        runtime.validate_frame(raw)
        s=runtime._check();opid=s.get('pending_operation')
        op=runtime.bridge.get_operation(opid) if opid else None
        require(runtime.mode=='production','production_battle_projection_only')
        require((runtime.event or {}).get('kind')!='entry_navigation','battle_event_rebind_required')
        from current_t1_publication01 import publish
        publication=publish(runtime,raw)
        initial=bool(op and op['action']['kind']=='inspect_cards' and op['status']=='returned'
            and s['cursor']==0 and not s['used_actions'])
        three_active=len(s['handoff']['plan']['party'])==3
        diagnostic=read_initial_inspect(runtime,raw,opid) if initial and not three_active else None
        required=['scene','battle_context','party_slots']
        checkpoint=s.get('battle_continuation_checkpoint')
        if checkpoint and checkpoint.get('remaining_option') and s['cursor']==5 and (not op or not op.get('native_steps')):
            required=['scene','controls','special_options']
        if checkpoint and checkpoint.get('remaining_master_close') and s['cursor']==6 and (not op or not op.get('native_steps')):
            required+=['controls','skills','mystic_code']
        if checkpoint and checkpoint.get('remaining_master') and s['cursor']==6 and (not op or not op.get('native_steps')):
            required=['scene','controls','skills','mystic_code']
        if checkpoint and not s.get('battle_continuation_verified') and checkpoint['scene']=='battle_cards':
            required+=['cards','card_selection']
        if initial:required+=['cards','card_selection'] if any(c['card_kind']=='np' for g in s['handoff']['plan']['turns'][s['turn_index']]['groups'] for c in g['attack_sequence']) else ['cards','selected_entities']
        post_tap=bool(op and op['status']=='dispatched' and op['action']['kind'] in ('skill','sl_skill') and
            (op.get('native_route') or [])[len(op.get('native_steps') or []):][:1]==['skill_post_tap'])
        next_role=((op.get('native_route') or [])[len(op.get('native_steps') or []):][:1] if op else [])
        from execution_master_observe import reopening
        master_reopen=bool(op and reopening(op))
        if op and op.get('native_steps') and next_role==['master_menu_close']:
            required+=['skills','controls','mystic_code','previous_step_effect']
        if (op and op['status']=='dispatched' and op['action']['kind'] in ('skill','sl_skill') and op.get('native_steps') and
                (next_role in (['skill_confirm'],['target'],['special_option']) or
                 next_role==['skill'] and op['action']['semantic'].get('actor_ref')=='master')):
            required=['scene','previous_step_effect','controls']
            if next_role==['special_option']:required.append('special_options')
        if (post_tap or master_reopen or op and op['action']['kind'] in ('attack','skill') and op['status']=='returned' and
                s['handoff']['plan']['turns'][s['turn_index']]['result_requirements'].get('require_settlement')):
            required=['scene']  # Positive animation may wait; effect still needs its own fields.
        try:
            # Existing registry/source proof -> entity book -> v2 projection.
            native=runtime.verified_native_frame(raw,operation_id=opid,required_fields=required)
        except DeviceError as exc:
            if str(exc) not in ('native_collector_directory_unbound','trusted_current_v2_fields_unavailable'):raise
            detail=getattr(exc,'detail',None);fields=(detail or {}).get('field_review',{})
            missing=(str(exc)=='trusted_current_v2_fields_unavailable' and required and
                any(fields.get(k,{}).get('status')=='unknown' for k in required) and
                all(fields.get(k,{}).get('status')=='verified' or (fields.get(k,{}).get('status')=='unknown' and
                    fields[k].get('reasons')==['unknown']) for k in required))
            wait=(missing and s['handoff']['plan']['execution_scope'].get('observation_policy',{}).get('mode')=='step_observe' and
                (not op or op.get('status') in ('intent','dispatched','returned')))
            return dict(version=CARD_SKILL_VERSION,status='observation_wait' if wait else 'blocked',reason=str(exc),
                diagnostic=diagnostic,publication=publication,required_fields=required,native_frame=None,missing_fields=detail,
                effect_committed=False,game_input=False)
        if initial and diagnostic is not None:
            candidate=diagnostic['candidate'];proof=candidate['continuity']
            require(proof['context']==op['context'] and proof['party_slots']==native['party_slots'],
                'inspect_candidate_context_conflict')
            rows={r['slot']:r for r in candidate['cards']}
            from execution_pages import current_cards
            current_cards(native)
            require(native.get('selected_entities')==[] and
                all(native['field_evidence'].get(k)==native['frame_id'] for k in required),
                'inspect_current_selection_or_fields_unknown')
            require(all(rows[c['slot']].get('owner')==c['owner'] and
                rows[c['slot']].get('color')==c['color'] for c in native['cards']),
                'inspect_03_identity_or_color_conflict')
            review(runtime.runner,runtime,s,op,native,effect=True)
        runtime.validate_native_source(native)
        return dict(version=CARD_SKILL_VERSION,status='projected',native_frame=native,
            diagnostic=diagnostic,effect_committed=False,game_input=False)


def load_native_battle_marker():
    """The sealed initial-battle reader; no caller-provided producer or fields."""
    pins=json.loads((APP/'battle_marker_reader01.json').read_bytes())
    require(set(pins)=={'module','class','function','code_sha256','assets_path','assets_sha256'} and
        pins['module']=='battle_marker03_v1' and pins['class']=='BattleMarker03' and
        pins['function']=='project_native_battle_marker','battle_marker_fixed_interface_required')
    assets=(APP/pins['assets_path']).resolve()
    require(assets.is_relative_to(APP) and
        hashlib.sha256((APP/'battle_marker03_v1.py').read_bytes()).hexdigest()==pins['code_sha256'] and
        hashlib.sha256(assets.read_bytes()).hexdigest()==pins['assets_sha256'],'battle_marker_fixed_pins_changed')
    module=importlib.import_module(pins['module']);key=pins['code_sha256']+pins['assets_sha256']
    if key not in _BATTLE_READERS:_BATTLE_READERS[key]=module.BattleMarker03()
    return module.project_native_battle_marker,_BATTLE_READERS[key],pins


def project_entry_battle(runtime,raw):
    """Effect-only semantic alias after original enter; never authorize battle input.

    Costume/borrowed support remain the verified entry prestate plus strict
    same-owner single-input continuity, NOT current hidden battle pixels. The
    original entry.verify_start checks them and commits its own new attempt.
    """
    from execution_pages import digest
    from execution_trial import check
    with runtime.session.mutex:
        runtime.validate_frame(raw);check(runtime)
        state=deepcopy(runtime._check());event=deepcopy(runtime.event)
        entry=runtime.entry_session;original_pending=deepcopy(entry.state.get('pending')) if entry else None
        pending=deepcopy(original_pending)
        if entry and pending is None and entry.state.get('phase')=='verify_start':
            from execution_entry_reconcile import completed_enter_proof
            proof=completed_enter_proof(state,entry.state)
            if proof:pending=deepcopy(proof['action'])
        require(runtime.mode=='production' and is_entry(pending) and
            pending['dispatch_state']=='awaiting_effect' and event and event['kind']=='entry_navigation',
            'original_returned_enter_pending_required')
        baseline=(state.get('entry_effect_baselines') or {}).get(pending['action_id'])
        require(baseline and baseline['status']=='pre_dispatch_not_effect' and
            baseline['sha256']==digest(baseline['payload']),'original_entry_prestate_baseline_required')
        project,reader,pins=load_native_battle_marker()
        value=project(runtime,raw,reader,expected_code_sha256=pins['code_sha256'],
            expected_assets_sha256=pins['assets_sha256'],role=None)
        continuity=value.get('party_continuity')
        require(value.get('scene')=='battle_attack_marker','entry_battle_poststate_not_observed')
        require(value.get('pinned') is False and
            value.get('battle_context')=={'wave':1,'turn':1} and continuity,
            'entry_battle_current_marker_or_party_unknown:'+str(value.get('party_unknown_reason')))
        before=baseline['payload']['observation'];action=baseline['payload']['action']
        require(action==continuity['enter_action'] and action['action_id']==pending['action_id'] and
            before['frame_id']==action['frame_id'] and
            before.get('native_evidence_kind')=='supervised_owned' and
            (before['scene']=='support_list' if is_repeat_select(action) else before['scene']=='team_confirmation' and
                before['owned_frame']['sha256']==continuity['source_team_report']['frame_sha256']),'entry_battle_original_prestate_unbound')
        if is_repeat_select(action):
            facts=continuity['repeat_entry'];before=deepcopy(before)
            before.update(party=deepcopy(facts['party']),mystic_code=deepcopy(facts['mystic_code']),
                selected_support=deepcopy(entry.state['last_support']))
        party=before.get('party') or []
        members={m['party_member_id'] for m in state['handoff']['plan']['party']}
        require(len(party)==len(members) and {m['party_member_id']:m['slot'] for m in party}==continuity['party_slots'] and
            {m['party_member_id'] for m in party}==members,'entry_battle_observed_party_changed')
        atlas=({m['slot']:m['svt_id'] for m in continuity['repeat_entry']['party']} if is_repeat_select(action) else
            {r['slot']:r.get('atlas_id') for r in continuity['source_team_report']['slots']})
        require(all(m.get('svt_id') is not None and m['svt_id']==atlas.get(m['slot']) for m in party),
            'entry_battle_original_atlas_identity_changed')
        selected=before.get('selected_support');costume=before.get('mystic_code')
        require(isinstance(selected,dict) and selected.get('candidate_id') and
            selected['candidate_id']==(entry.state.get('last_support') or {}).get('candidate_id') and
            isinstance(costume,dict) and type(costume.get('id')) is int and type(costume.get('level')) is int,
            'entry_battle_borrowed_support_or_costume_unknown')
        value=deepcopy(value)
        # Independent accepted fields only. Entry continuity itself is not a
        # verified battle producer and may legitimately have no such fields.
        from device_session import DeviceError
        from current_t1_publication01 import publish
        publication=publish(runtime,raw,entry=True)
        try:
            battle=runtime.verified_native_frame(raw,required_fields=['scene','battle_context','party_slots','controls'])
        except DeviceError as exc:
            if str(exc) not in ('native_collector_directory_unbound','trusted_current_v2_fields_unavailable'):raise
            battle=None
        if battle is not None:
            latest=runtime._check()
            ignore={'entity_bindings','collector_watermark'}
            require({k:v for k,v in state.items() if k not in ignore}==
                {k:v for k,v in latest.items() if k not in ignore},'entry_battle_projection_state_changed')
            state=deepcopy(latest);value['battle_rebind_projection']=battle
        value['battle_publication_receipt']=publication
        value.update(scene='battle_command',wave=1,turn=1,party=deepcopy(party),
            selected_support=deepcopy(selected),mystic_code=deepcopy(costume),
            quest_identity=before['quest_identity'],quest_identity_source=deepcopy(before.get('quest_identity_source')),
            source='owned_entry_battle_continuity',controls=[],purpose='enter_quest_effect_only',pinned=True,
            entry_effect_basis=dict(baseline_sha256=baseline['sha256'],action_id=action['action_id'],
                source_frame_id=before['frame_id'],current_frame_id=raw['frame_id'],reader_pins=pins,
                hidden_fields_basis=('previous_completed_entry_and_single_repeat_selection_current_front_continuity' if is_repeat_select(action) else
                    'actual_entry_prestate_and_single_enter_current_front_continuity'),
                current_costume_pixels_verified=False,current_rear_pixels_verified=False),
            field_evidence={k:raw['frame_id'] for k in ('scene','battle_context','party_slots')})
        runtime.validate_frame(raw);check(runtime)
        require(state==runtime._check() and event==runtime.event and entry.state.get('pending')==original_pending,
            'entry_battle_state_changed_during_projection')
        runtime._pin_native(value)
        return value


def load_native_support():
    """Fixed 03 native-source adapter; no fallback to a different source."""
    pins=json.loads((APP/'support_native_reader01.json').read_bytes())
    require(set(pins)=={'module','code_sha256','reader_module','reader_code_sha256','assets_path','assets_sha256'},
        'native_support_pin_shape')
    require((pins['module'],pins['reader_module']) in (
        ('support_native_projection03_v1','support_navigation03_v2'),
        ('support_native_projection03_v2','support_fields03_v4'),
        ('support_native_overlap01','support_fields03_v4')),
        'native_support_fixed_modules_required')
    assets=(APP/pins['assets_path']).resolve();require(assets.is_relative_to(APP),'native_support_asset_path_invalid')
    for path,key in ((APP/(pins['module']+'.py'),'code_sha256'),
                     (APP/(pins['reader_module']+'.py'),'reader_code_sha256'),(assets,'assets_sha256')):
        require(hashlib.sha256(path.read_bytes()).hexdigest()==pins[key],'native_support_pin_changed:'+key)
    key=pins['reader_code_sha256']+pins['assets_sha256']
    if key not in _SUPPORT_READERS:
        module=importlib.import_module(pins['reader_module'])
        _SUPPORT_READERS[key]=(module.SupportFields03() if pins['reader_module']=='support_fields03_v4' else module.SupportNavigation03())
    return importlib.import_module(pins['module']).project_native_support,_SUPPORT_READERS[key],pins


def project_support_expired(runtime,raw):
    """Read the specific server rejection before its one dismissal input."""
    from support_expired_pixels03 import SupportExpiredPixels03
    from team_native_projection03_v1 import native_source_evidence
    from native_observation import binding_from_state
    from execution_trial import check
    with runtime.session.mutex:
        png=runtime.validate_frame(raw);state=runtime._check();check(runtime)
        entry=runtime.entry_session;action=entry.state.get('rejected_entry',{}).get('action',{})
        require(entry.state['phase']=='support_expired' and action.get('kind')=='enter_quest' and
            action.get('dispatch_state')=='awaiting_effect','support_expiry_original_rejection_required')
        source=native_source_evidence(runtime.session,raw,png)
        report=SupportExpiredPixels03().analyze(raw['original_path'],frame_id=raw['frame_id'])
        require(report['frame_sha256']==raw['sha256'] and report['scene']=='support_selection_expired',
            'support_expiry_current_error_pixels_required')
        control=report.get('close_control') or {}
        require(control.get('value') is True,'support_expiry_close_control_unknown')
        quest=entry.state['contract']['settings']['quest_identity']
        clock={k:raw['capture_started'][k] for k in ('host_id','boot_id','domain_id','source','unit')}
        clock.update(captured_ms=raw['capture_started']['now_ms'],published_ms=raw['consumer_readable']['now_ms'])
        value=dict(schema_version='automata-native-observation-2',frame_id=raw['frame_id'],owned_frame=deepcopy(raw),
            binding=binding_from_state(state),clock=clock,resolution=raw['resolution'],region='JP',
            scene='support_selection_expired',quest_identity=quest,source_evidence=source,error_report=report,
            source='owned_current_support_expiry_pixels',production_accepted=False,
            controls=[dict(role='dismiss_support_expired',frame_id=raw['frame_id'],enabled=True,
                rect=control['rect'],binding=dict(quest_identity=quest,rejected_action_id=action['action_id']),
                evidence_id=hashlib.sha256(json.dumps([raw['sha256'],control],sort_keys=True).encode()).hexdigest())])
        runtime.validate_frame(raw);check(runtime);runtime._pin_native(value)
        return value


def project_title(runtime,raw):
    """Resume from the title actually reached by the original error dismissal."""
    from title_pixels03 import TitlePixels03
    from team_native_projection03_v1 import native_source_evidence
    from native_observation import binding_from_state
    from execution_trial import check
    with runtime.session.mutex:
        png=runtime.validate_frame(raw);state=runtime._check();check(runtime)
        entry=runtime.entry_session;closed=entry.state.get('support_expiry_closed',{}).get('action',{})
        require(entry.state['phase']=='title' and closed.get('kind')=='dismiss_support_expired',
            'title_original_close_required')
        source=native_source_evidence(runtime.session,raw,png)
        report=TitlePixels03().analyze(raw['original_path'],frame_id=raw['frame_id'])
        require(report['frame_sha256']==raw['sha256'] and report['scene']=='title_screen',
            'current_title_pixels_required')
        control=report.get('touch_control') or {}
        require(control.get('value') is True,'current_title_touch_unknown')
        quest=entry.state['contract']['settings']['quest_identity']
        clock={k:raw['capture_started'][k] for k in ('host_id','boot_id','domain_id','source','unit')}
        clock.update(captured_ms=raw['capture_started']['now_ms'],published_ms=raw['consumer_readable']['now_ms'])
        value=dict(schema_version='automata-native-observation-2',frame_id=raw['frame_id'],owned_frame=deepcopy(raw),
            binding=binding_from_state(state),clock=clock,resolution=raw['resolution'],region='JP',
            scene='title_screen',quest_identity=quest,source_evidence=source,title_report=report,
            source='owned_current_title_pixels',production_accepted=False,
            controls=[dict(role='title_touch',frame_id=raw['frame_id'],enabled=True,rect=control['rect'],
                binding=dict(quest_identity=quest,closed_action_id=closed['action_id']),
                evidence_id=hashlib.sha256(json.dumps([raw['sha256'],control],sort_keys=True).encode()).hexdigest())])
        runtime.validate_frame(raw);check(runtime);runtime._pin_native(value)
        return value


def project_support_refresh(runtime,raw):
    from support_refresh_pixels03 import SupportRefreshPixels03
    from team_native_projection03_v1 import native_source_evidence
    from native_observation import binding_from_state
    from execution_trial import check
    with runtime.session.mutex:
        png=runtime.validate_frame(raw);state=runtime._check();check(runtime)
        entry=runtime.entry_session
        action=entry.state.get('pending') or entry.state.get('refresh_opened',{}).get('action',{})
        require(action.get('kind')=='refresh_support' and action.get('dispatch_state')=='awaiting_effect',
            'support_refresh_original_open_required')
        source=native_source_evidence(runtime.session,raw,png)
        report=SupportRefreshPixels03().analyze(raw['original_path'],frame_id=raw['frame_id'])
        require(report['frame_sha256']==raw['sha256'] and report['scene']=='support_refresh_confirmation',
            'current_support_refresh_modal_required')
        control=report.get('confirm_control') or {}
        require(control.get('value') is True,'support_refresh_confirm_control_unknown')
        quest=entry.state['contract']['settings']['quest_identity']
        clock={k:raw['capture_started'][k] for k in ('host_id','boot_id','domain_id','source','unit')}
        clock.update(captured_ms=raw['capture_started']['now_ms'],published_ms=raw['consumer_readable']['now_ms'])
        value=dict(schema_version='automata-native-observation-2',frame_id=raw['frame_id'],owned_frame=deepcopy(raw),
            binding=binding_from_state(state),clock=clock,resolution=raw['resolution'],region='JP',
            scene='support_refresh_confirmation',quest_identity=quest,source_evidence=source,refresh_report=report,
            source='owned_current_support_refresh_pixels',production_accepted=False,
            controls=[dict(role='confirm_support_refresh',frame_id=raw['frame_id'],enabled=True,rect=control['rect'],
                binding=dict(quest_identity=quest,refresh_action_id=action['action_id'],
                    list_generation=action['target']['list_generation']),
                evidence_id=hashlib.sha256(json.dumps([raw['sha256'],control],sort_keys=True).encode()).hexdigest())])
        runtime.validate_frame(raw);check(runtime);runtime._pin_native(value)
        return value


def project_support(runtime,raw,encoding,legacy_pins):
    # Same owner/frame -> candidate monitor. The accepted entry adapter remains
    # separate; candidate fields never overwrite its pinned native projection.
    from current_t1_publication01 import publish
    from current_t1_publication01 import route
    entry=getattr(runtime,'entry_session',None)
    if entry and entry.state.get('phase')=='support_expired':
        return project_support_expired(runtime,raw)
    if entry and entry.state.get('phase')=='title':
        return project_title(runtime,raw)
    pending=entry.state.get('pending') if entry else None
    if entry and ((pending or {}).get('kind')=='refresh_support' or
            entry.state.get('phase')=='support_refresh_confirmation' and not pending):
        return project_support_refresh(runtime,raw)
    stage,_=route(runtime,runtime._check(),entry=True)
    pending=entry.state.get('pending') if entry else None
    if stage=='team' and not (pending and pending['kind']=='team_return_master_equipment'):
        if entry and entry.state['phase']=='team' and not pending and not entry.state.get('observed_mystic_code'):
            from owned_team_loop import preparation_projection,reader
            vision,pins=reader()
            return preparation_projection(runtime,raw,vision,pins,'team_open_master_equipment')
        return project_current_team(runtime,raw)
    publication=publish(runtime,raw,entry=True)
    if stage=='master_detail' and entry.state.get('confirmed_current_team'):
        # Lack of a close control can be a transition. A known detail page
        # with mismatched or unknown equipped gear must stop before any return.
        from execution_entry import require_stage_master_detail
        from device_session import DeviceError
        native=runtime.verified_native_frame(raw,required_fields=['scene'])
        if native.get('scene')=='team_master_equipment_details':
            require_stage_master_detail(runtime._state()['handoff']['plan'],native)
            if native.get('field_evidence',{}).get('controls')==native['frame_id']:
                return native
            raise DeviceError('trusted_current_v2_fields_unavailable',dict(field_review=publication['field_review'],
                required_fields=['scene','mystic_code','controls']))
    if stage=='master_detail' or stage=='team' and pending and pending['kind']=='team_return_master_equipment':
        # Same accepted monitor/entity path. Support controls cannot close a MC page.
        return runtime.verified_native_frame(raw,required_fields=['scene','mystic_code']+
            (['controls'] if stage=='master_detail' else []))
    if encoding=='mumu_native_rgba_v1':
        project,reader,pins=load_native_support()
        value=project(runtime,raw,reader,expected_code_sha256=pins['code_sha256'],expected_assets_sha256=pins['assets_sha256'])
        if runtime._check()['handoff']['plan']['plan_id']=='bbc-basic-np-np-q-20261105':
            # Original fixed reread -> registered fields -> original binder.
            # The row's opaque identity is scoped to THIS publication. The
            # native geometry remains the same independently checked pixels.
            verified=runtime.verified_native_frame(raw,required_fields=['scene','support_list','support_tracks'] if value['list_generation'] else ['scene'])
            if not value['list_generation']:
                require(not value['support_rows'],'basic_support_rows_require_generation')
                runtime._pin_native(value)
                return value
            listing=verified.get('support_list')
            require(listing and listing['list_generation']==value['list_generation'],'basic_support_binding_unavailable')
            rows={r['row_id']:r for r in listing['rows']}
            for row in value['support_rows']:
                bound=rows.get(row['row_id'])
                require(bound and all(row['values'].get(k)==v for k,v in bound['values'].items()) and bound['selectable']==row['selectable'],
                    'basic_support_bound_pixels_changed')
                row['values']=deepcopy(bound['values'])
                row['field_evidence_ids']=deepcopy(bound['field_evidence_ids'])
                row['candidate_id']=bound['candidate_id']
            for control in value['controls']:
                if control['role']=='select_support':
                    control['binding']['candidate_id']=rows[control['binding']['row_id']]['candidate_id']
            value['verified_field_evidence_ids']=verified['verified_field_evidence_ids']
            value['support_binding_source']='original_monitor_entity_binding'
            runtime._pin_native(value)
        return value
    require(encoding in ('adb_raw_rgba_v1','adb_raw_gzip_v1','adb_png'),'support_capture_representation_unsupported')
    from support_navigation03 import project_owned_support
    return project_owned_support(runtime,raw,expected_code_sha256=legacy_pins['code_sha256'],
        expected_assets_sha256=legacy_pins['assets_sha256'])


def continued_team_continuity(runtime,report,raw):
    """The separately reviewed selection retained by a formal continuation."""
    from execution_entry_reconcile import DEVICE_KEYS
    from execution_timing import CLOCK
    state=runtime._state();entry=runtime.entry_session.state
    checkpoint=state.get('continuation_checkpoint') or {}
    base=checkpoint.get('verified_checkpoint',{}).get('entry_state') or {}
    unknown=dict(status='unknown',selected_support=None,accepted=False,current_clock=None)
    if (not state.get('continuation_parent') or
            any(base.get(k)!=entry.get(k) for k in ('context','contract','last_support','completed_selection_effects'))):
        return dict(unknown,reason='verified_selection_continuation_changed')
    chosen=entry.get('last_support') or {}
    records=[v for v in entry.get('completed_selection_effects',{}).values()
        if v.get('selection_proof') and v['action']['context']==entry['context'] and
        v['action']['target'].get('row_id')==chosen.get('row_id')]
    if len(records)!=1:return dict(unknown,reason='committed_selection_pixel_proof_missing')
    receipt=records[0];proof=receipt['selection_proof'];prior=proof['report']
    support=prior.get('selected_support') or {};link=prior.get('selection_link') or {}
    rows=[r for r in report['slots'] if r['support'] is True]
    if (link.get('result')!='match' or link.get('candidate_id')!=chosen.get('candidate_id') or
            link.get('action_id')!=receipt['action']['action_id'] or
            support.get('is_support') is not True or len(rows)!=1 or
            rows[0]['slot']!=support.get('slot') or rows[0]['atlas_id']!=support.get('servant_id') or
            rows[0]['atlas_id']!=chosen.get('values',{}).get('servant_id')):
        return dict(unknown,reason='current_SUPPORT_does_not_match_committed_selection')
    original=proof['frame']
    if (any(raw['binding'][k]!=original['binding'][k] for k in DEVICE_KEYS) or
            any(raw['capture_started'][k]!=original['capture_started'][k] for k in CLOCK) or
            raw['capture_started']['now_ms']<=original['capture_started']['now_ms']):
        return dict(unknown,reason='committed_selection_device_or_clock_changed')
    values=dict(servant_id=rows[0]['atlas_id'],class_name=rows[0].get('class_name'))
    selected=dict(candidate_id=chosen['candidate_id'],row_id=chosen['row_id'],selectable=True,
        values=values,id_namespaces=dict(servant_id='atlas_svt_id'),
        field_evidence_ids={k:report['frame_sha256'] for k,v in values.items() if v is not None})
    return dict(status='candidate',selected_support=selected,team_slot=rows[0]['slot'],
        action_id=receipt['action']['action_id'],verified_selection_frame_id=original['frame_id'],
        current_team_frame_id=raw['frame_id'],current_team_sha256=report['frame_sha256'],
        reason='current_SUPPORT_matches_formally_committed_selection',accepted=False,current_clock=None,
        policy_at_selection=dict(row=deepcopy(chosen),source_frame_id=receipt['action']['frame_id'],
            select_action_id=receipt['action']['action_id'],review_sha256=receipt['review_sha256'],
            semantics='committed_selected_row_requirements_not_current_Team_NP_CE_skill_pixels'))


def current_team_continuity(runtime,report,raw):
    """Join current SUPPORT pixels to the original, already observed selection."""
    if getattr(runtime,'_s1_handoff',None) is not None:
        from alice_s1_team_handoff import active_target_proof,current_link
        require(active_target_proof(runtime),'independent_team_target_binding_changed')
        return current_link(runtime,raw,report)
    from execution_entry import current_selection_proof
    from team_navigation03_v2 import selection_continuity
    entry=runtime.entry_session
    if (entry.state.get('pending') or {}).get('kind')=='select_support':
        return selection_continuity(report,entry)
    unknown=dict(status='unknown',selected_support=None,accepted=False,current_clock=None)
    proof=current_selection_proof(runtime)
    inherited=proof is None
    if inherited:
        reviewed=continued_team_continuity(runtime,report,raw)
        if reviewed.get('reason')!='committed_selection_pixel_proof_missing':return reviewed
        state=runtime._state();cp=state.get('continuation_checkpoint') or {}
        proof=state.get('entry_selected_team') or {}
        if (cp.get('outcome')!='team_preparation_verified' or
                (cp.get('original_pending') or {}).get('kind')!='team_return_master_equipment' or
                proof.get('task_binding')!=runtime.task_binding or cp.get('task_binding')!=runtime.task_binding or
                proof.get('entry_context')!=entry.state['context'] or proof.get('contract')!=entry.state['contract']):
            return reviewed
        chosen=entry.state.get('last_support') or {}
        audited=(proof['native_observation'].get('selection_continuity') or {}).get('policy_at_selection') or {}
        row=audited.get('row') or {}
        if (not row.get('candidate_id') or audited.get('select_action_id')!=proof['action']['action_id'] or
                any(chosen.get(k)!=v for k,v in row.items())):return reviewed
    original=proof['native_observation'];link=original.get('selection_continuity') or {}
    selected=link.get('selected_support');rows=[r for r in report['slots'] if r['support'] is True]
    if (link.get('status')!='candidate' or not selected or link.get('action_id')!=proof['action']['action_id'] or
            report.get('version')!=(original.get('team_report') or {}).get('version')):
        return dict(unknown,reason='original_selection_pixel_proof_missing')
    from execution_entry_reconcile import DEVICE_KEYS
    from execution_timing import CLOCK
    prior=original['owned_frame']
    if ((not inherited and raw['binding']!=prior['binding']) or
            any(raw['binding'][k]!=prior['binding'][k] for k in DEVICE_KEYS) or
            any(raw['capture_started'][k]!=prior['capture_started'][k] for k in CLOCK) or
            raw['capture_started']['now_ms']<=original['owned_frame']['capture_started']['now_ms']):
        return dict(unknown,reason='selected_team_owner_lineage_changed')
    if (len(rows)!=1 or rows[0]['slot']!=link['team_slot'] or
            rows[0]['atlas_id']!=selected['values'].get('servant_id')):
        return dict(unknown,reason='current_unique_SUPPORT_identity_or_slot_changed')
    selected=deepcopy(selected)
    selected['values']=dict(servant_id=rows[0]['atlas_id'],class_name=rows[0].get('class_name'))
    selected['field_evidence_ids']={k:report['frame_sha256'] for k,v in selected['values'].items() if v is not None}
    return dict(deepcopy(link),selected_support=selected,
        reason='current_SUPPORT_matches_checkpoint_selection' if inherited else 'current_SUPPORT_matches_same_owner_verified_selection',
        verified_selection_frame_id=original['frame_id'],current_team_frame_id=raw['frame_id'],
        current_team_sha256=report['frame_sha256'],current_clock=None)


def project_current_team(runtime,raw):
    """Original Team reader/receipt join on the same current owner frame."""
    from execution_entry_reconcile import load_reader
    from team_navigation03_v2 import bind_observed_party
    from team_native_projection03_v1 import native_source_evidence
    from native_observation import binding_from_state
    from execution_trial import check
    with runtime.session.mutex:
        png=runtime.validate_frame(raw);state=runtime._check();check(runtime)
        reader,pins=load_reader('select_support');entry=runtime.entry_session
        source=native_source_evidence(runtime.session,raw,png)
        report=reader.analyze(raw['original_path'])
        require(report['frame_sha256']==raw['sha256'] and report['scene']=='team_confirmation','current_team_pixels_unknown')
        party=bind_observed_party(report,state['handoff']['plan']);link=current_team_continuity(runtime,report,raw)
        controls=[];start=report.get('start_control') or {};selected=deepcopy(link.get('selected_support'))
        selected_policy=link.get('policy_at_selection')
        if selected is not None and selected_policy is not None:
            # This is the borrowed candidate record, NOT a visual assertion
            # that the Team screen shows CE, NP or skills. The original receipt
            # and same-row binder audit connect those preselection facts to the
            # unique current SUPPORT portrait. Keep the two sources explicit.
            prior=selected_policy['row']
            require(prior['candidate_id']==selected['candidate_id'],'borrowed_policy_candidate_changed')
            current={k:v for k,v in selected['values'].items() if v is not None}
            selected['values']={**deepcopy(prior['values']),**current}
            selected['id_namespaces']={**deepcopy(prior['id_namespaces']),**selected['id_namespaces']}
            selected['field_evidence_ids']={**deepcopy(prior['field_evidence_ids']),
                **{k:v for k,v in selected['field_evidence_ids'].items() if k in current}}
            selected['policy_at_selection']=deepcopy(selected_policy)
        if start.get('value') is True and selected is not None:
            x,y,w,h=start['box'];scale=raw['resolution'][0]/1280
            controls.append(dict(role='enter_quest',frame_id=raw['frame_id'],enabled=True,
                rect=[round(v*scale) for v in (x,y,x+w,y+h)],
                evidence_id=hashlib.sha256(json.dumps([raw['sha256'],start],sort_keys=True).encode()).hexdigest(),
                binding=dict(quest_identity=entry.state['contract']['settings']['quest_identity'],candidate_id=selected['candidate_id'])))
        clock={k:raw['capture_started'][k] for k in ('host_id','boot_id','domain_id','source','unit')}
        clock.update(captured_ms=raw['capture_started']['now_ms'],published_ms=raw['consumer_readable']['now_ms'])
        value=dict(schema_version='automata-native-observation-2',frame_id=raw['frame_id'],owned_frame=deepcopy(raw),
            binding=binding_from_state(state),clock=clock,resolution=raw['resolution'],region='JP',scene='team_confirmation',
            quest_identity=None,party=party['party'],party_conflicts=party['conflicts'],selected_support=selected,
            mystic_code=deepcopy(entry.state.get('observed_mystic_code')),ap_current=None,ap_cost=None,
            controls=controls,team_report=report,selection_continuity=link,
            source_evidence=source,reader_pins=pins,production_accepted=False)
        if value['mystic_code'] is not None:
            value['mystic_code_basis']=dict(kind='original_entry_verified_master_return',
                current_pixels=False,entry_context=deepcopy(entry.state['context']))
        # Controls / equipment still require their own current pixels. A Team
        # page alone is sufficient to review the borrowed row, not enter quest.
        runtime.validate_frame(raw);check(runtime)
        require(state==runtime._check(),'current_team_context_changed')
        runtime._pin_native(value)
        return value


def capture_support(runtime,request_id):
    """Same original capture; fixed pure 03 pixels overlap its full postguard."""
    from execution_entry import vision_generation
    from support_debug_scope import effective
    _,reader,pins=load_native_support()
    require(pins['module']=='support_native_overlap01','support_overlap_adapter_required')
    state=runtime._check();generation=vision_generation(runtime);policy=effective(runtime)
    plan=deepcopy(state['handoff']['plan']);plan_sha256=state['plan_sha256']
    def pixels(path,frame_id):
        report=reader.analyze(path,plan,list_generation=generation,support_snapshot=policy)
        return dict(reader_pins=deepcopy(pins),role='support_list',pixels=dict(report=report,
            list_generation=generation,policy_sha256=policy['sha256'],plan_sha256=plan_sha256))
    from support_native_overlap01 import verify_unpublished_source
    pixels.source_probe=lambda frame:verify_unpublished_source(runtime.session,frame)
    return runtime.capture(request_id,_local_pixels=pixels)


def warm_support_reader(runtime):
    """One pinned historical read, discarded before any current capture.

    No candidate/entity/control from this read is retained or runtime-pinned.
    The original source is optional deployment material, never a current frame.
    """
    import cv2
    from PIL import Image
    from support_debug_scope import effective
    _,reader,pins=load_native_support()
    original_threads=cv2.getNumThreads();cv2.setNumThreads(1)
    source=reader.native_meta['entries']['tiamat_name'];path=Path(source['source'])
    began=runtime.session.clock()
    if not path.is_file():
        runtime._journal('support_reader_warmup_skipped',reason='historical_source_not_deployed',
            opencv_threads=1,current_frame=False);return
    require(hashlib.sha256(path.read_bytes()).hexdigest()==source['source_sha256'],'support_warmup_source_changed')
    report=reader.analyze(str(path),runtime._state()['handoff']['plan'],list_generation=None,support_snapshot=effective(runtime))
    require(report.get('captured_ms') is None and all(r.get('candidate_id') is None and r.get('selectable') is None
        for r in report.get('support_rows',[])),'support_warmup_must_be_unbound')
    with Image.open(path) as im:hashlib.sha256(im.convert('RGB').tobytes()).digest()
    runtime._journal('support_reader_warmed',started=began,completed=runtime.session.clock(),
        source_sha256=source['source_sha256'],reader_pins=pins,opencv_threads=1,previous_opencv_threads=original_threads,
        current_frame=False,visual_evidence_published=False,report_discarded=True)


def load_reader_pins():
    pins=json.loads((APP/'owned_reader01.json').read_text(encoding='utf8'))
    require(set(pins)=={'schema','code_sha256','assets_sha256'} and pins['schema']=='automata-owned-reader-pins-1',
        'local_reader_pins_required')
    for path,key in [(APP/'support_navigation03.py','code_sha256'),
                     (APP/'recognition/support_navigation03/manifest.json','assets_sha256')]:
        require(hashlib.sha256(path.read_bytes()).hexdigest()==pins[key],'local_reader_pin_changed:'+key)
    return pins


def record(runtime, name, **fields):
    with runtime.bridge.store.transaction() as db:
        state=runtime.bridge.store.state(db)
        state['local_execution_receipt']=dict(event=name,clock=runtime.session.clock(),**deepcopy(fields))
        runtime.bridge.store.save(db,state)
        runtime.bridge.store.event(db,name,**fields)


def setup(runtime, grants):
    if runtime._state().get('battle_continuation_checkpoint'):
        from execution_battle_continue import bind_context
        runtime.authorize_trial(grants['trial'])
        bind_context(runtime)
        return
    if grants.get('support_policy') is not None:
        from execution_entry import bind_run_support_policy
        bind_run_support_policy(runtime,grants['support_policy'])
    elif grants['trial']['leaf_limits'].get('select_support'):
        raise ValueError('support_policy_choice_required_before_borrow')
    runtime.declare_entry(grants['entry'])
    trial=deepcopy(grants['trial'])
    if grants.get('normal_entry_authorization') is not None:
        trial['normal_entry_authorization']=deepcopy(grants['normal_entry_authorization'])
    runtime.authorize_trial(trial)
    if grants.get('lifecycle') and any(grants['lifecycle']['limits'].values()):runtime.authorize_t1_recovery(grants['lifecycle'])
    state=runtime._state()
    entry=getattr(runtime,'entry_session',None)
    scene='entry_start_pending' if entry and entry.state.get('phase')=='verify_start' else grants['trial']['initial_scene']
    runtime.bind_event(dict(event_id='entry-'+uuid.uuid4().hex,kind='entry_navigation',
        action_refs=[],turn_id=None,entities={},scene=scene,
        layout_id='alice-t1-jp-16x9-v1',identity_generation=state['party_generation'],
        party_generation=state['party_generation'],card_generation=state['card_generation'],
        collector_generation=runtime.generation))


def capture_context_reason(runtime):
    """Use an already bound context; never invent entities after invalidation.

    The original owner binds observed entities through bind_event and installs
    the current trial through authorize_trial. A missing producer/context is a
    pause, not permission to carry navigation IDs into a new battle attempt.
    """
    s=runtime._check();event=runtime.event
    recovery=s.get('t1_recovery') or {}
    rebound=recovery.get('event_rebind') or {}
    if s['phase']!='succeeded' and recovery.get('commit') and (rebound.get('status')!='bound' or rebound.get('event')!=event):
        return 'recovery_event_rebind_uncertain_reconcile_only'
    if s.get('recovery_post_enter06'):return 'reentry_scope_ended_reconcile_new_authority'
    if (s.get('t1_recovery') or {}).get('failure') and not s['t1_recovery'].get('commit') and s['phase']=='recovering':
        from owned_t1_recovery_loop import before_capture
        return before_capture(runtime)
    if s['phase']=='succeeded' and event is None:
        result=runtime.rebind_after_success()
        if result['status']!='rebound':return result['reason']
        s=runtime._check();event=runtime.event
    if s['phase']=='succeeded' and s.get('success_observation_rebound',{}).get('event')!=event:
        return 'success_observation_rebind_uncertain_requires_reconciliation'
    if s['phase'] in ('paused','stopped','uncertain'):return s.get('reason') or s['phase']
    if event and event.get('event_id','').startswith('swap-effect-') and (
            s.get('swap_event_rebound',{}).get('event')!=event):
        return 'swap_event_rebind_reply_uncertain_requires_reconciliation'
    if event is None and s.get('native_v2_observation'):
        rebound=runtime.rebind_after_swap()
        if rebound['status']=='rebound':s=runtime._check();event=runtime.event
    if not event or (s.get('battle_entry_handoff') and not s.get('battle_continuation_checkpoint') and
                    s['phase']=='awaiting_observation' and not s.get('battle_entry_rebound')):
        result=runtime.rebind_after_entry()
        if result['status']!='rebound':return result['reason']
        s=runtime._check();event=runtime.event
    if any(event.get(k)!=s[v] for k,v in (
            ('identity_generation','party_generation'),('party_generation','party_generation'),
            ('card_generation','card_generation'))) or event.get('collector_generation')!=runtime.generation:
        return 'current_event_generation_rebind_required_before_capture'
    if getattr(runtime,'entry_session',None) is None:
        first_team=(event.get('scene')=='team_confirmation' and getattr(runtime,'_s1_handoff',None) is not None)
        if event.get('kind')=='entry_navigation' and (event.get('scene') in ('support_list','battle_result') or first_team):
            declaration=s.get('player_entry_declaration',{}).get('declaration',{})
            if declaration.get('task_binding')!=runtime.task_binding or declaration.get('entry_mode')!='player_selected_initial':
                return 'initial_support_declaration_required_before_capture'
            from execution_trial import check
            check(runtime)
            return None  # Intent permits the FIRST observation, not a borrowed row.
        if event.get('kind')=='entry_navigation' or event.get('turn_id')!=s['turn_id'] or not event.get('entities'):
            return 'battle_event_rebind_required_before_capture'
        if (runtime.mode!='offline' or s.get('entry_trial_envelope06')) and s['phase']!='succeeded':
            if not s.get('collector_binding') or not runtime.bridge.monitor_directory:
                return 'battle_native_producer_binding_required_before_capture'
            if not s.get('supervised_trial') or (s.get('entry_trial_transfer06') or {}).get('status')=='uncertain':
                from task_service import TaskService
                service=TaskService(runtime.bridge.store.directory.parent.parent)
                request_id='entry-trial:'+s['quest_attempt_id']
                receipt=(service.inspect_entry_trial_transfer(s['task_id'],request_id,runtime)
                    if s.get('entry_trial_transfer06') else service.transfer_entry_trial(s['task_id'],request_id,runtime))
                if receipt['status']!='installed':return 'battle_trial_transfer_uncertain_reconcile_only'
            from execution_trial import check
            check(runtime)  # No trial inheritance or budget reset after entry.
    return None


def next_native_purpose(runtime,s,native):
    """Schedule existing card-gate operations from their original receipts."""
    from execution_plan import _turn
    from execution_native_v2 import planning_view,initial_card_gate_fact,retry_skill_gate
    from execution_pages import current_cards
    if (s.get('battle_continuation_checkpoint') or {}).get('remaining_attack') and s['cursor']==8:
        return 'resume_attack'
    if (s.get('battle_continuation_checkpoint') or {}).get('remaining_target') and s['cursor']==2:
        require(native.get('scene')=='target_selection','target_continuation_current_page_required')
        return 'resume_target'
    if (s.get('battle_continuation_checkpoint') or {}).get('remaining_option') and s['cursor']==5:
        require(native.get('scene')=='special_option_selection','option_continuation_current_page_required')
        return 'resume_option'
    if (s.get('battle_continuation_checkpoint') or {}).get('remaining_master_close') and s['cursor']==6:
        require(native.get('scene')=='master_menu','master_close_continuation_current_page_required')
        return 'resume_master_close'
    if (s.get('battle_continuation_checkpoint') or {}).get('remaining_master') and s['cursor']==6:
        require(native.get('scene')=='master_menu','master_continuation_current_page_required')
        return 'resume_master'
    regular=s['cursor']<len(_turn(s)['regular_actions'])
    sl_gate=retry_skill_gate(runtime.bridge,s) if not regular else None
    if sl_gate and native.get('scene')=='battle_attack_marker':return 'next'
    context={k:s[k] for k in ('session_id','plan_sha256','quest_attempt_id','wave','turn','turn_index')}
    gate=s.get('native_v2_initial_card_gate') or {}
    fact=initial_card_gate_fact(runtime.bridge,s) if regular else None
    if regular and fact:
        require(fact['status']=='available','v2_initial_card_gate_not_available')
        if native.get('scene')=='battle_attack_marker':return 'next'
    if regular and not gate.get('inspection_operation_id') and gate.get('context')==context and gate.get('frame_id'):
        return 'next'  # Existing legacy runtime fact; no saved-plan migration.
    snapshot=s.get('native_v2_snapshot')
    if native.get('scene')=='battle_cards':
        if snapshot is None and (s.get('t1_recovery') or {}).get('commit'):
            # The original request validates the committed recovery hand and
            # current entities. Back is followed by a new inspect operation.
            return 'back_from_cards'
        # Never Back out of an attack or an unreviewed/manual card page. The
        # pending-operation branch runs before this function. Only the exact
        # original inspect effect receipt permits the card-gate Back operation.
        inspected=(snapshot or {}).get('frame') or {}
        op=runtime.bridge.get_operation(inspected.get('operation_id')) if inspected.get('operation_id') else None
        require(op is not None and op['action']['kind']=='inspect_cards' and op['status']=='effect_confirmed' and
                op.get('native_v2_commit',{}).get('receipt',{}).get('frame_id')==inspected.get('frame_id'),
                'card_gate_committed_inspection_required')
        current_cards(native)
        require(not native.get('selected_entities'),'card_gate_selected_hand_requires_reconciliation')
        if not regular and (s.get('retry') or {}).get('phase','attack')=='attack':
            from execution_pages import digest
            require(snapshot['used_actions_sha256']==digest(s['used_actions']) and
                all(snapshot[k]==s[k] for k in ('party_generation','card_generation','quest_attempt_id')) and
                native['party_slots']==inspected['party_slots'],'direct_attack_inspection_context_changed')
            return 'next'  # Current full hand -> original group policy; no Back/re-open cycle.
        if fact or sl_gate:
            # Only compare the original inspected hand against a fresh visible
            # hand. This is not using stale cards to select an attack.
            require(native['party_slots']==inspected['party_slots'],'v2_card_identity_changed')
            from execution_battle_continue import current_inspected_cards
            current_inspected_cards(runtime,s,native,inspected)
        else:planning_view(runtime,s,native)
        return 'back_from_cards'
    require(native.get('scene')=='battle_attack_marker','card_gate_marker_required')
    if snapshot is None:return 'inspect_cards'
    planning_view(runtime,s,native)  # Stale/changed snapshots pause; no retry loop.
    return 'next'


def consume_native(runtime, native):
    """One existing semantic step; never infer success from a command return."""
    s=runtime._check()
    if s.get('battle_continuation_checkpoint') and not s.get('battle_continuation_verified'):
        from execution_battle_continue import activate
        activate(runtime,native);s=runtime._check()
    if s['phase']=='succeeded':
        if s['handoff']['plan']['turns'][s['turn_index']]['result_requirements'].get('require_settlement'):
            return dict(status='settlement_observed_stop',game_input=False)
        runtime.validate_native_source(native)
        # No request_native/entry/lifecycle path after T1 success.
        context=native.get('battle_context') or {}
        require(native.get('field_evidence',{}).get('battle_context')==native['frame_id'],
            'T2_current_context_evidence_required')
        require(context.get('wave')==1 and context.get('turn') in (1,2),'T2_context_unknown_or_skipped')
        result=dict(status='T2_observed_stop' if context['turn']==2 else 'awaiting_natural_T2',
            frame_id=native['frame_id'],game_input=False,T2_card_requirement=None)
        if context['turn']==2:result['front_observation']=runtime.observe_success_front(native)
        record(runtime,'after_T1_observation',result=result);return result
    require(s['phase'] not in ('stopped','paused','uncertain'),'local_task_not_actionable')
    entry=getattr(runtime,'entry_session',None)
    from apple_refill01 import LEAVES as APPLE_LEAVES,consume as consume_apple
    if native.get('scene') in ('ap_refill','ap_refill_confirm') or (entry and (entry.state.get('pending') or {}).get('kind') in APPLE_LEAVES):
        return consume_apple(runtime,native)
    from settlement_navigation01 import LEAVES as RESULT_LEAVES,consume as consume_result
    if (native.get('scene')=='battle_result' and (entry is not None or
            (runtime.event or {}).get('kind')=='entry_navigation')) or (entry and (entry.state.get('pending') or {}).get('kind') in RESULT_LEAVES):
        return consume_result(runtime,native)
    if entry is not None:
        if (entry.state['phase']=='team' and not entry.state.get('pending') and
                not entry.state.get('observed_mystic_code') and native.get('scene')=='team_confirmation'):
            ticket=runtime.prepare_team(native,'team_open_master_equipment')['action']
            return dict(stage='master_open',result=runtime.dispatch_entry(ticket['action_id']))
        if entry.state['phase']=='team_preparation' and not entry.state.get('pending') and native.get('scene')=='team_master_equipment_details':
            ticket=runtime.prepare_team(native,'team_return_master_equipment')['action']
            return dict(stage='master_return',result=runtime.dispatch_entry(ticket['action_id']))
        if entry.state.get('local_search_requires_poststate') and entry.state.get('pending'):
            # A returned scroll only needs a newly bound current Support page
            # to continue searching. The original observe checks freshness and
            # generation; this never claims movement or refresh success.
            pending=entry.state['pending']
            require(pending['kind'] in ('support_scroll','refresh_support','confirm_support_refresh') and pending['dispatch_state']=='awaiting_effect',
                'search_confirmation_or_new_list_effect_unverified')
        if entry.state['phase']=='support' and not entry.state['pending'] and native.get('scene')=='support_list':
            from execution_entry import search
            from support_policy import match_support
            # Routing hint only. BOTH original search/observe validate and bind
            # this source before inspecting freshness or making a ticket. Avoid
            # a redundant navigation projection (and a second full raw hash).
            candidate=any(row.get('selectable') is True and
                match_support(entry.state['contract']['support_snapshot'],row)['status']=='match'
                for row in native.get('support_rows',[]))
            if not candidate:
                trial=s.get('supervised_trial',{});leaves=trial.get('authorization',{}).get('leaf_limits',{});used=trial.get('leaves',{})
                preferred='refresh_support' if leaves.get('refresh_support',0)>used.get('refresh_support',0) and leaves.get('support_scroll',0)<=used.get('support_scroll',0) else None
                result=search(runtime,native,preferred_role=preferred)
                if result.get('status')=='blocked':return dict(result,stage='entry_search')
                return dict(stage='entry_search',result=runtime.dispatch_entry(result['action']['action_id']))
        result=runtime.observe_entry(native)
        ticket=result.get('action')
        if ticket and ticket['dispatch_state']=='requested':
            result=runtime.dispatch_entry(ticket['action_id'])
        return dict(stage='entry',result=result)
    if native.get('scene') in ('quest_list','support_list'):
        return dict(stage='entry_begin',result=runtime.begin_entry(native,initial=True))
    runtime.validate_native_source(native)
    require((runtime.event or {}).get('kind')!='entry_navigation','battle_rebind_current_entities_required')
    if s['phase']=='reentry_required':
        from owned_t1_recovery_loop import ensure_authority
        ensure_authority(runtime,'reentry')
        # Retain the original missing/exhausted policy and ReentrySession. It
        # will recheck fresh cards and issue its own Back/menu/retreat tickets.
        return dict(stage='reentry_begin',result=runtime.begin_entry(native,initial=False))
    from owned_t1_recovery_loop import consume,arm_before_leaf
    recovered=consume(runtime,native)
    if recovered is not None:return recovered
    s=runtime._state()
    pending=s.get('pending_operation')
    if pending:
        op=runtime.bridge.get_operation(pending)
        require(op is not None,'local_pending_operation_missing')
        steps=op.get('native_steps') or []
        next_role=(op.get('native_route') or [])[len(steps):][:1]
        if (not next_role and not steps and op['status']=='intent' and
                op.get('attack_origin_scene')=='battle_cards' and not op.get('attack_continuation')):
            next_role=['card_1']
        if (op['action']['kind']=='attack' and op['status'] in ('intent','dispatched') and
                s['handoff']['plan']['plan_id']=='bbc-basic-np-np-q-20261105' and
                (next_role in (['card_2'],['card_3']) or next_role==['card_1'] and op.get('attack_origin_scene')=='battle_cards') and
                s['handoff']['plan']['execution_scope'].get('observation_policy',{}).get('mode')=='step_observe'):
            fields=('cards','np_cards','card_selection','selected_entities')
            evidence=native.get('field_evidence',{});fid=native['frame_id']
            missing=[k for k in fields if native.get(k) is None or evidence.get(k) is None]
            chosen=op['action']['semantic'][int(next_role[0][-1])-1]
            needed_np=[c for c in (op['action']['semantic'] if next_role==['card_1'] else [chosen]) if c['card_kind']=='np']
            for card in needed_np:
                member=card['owner_ref'];charge=(native.get('np') or {}).get(member)
                button=(native.get('np_cards') or {}).get(member)
                if charge is None:missing.append('np.'+member)
                if button is None:missing.append('np_cards.'+member)
            ack=native.get('previous_step_effect')
            if steps and ack is None:missing.append('previous_step_effect')
            if missing:
                from execution_native_v2 import review
                from execution_attack_continue import card_bindings,semantic
                from execution_pages import current_cards
                review(runtime.runner,runtime,s,op,native,effect=True)
                old=op['attack_continuation']['original_operation'] if op.get('attack_continuation') and not steps else op
                pre=old.get('pre_observation') or old['attack_origin_observation'];expected=[semantic(c) for c in card_bindings(old)]
                require(native.get('scene')=='battle_cards' and native.get('party_slots')==pre['party_slots'] and
                    native.get('battle_context')==dict(wave=op['context']['wave'],turn=op['context']['turn']),
                    'attack_wait_current_context_changed')
                require(all(evidence.get(k) in (None,fid) for k in fields),'attack_wait_stale_field_evidence')
                if native.get('cards') is not None:
                    current_cards(native)
                    require([(c['slot'],c['owner'],c['color']) for c in native['cards']]==
                        [(c['slot'],c['owner'],c['color']) for c in pre['cards']], 'attack_prefix_current_hand_changed')
                if native.get('card_selection') is not None:
                    require(native['card_selection']==expected,'attack_prefix_current_order_changed_or_unknown')
                selected=native.get('selected_entities')
                if selected is not None:
                    require(len(selected)==len(expected),'attack_prefix_current_entities_changed')
                    current={(c['owner'],c['slot']):c.get('entity_id') for c in (native.get('np_cards') or {}).values()}
                    mapped=[current.get((c['owner'],c['slot'])) for c in expected]
                    if all(mapped):require(selected==mapped,'attack_prefix_current_entities_changed')
                    elif steps:require(selected==[c['entity_id'] for c in card_bindings(op)],'attack_prefix_current_entities_changed')
                if steps and ack is not None:
                    require(isinstance(ack,dict) and fid not in [x['frame_id'] for x in steps] and
                        ack.get('step_id')==steps[-1]['step_id'] and ack.get('confirmed') is True and
                        ack.get('frame_id')==fid and ack.get('evidence_id'),'v2_previous_step_effect_unknown')
                for card in needed_np:
                    member=card['owner_ref'];charge=(native.get('np') or {}).get(member)
                    button=(native.get('np_cards') or {}).get(member)
                    if charge is not None:
                        from execution_pages import np_ready
                        np_ready(native,member)
                    if button is not None:
                        require(button.get('owner')==member and button.get('slot')==op['action']['slots'][op['action']['semantic'].index(card)] and
                            button.get('frame_id')==fid and button.get('selectable') is True,'np_not_observed_available')
                return dict(stage='observation_wait',status='awaiting_attack_card_fields',
                    reason='attack_current_fields_unknown',missing_fields=missing,operation_id=pending,
                    frame_id=fid,device_dispatch=False,effect_committed=False)
        post_tap=(op['status']=='dispatched' and op['action']['kind'] in ('skill','sl_skill') and
            (op.get('native_route') or [])[len(op.get('native_steps') or []):][:1]==['skill_post_tap'])
        from execution_master_observe import reopening
        master_reopen=reopening(op)
        if ((post_tap or master_reopen or op['status']=='returned' and op['action']['kind'] in ('skill','attack')) and
                s['handoff']['plan']['execution_scope'].get('observation_policy',{}).get('mode')=='step_observe' and
                native.get('scene')=='battle_animation'):
            from execution_native_v2 import review
            review(runtime.runner,runtime,s,op,native,effect=True)
            require(native.get('field_evidence',{}).get('scene')==native['frame_id'],'animation_scene_not_current')
            return dict(stage='observation_wait',status='awaiting_observed_animation_end',operation_id=pending,
                frame_id=native['frame_id'],device_dispatch=False,effect_committed=False)
        if ((post_tap or master_reopen) and native.get('scene')=='battle_attack_marker' and
                native.get('previous_step_effect') is None and
                s['handoff']['plan']['execution_scope'].get('observation_policy',{}).get('mode')=='step_observe'):
            from execution_native_v2 import review
            review(runtime.runner,runtime,s,op,native,effect=True)
            require(native.get('field_evidence',{}).get('scene')==native['frame_id'],'post_tap_scene_not_current')
            return dict(stage='observation_wait',status='awaiting_skill_post_tap_evidence',
                reason='previous_step_effect_unknown',operation_id=pending,frame_id=native['frame_id'],
                device_dispatch=False,effect_committed=False)
        if (op['status']=='returned' and op['action']['kind'] in ('skill','sl_skill') and
                native.get('scene')=='battle_attack_marker' and
                s['handoff']['plan']['execution_scope'].get('observation_policy',{}).get('mode')=='step_observe'):
            missing=[key for key in ('party_slots','skills') if native.get('field_evidence',{}).get(key) is None]
            if missing:
                from execution_native_v2 import review
                review(runtime.runner,runtime,s,op,native,effect=True)
                require(native.get('field_evidence',{}).get('scene')==native['frame_id'],'skill_effect_scene_not_current')
                return dict(stage='observation_wait',status='awaiting_skill_effect_fields',reason='skill_effect_fields_unknown',
                    missing_fields=missing,operation_id=pending,frame_id=native['frame_id'],
                    device_dispatch=False,effect_committed=False)
        if op['status']=='returned':return dict(stage='effect',result=runtime.check_effect(pending,native))
        require(op['status'] in ('intent','dispatched'),'local_pending_uncertain_no_retry')
        arm_before_leaf(runtime,op,native)
        step_count=len(op.get('native_steps') or [])
        result=runtime.native_step(native)
        # Observing a targetless post-tap route may finish without sending a
        # new leaf. Its already verified CD frame is also the effect frame.
        if post_tap and result.get('status')=='returned' and len(result.get('native_steps') or [])==step_count:
            return dict(stage='effect',result=runtime.check_effect(pending,native))
        return dict(stage='native_leaf',result=result)
    purpose=next_native_purpose(runtime,s,native)
    return dict(stage='native_intent',purpose=purpose,
        result=runtime.request_native('local-'+uuid.uuid4().hex,native,purpose=purpose,
            observation_policy=runtime.scope.get('attack_observation_policy')))


def run(runtime, host, service, task_id, scope, publish):
    try:return _run(runtime,host,service,task_id,scope,publish)
    finally:
        from current_t1_publication01 import close
        close(runtime)


def _run(runtime, host, service, task_id, scope, publish):
    from task_bootstrap import prepare_local_grants,validate_scope
    pins=load_reader_pins();grants=prepare_local_grants(service,task_id,runtime,scope)
    encoding=scope.get('device_config',{}).get('capture_encoding')
    if encoding=='mumu_native_rgba_v1':
        load_native_support()
        # A support-only scope does not acquire unrelated battle prerequisites.
        if scope['permission']!='supervised_entry_local' and (grants['trial'].get('leaf_limits',{}).get('enter_quest') or (
                getattr(runtime,'entry_session',None) and runtime.entry_session.state.get('phase')=='verify_start')):
            load_native_battle_marker()  # Preload before the first current frame.
    setup(runtime,grants)
    if scope['permission']=='supervised_entry_local':
        from alice_s1_team_handoff import prepare
        prepare(runtime)
        require(getattr(runtime,'_s1_handoff',None) is not None,'independent_team_source_not_registered')
    apple_reader=None
    if grants['trial'].get('apple_refill') and (runtime.event or {}).get('kind')=='entry_navigation':
        from apple_pixels03 import ApplePixels03
        apple_reader=ApplePixels03()
    if runtime._check().get('collector_binding') and runtime.bridge.monitor_directory:
        from current_t1_publication01 import reader
        vision=reader(runtime)
        if scope['permission']=='supervised_entry_local' and grants['trial']['leaf_limits'].get('team_open_master_equipment',0)>0:
            vision._reader('calibrated_pixels')
        if grants['trial']['leaf_limits'].get('select_support'):
            vision._reader('support')  # A settlement-start scope also reaches Support.
        if (runtime._check()['handoff']['plan'].get('plan_id')=='bbc-basic-np-np-q-20261105' and
                any(grants['trial']['leaf_limits'].get(role) for role in ('inspect_cards','back_from_cards','skill','target','special_option','master_menu','master_menu_close','attack_open','card_1','card_2','card_3'))):
            for name in ('battle','calibrated_pixels','basic_battle_pixels','np_digits','native_command_cards','native_np_cards','target_faces','settlement_pixels'):
                vision._reader(name)
    if encoding=='mumu_native_rgba_v1':warm_support_reader(runtime)
    record(runtime,'local_scope_installed',reader_pins=pins,remote_input=False)
    post_count=0;team_post_counts={};waiting_poststate=False;waiting_battle=False
    for _ in range(scope['max_frames']):
        if host.stopping.is_set() or host.phase!='active':return
        validate_scope(service,task_id,scope,runtime.session.clock())
        load_reader_pins() # no file change can update a running trust decision
        reason=capture_context_reason(runtime)
        if reason:
            publish(service,task_id,'missing_trusted_fields',reason)
            host._pause(reason,reconcile=False);return
        entry=getattr(runtime,'entry_session',None)
        support_read=(scope['permission']!='supervised_entry_local' and encoding=='mumu_native_rgba_v1' and (runtime.event or {}).get('kind')=='entry_navigation' and
            (entry is None or entry.state.get('phase')=='support' and not entry.state.get('pending')))
        request_id='local-current-'+uuid.uuid4().hex
        raw=capture_support(runtime,request_id) if support_read else runtime.capture(request_id)
        with runtime.cost_span('local_frame_consumed_store'):
            record(runtime,'local_frame_consumed',frame_id=raw['frame_id'],capture_started=raw['capture_started'])
        runtime.validate_frame(raw)
        entry=getattr(runtime,'entry_session',None)
        if scope['permission']=='supervised_entry_local' and entry is None:
            from alice_s1_team_handoff import receive
            receive(runtime,raw)
            continue
        pending=entry.state.get('pending') if entry else None
        if scope['permission']=='supervised_support_local' and pending and pending['dispatch_state']=='awaiting_effect':
            # Capture the natural next page even when its parser is not delivered
            # yet. Keep the original pending ticket and budget, do not claim
            # team/refresh success or enter the quest from a command receipt.
            post_count+=1
            record(runtime,'support_after_input_captured',action=deepcopy(pending),frame=raw,effect_verified=False,post_frame_number=post_count)
            publish(service,task_id,'support_poststate_captured','current_poststate_review_required',
                frame_path=raw['original_path'],action_id=pending['action_id'],effect_verified=False)
            if post_count>=scope['local_execution']['post_select_frames']:
                host._pause('support_poststate_review_required',reconcile=True);return
            continue # further bounded natural frames; no native consumer/input
        if (runtime.event or {}).get('kind')=='entry_navigation':
            if pending and pending['kind']=='select_support' and pending['dispatch_state']=='awaiting_effect':
                record(runtime,'support_after_input_captured',action=deepcopy(pending),frame=raw,effect_verified=False)
            if (pending and pending['kind'] in ('team_open_master_equipment','team_return_master_equipment') and
                    pending['dispatch_state']=='awaiting_effect'):
                count=team_post_counts.get(pending['action_id'],0)+1;team_post_counts[pending['action_id']]=count
                record(runtime,'team_after_input_captured',action=deepcopy(pending),frame=raw,
                    effect_verified=False,post_frame_number=count)
            if pending and (is_repeat_select(pending) or pending['kind'] in ('enter_quest','dismiss_support_expired','title_touch','refresh_support','confirm_support_refresh','settlement_next','decline_friend_request','repeat_quest','ap_refill_scroll','select_apple','confirm_apple')) and pending['dispatch_state']=='awaiting_effect':
                record(runtime,'entry_navigation_after_input_captured',action=deepcopy(pending),frame=raw,effect_verified=False)
                stop=grants['trial']['stop_at']
                if stop.get('kind')=='after_capture' and stop.get('action_ref')==pending['kind']:
                    post_count+=1
                    publish(service,task_id,'entry_poststate_captured',frame_path=raw['original_path'],
                        action_id=pending['action_id'],effect_verified=False,post_frame_number=post_count)
                    if post_count>=stop['max_frames']:
                        host._pause('entry_poststate_review_required',reconcile=True);return
                    continue
            apple_active=bool(apple_reader and (
                (entry and entry.state.get('phase') in ('ap_refill','ap_refill_confirm')) or
                (pending and pending['kind'] in ('ap_refill_scroll','select_apple','confirm_apple')) or
                (entry is None and runtime.event.get('scene') in ('ap_refill','ap_refill_confirm'))))
            apple_probe=apple_active or bool(apple_reader and pending and pending['kind'] in ('open_same_quest','repeat_quest'))
            try:
                apple_report=None
                if apple_probe:
                    from native_observation import binding_from_state
                    apple_report=apple_reader.read(raw['original_path'],frame_id=raw['frame_id'],
                        context=binding_from_state(runtime._check()))
                    apple_active=apple_active or apple_report['values'].get('scene') in ('ap_refill','ap_refill_confirm')
                    with runtime.bridge.store.transaction() as db:
                        runtime.bridge.store.event(db,'apple_pixels_observed',report=apple_report,frame_id=raw['frame_id'])
                if apple_active:
                    from apple_refill01 import project as project_apple
                    native=project_apple(runtime,raw,apple_report)
                elif is_entry(pending) or (entry and entry.state.get('phase')=='verify_start'):
                    require(encoding=='mumu_native_rgba_v1','entry_battle_capture_representation_unsupported')
                    native=project_entry_battle(runtime,raw)
                elif ((entry and entry.state.get('phase')=='settlement') or
                        (not entry and runtime.event.get('scene')=='battle_result')):
                    from settlement_navigation01 import project
                    native=project(runtime,raw,encoding,pins)
                else:
                    with runtime.cost_span('support_projection'):
                        native=project_support(runtime,raw,encoding,pins)
            except (ValueError,RuntimeError) as exc:
                missing_pixels=False
                if str(exc)=='trusted_current_v2_fields_unavailable':
                    detail=getattr(exc,'detail',None)
                    if not isinstance(detail,dict):raise
                    fields=detail.get('field_review') or {};required=detail.get('required_fields') or []
                    missing_pixels=(required and any(fields.get(k,{}).get('status')=='unknown' for k in required) and
                        all(fields.get(k,{}).get('status')=='verified' or (fields.get(k,{}).get('status')=='unknown' and
                            fields[k].get('reasons')==['unknown']) for k in required))
                pending_wait=(pending and pending.get('dispatch_state')=='awaiting_effect' and
                    pending['kind'] in ('select_support','team_open_master_equipment','team_return_master_equipment','enter_quest',
                        'refresh_support','confirm_support_refresh') and
                    (missing_pixels or str(exc) in ('current_team_pixels_unknown','entry_battle_poststate_not_observed',
                        'current_support_refresh_modal_required')))
                pending_wait=pending_wait or (pending and pending.get('dispatch_state')=='awaiting_effect' and
                    pending['kind']=='repeat_quest' and str(exc)=='support_navigation_page_or_overlay_unknown')
                detail_wait=(entry and not pending and entry.state.get('phase')=='team_preparation' and
                    entry.state.get('preparation_scene')=='team_master_equipment_details' and
                    missing_pixels)
                settlement_wait=((entry and entry.state.get('phase')=='settlement') or
                    (not entry and runtime.event.get('scene')=='battle_result')) and str(exc) in (
                        'current_settlement_scene_required','current_settlement_page_required','current_settlement_control_required')
                apple_wait=apple_active and str(exc) in ('current_apple_scene_required','current_apple_control_unknown',
                    'current_apple_field_required:ap_current','current_apple_field_required:apple_rows',
                    'current_apple_field_required:apple_confirmation','current_apple_field_required:ap_scroll_available')
                waiting=pending_wait or detail_wait or settlement_wait or apple_wait
                if not waiting:raise
                waiting_poststate=True
                with runtime.bridge.store.transaction() as db:
                    runtime.bridge.store.event(db,'entry_poststate_observation_wait' if pending_wait else 'entry_observation_wait',
                        action_id=pending['action_id'] if pending else None,frame_id=raw['frame_id'],reason=str(exc),
                        missing_fields=getattr(exc,'detail',None),effect_verified=False,input_repeated=False)
                publish(service,task_id,'entry_observation_wait',action_id=pending['action_id'] if pending else None,
                    reason=str(exc),missing_fields=getattr(exc,'detail',None),effect_verified=False)
                continue
        else:
            projected=runtime.project_current_battle_frame(raw)
            if projected['status']=='observation_wait':
                waiting_battle=True
                record(runtime,'battle_observation_wait',frame_id=raw['frame_id'],reason=projected['reason'],
                    missing_fields=projected['missing_fields'],effect_verified=False,input_repeated=False)
                publish(service,task_id,'battle_observation_wait',frame_id=raw['frame_id'],
                    reason=projected['reason'],missing_fields=projected['missing_fields'],effect_verified=False)
                continue
            if projected['status']=='blocked':
                publish(service,task_id,'battle_fields_blocked',result=projected,game_execution_ready=False)
                host._pause(projected['reason'],reconcile=True);return
            waiting_battle=False;native=projected['native_frame']
        with runtime.cost_span('semantic_prepare_and_dispatch'):
            result=consume_native(runtime,native)
        waiting_battle=result.get('stage')=='observation_wait'
        if result.get('stage')=='apple_refill':
            waiting_poststate=bool(getattr(runtime,'entry_session',None) and runtime.entry_session.state.get('pending'))
        record(runtime,'local_step_returned',result=result,frame_id=raw['frame_id'],
            hotpath_spans=deepcopy(runtime.hotpath_spans))
        runtime.hotpath_spans.clear()
        publish(service,task_id,'local_step',result=result,game_execution_ready=False)
        if result.get('status')=='blocked':
            host._pause(result['reason'],reconcile=False);return
        state=runtime._state()
        if state['phase']=='succeeded' and state['handoff']['plan']['turns'][state['turn_index']]['result_requirements'].get('require_settlement'):
            host._pause('settlement_observed_stop_no_repeat');return
        if result.get('status')=='T2_observed_stop':
            host._pause('T2_observed_stop_no_T2_input');return
        if state['phase'] in ('paused','stopped','uncertain'):
            host._pause(state.get('reason') or state['phase'],reconcile=state['phase']=='uncertain');return
    if waiting_battle:
        pending=runtime._state().get('pending_operation')
        host._pause('local_frame_budget_exhausted_pending_effect' if pending else 'local_frame_budget_exhausted_visual_fields_unknown',
            reconcile=bool(pending))
    elif waiting_poststate:
        pending=(getattr(runtime,'entry_session',None).state.get('pending') if getattr(runtime,'entry_session',None) else None)
        host._pause('local_frame_budget_exhausted_pending_effect' if pending else 'local_frame_budget_exhausted_visual_fields_unknown',
            reconcile=bool(pending))
    else:host._pause('local_frame_budget_exhausted')
