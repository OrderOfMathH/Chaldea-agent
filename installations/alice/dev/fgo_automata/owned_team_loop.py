"""Finite preparation leaf on original entry/runtime, no extra device or cursor."""
import hashlib,json,uuid
from copy import deepcopy
from pathlib import Path
from execution_native import require
from owned_task_loop import record

APP=Path(__file__).resolve().parent

def native_preparation_projection():
    pins=json.loads((APP/'team_preparation_native01.json').read_text(encoding='utf8'))
    require(pins.get('module')=='team_preparation_native01' and
        hashlib.sha256((APP/'team_preparation_native01.py').read_bytes()).hexdigest()==pins['code_sha256'],
        'native_preparation_fixed_pin_changed')
    import team_preparation_native01 as projection
    return projection,pins

def capture_preparation(runtime,request_id,vision,role):
    _,pins=native_preparation_projection()
    def pixels(path,frame_id):
        return dict(reader_pins=deepcopy(pins),role=role,pixels=vision.analyze(path,frame_id=frame_id))
    from support_native_overlap01 import verify_unpublished_source
    pixels.source_probe=lambda frame:verify_unpublished_source(runtime.session,frame)
    return runtime.capture(request_id,_local_pixels=pixels)

def preparation_projection(runtime,raw,vision,pins,role):
    if raw['source']=='mumu_native_raw_lossless_png':
        project,native_pins=native_preparation_projection()
        return project.project_native_preparation(runtime,raw,vision,role=role,
            expected_code_sha256=native_pins['code_sha256'],expected_assets_sha256=pins['assets_sha256'])
    require(raw['source'] in ('mumu_adb_original','mumu_adb_raw_lossless_png','synthetic_test_double'),
        'preparation_capture_source_unsupported')
    from team_preparation03_v1 import project_owned_preparation
    return project_owned_preparation(runtime,raw,vision,role=role,
        expected_code_sha256=pins['code_sha256'],expected_assets_sha256=pins['assets_sha256'])

def native_projection():
    """01 consumes the separately sealed 03 adapter; never pins a draft at runtime."""
    pins=json.loads((APP/'entry_native_projection01.json').read_text(encoding='utf8'))
    require(pins.get('module')=='team_native_projection03_v1' and
        hashlib.sha256((APP/'team_native_projection03_v1.py').read_bytes()).hexdigest()==pins['code_sha256'],
        'native_team_projection_fixed_pins_changed')
    import team_native_projection03_v1 as projection
    return projection,pins

def formation_projection(runtime,frame,vision,pins,role):
    if frame['source']=='mumu_native_raw_lossless_png':
        return current_native_formation(runtime,frame,vision,pins,role)
    from team_formation03_v1 import project_owned_formation
    return project_owned_formation(runtime,frame,vision,role=role,
        expected_code_sha256=pins['code_sha256'],expected_assets_sha256=pins['assets_sha256'])


def capture_formation(runtime,request_id,vision,pins,role,*,after=False):
    """Pure fixed reader/source proof during the original capture postguard."""
    from execution_entry_reconcile import load_reader
    fixed,fixed_pins=load_reader(role)
    require(vision is fixed and pins==fixed_pins,'formation_capture_fixed_reader_changed')
    tag=('after:' if after else 'before:')+role
    def pixels(path,frame_id):
        report=(vision.analyze_returned_team(path) if after and role=='team_confirm_formation'
            else vision.analyze(path,frame_id=frame_id))
        return dict(reader_pins=deepcopy(pins),role=tag,pixels=report)
    from support_native_overlap01 import verify_unpublished_source
    pixels.source_probe=lambda frame:verify_unpublished_source(runtime.session,frame)
    return runtime.capture(request_id,_local_pixels=pixels)


def formation_pixels(frame,vision,pins,role,*,after=False):
    if frame.get('local_pixel_analysis') is not None:
        from home_navigation01 import captured_pixels
        return captured_pixels(frame,pins,('after:' if after else 'before:')+role)[0]
    return (vision.analyze_returned_team(frame['original_path']) if after and role=='team_confirm_formation'
        else vision.analyze(frame['original_path'],frame_id=frame['frame_id']))


def current_native_formation(runtime,frame,vision,pins,role):
    """Original v2 control contract with a fixed 03 reader, no input or cursor."""
    from execution_entry_reconcile import load_reader
    from execution_trial import check
    from native_observation import binding_from_state
    from support_native_overlap01 import verified_source_after_publication
    with runtime.session.mutex:
        png=runtime.validate_frame(frame);state=runtime._check()
        require(role in ('team_swap_slots','team_confirm_formation'),'native_formation_role_unsupported')
        fixed,fixed_pins=load_reader(role)
        require(runtime.mode=='production' and vision is fixed and pins==fixed_pins,
            'native_formation_fixed_reader_required')
        native_projection()  # Preserve the frozen native-source dependency.
        source=verified_source_after_publication(runtime,frame,png)
        entry=getattr(runtime,'entry_session',None)
        require(entry is not None and not entry.state.get('pending'),
            'native_formation_previous_effect_reconciliation_required')
        require(all(entry.state['context'][k]==runtime.task_binding[v] for k,v in
            [('run_id','session_id'),('quest_attempt_id','quest_attempt_id')]),'native_formation_task_or_attempt_changed')
        check(runtime,role)
        if role=='team_confirm_formation':
            from formation_pair01 import current_confirmation_pixels
            report=current_confirmation_pixels(runtime,frame,vision,pins)
        else:report=formation_pixels(frame,vision,pins,role)
        runtime.validate_frame(frame)
        require(report['frame_sha256']==frame['sha256'] and report['scene']=='team_formation_configuration',
            'native_configuration_pixels_unknown')
        controls=[deepcopy(c) for c in report['controls'] if c['role']==role]
        require(len(controls)==1,'native_current_formation_role_unavailable')
        quest=entry.state['contract']['settings']['quest_identity']
        controls[0]['binding']=dict(quest_identity=quest,party_generation=state['party_generation'],
            quest_attempt_id=runtime.task_binding['quest_attempt_id'])
        clock={k:frame['capture_started'][k] for k in ('host_id','boot_id','domain_id','source','unit')}
        clock.update(captured_ms=frame['capture_started']['now_ms'],published_ms=frame['consumer_readable']['now_ms'])
        value=dict(schema_version='automata-native-observation-2',frame_id=frame['frame_id'],owned_frame=deepcopy(frame),
            binding=binding_from_state(state),clock=clock,resolution=deepcopy(frame['resolution']),region='JP',
            scene='team_formation_configuration',quest_identity=quest,source_evidence=source,
            production_accepted=False,producer=dict(kind='01_consumes_fixed03_current_pixels',pins=pins),
            controls=controls,formation_report=report)
        runtime.validate_frame(frame);check(runtime,role);runtime._pin_native(value)
        return value

def reader():
    pins=json.loads((APP/'team_preparation_reader01.json').read_text(encoding='utf8'))
    require(hashlib.sha256((APP/'team_preparation03_v1.py').read_bytes()).hexdigest()==pins['code_sha256'] and
        hashlib.sha256((APP/'recognition/team_preparation03_v1/manifest.json').read_bytes()).hexdigest()==pins['assets_sha256'],
        'team_preparation_fixed_pins_changed')
    from team_preparation03_v1 import TeamPreparation03
    return TeamPreparation03(),pins

def install(runtime,grants):
    edits=grants['team_edits']
    if edits in ([{'kind':'home_list_scroll'}],[{'kind':'home_open_main_interlude'}],[{'kind':'main_interlude_list_scroll'}],[{'kind':'home_open_crown'}]):
        from home_navigation01 import verified_page_checkpoint,SCENES
        role=edits[0]['kind']
        state=runtime._check();entry=runtime.entry_session.state
        require(state.get('continuation_parent') and verified_page_checkpoint(entry,SCENES[role]) and entry['pending'] is None,
            'verified_home_continuation_required')
        require(grants['trial']['leaf_limits']=={role:1} and grants['trial']['max_inputs']==1 and
            not any(grants['trial']['costs'].values()),'exact_one_free_home_navigation_required')
        runtime.authorize_trial(grants['trial']);bind_team_event(runtime,SCENES[role])
        return role
    if edits==[{'kind':'dismiss_login_bonus'}]:
        from notice_contract01 import verified_interruption
        state=runtime._check();entry=runtime.entry_session.state
        require(state.get('continuation_parent') and entry['phase']=='entry_interrupted' and entry['pending'] is None and
            verified_interruption(entry),'verified_login_interruption_continuation_required')
        from notice_contract01 import verified_transition
        require(verified_transition(entry),'notice_kind_requires_original_transition')
        require(grants['trial']['leaf_limits']=={'dismiss_login_bonus':1} and grants['trial']['max_inputs']==1 and
            not any(grants['trial']['costs'].values()),'exact_one_free_login_notice_required')
        runtime.authorize_trial(grants['trial']);bind_team_event(runtime,'login_bonus_popup')
        return 'dismiss_login_bonus'
    if edits==[{'kind':'swap_slots','slots':[1,2]}]:
        state=runtime._check()
        require(state.get('continuation_parent') and runtime.entry_session.state['phase']=='team_preparation' and
            runtime.entry_session.state['pending'] is None,'verified_configuration_continuation_required')
        after=runtime.entry_session.state.get('observed_formation_slots')
        if after:
            from reentry_native import formation_slots
            formation_slots({'team_slots':after},after=True)
        expected={'team_confirm_formation':1} if after else {'team_swap_slots':1,'team_confirm_formation':1}
        require(grants['trial']['leaf_limits']==expected and
            grants['trial']['max_inputs']==len(expected) and not any(grants['trial']['costs'].values()),'exact_remaining_zero_cost_formation_leaves_required')
        runtime.authorize_trial(grants['trial']);bind_team_event(runtime,'team_formation_configuration')
        return 'swap_slots'
    require(edits in ([{'kind':'team_change_formation'}],[{'kind':'team_open_master_equipment'}]),
        'team_reorder_poststate_controls_not_delivered')
    role=edits[0]['kind'];state=runtime._check()
    require(state.get('continuation_parent') and runtime.entry_session.state['phase']=='team' and
        runtime.entry_session.state['pending'] is None,'verified_team_continuation_required')
    require(set(grants['trial']['leaf_limits'])=={role} and grants['trial']['leaf_limits'][role]==1 and
        grants['trial']['max_inputs']==1 and not any(grants['trial']['costs'].values()),'single_zero_cost_team_preparation_required')
    runtime.authorize_trial(grants['trial'])
    runtime.bind_event(dict(event_id='team-preparation-'+uuid.uuid4().hex,kind='entry_navigation',action_refs=[],turn_id=None,
        entities={},scene='team_confirmation',layout_id='alice-t1-jp-16x9-v1',identity_generation=state['party_generation'],
        party_generation=state['party_generation'],card_generation=state['card_generation'],collector_generation=runtime.generation))
    return role


def bind_team_event(runtime,scene):
    state=runtime._check()
    runtime.bind_event(dict(event_id='team-preparation-'+uuid.uuid4().hex,kind='entry_navigation',action_refs=[],turn_id=None,
        entities={},scene=scene,layout_id='alice-t1-jp-16x9-v1',identity_generation=state['party_generation'],
        party_generation=state['party_generation'],card_generation=state['card_generation'],collector_generation=runtime.generation))


def formation_effect(runtime,frame,vision,pins,kind):
    """01 clocks/bindings around the fixed 03 current-pixel result, no caller truth."""
    from execution_entry_reconcile import load_reader,preparation_report
    from native_observation import binding_from_state
    from reentry_native import formation_slots
    png=runtime.validate_frame(frame);state=runtime._check()
    fixed,fixed_pins=load_reader(kind)
    require(vision is fixed and pins==fixed_pins,'formation_effect_fixed_reader_changed')
    require(kind in ('team_swap_slots','team_confirm_formation'),'formation_effect_role_unsupported')
    source_evidence=None
    if frame['source']=='mumu_native_raw_lossless_png':
        _,native_pins=native_projection()
        from support_native_overlap01 import verified_source_after_publication
        source_evidence=verified_source_after_publication(runtime,frame,png)
    if frame.get('local_pixel_analysis') is not None:
        raw=formation_pixels(frame,vision,pins,kind,after=True)
        report=dict(source_png_sha256=raw['frame_sha256'],scene=raw['scene'],formation_report=raw,
            team_slots=[dict(slot=r.get('slot'),svt_id=r.get('atlas_id'),is_support=r.get('support')) for r in raw.get('slots',[])])
    else:report=preparation_report(vision,frame,kind)
    runtime.validate_frame(frame)
    expected='team_confirmation' if kind=='team_confirm_formation' else 'team_formation_configuration'
    if report['source_png_sha256']!=frame['sha256'] or report['scene']!=expected:return None
    try:formation_slots(report,after=True)
    except ValueError:return None
    clock={k:frame['capture_started'][k] for k in ('host_id','boot_id','domain_id','source','unit')}
    clock.update(captured_ms=frame['capture_started']['now_ms'],published_ms=frame['consumer_readable']['now_ms'])
    native=dict(schema_version='automata-native-observation-2',frame_id=frame['frame_id'],owned_frame=deepcopy(frame),
        binding=binding_from_state(state),clock=clock,resolution=deepcopy(frame['resolution']),scene=expected,region='JP',
        quest_identity=runtime.entry_session.state['contract']['settings']['quest_identity'],controls=[],
        team_slots=report['team_slots'],formation_report=report['formation_report'],production_accepted=False,
        producer=dict(kind='01_consumes_fixed03_current_pixels',pins=pins))
    if source_evidence is not None:
        native.update(source_evidence=source_evidence,native_projection_pins=native_pins)
    runtime.validate_frame(frame);runtime._pin_native(native)
    return native


def run_formation(runtime,host,service,task_id,scope,publish,vision,pins):
    from task_bootstrap import prepare_local_grants,validate_scope
    grants=prepare_local_grants(service,task_id,runtime,scope);install(runtime,grants);post_count=0
    record(runtime,'team_formation_scope_installed',reader_pins=pins,no_entry=True)
    for _ in range(scope['max_frames']):
        if host.stopping.is_set() or host.phase!='active':return
        validate_scope(service,task_id,scope,runtime.session.clock())
        pending=runtime.entry_session.state.get('pending')
        role=pending['kind'] if pending else ('team_confirm_formation' if runtime.entry_session.state.get('observed_formation_slots') else 'team_swap_slots')
        rid='formation-current-'+uuid.uuid4().hex
        raw=(capture_formation(runtime,rid,vision,pins,role,after=bool(pending)) if
            scope.get('device_config',{}).get('capture_encoding')=='mumu_native_rgba_v1' else runtime.capture(rid))
        runtime.validate_frame(raw)
        if pending:
            require(pending['kind'] in ('team_swap_slots','team_confirm_formation') and pending['dispatch_state']=='awaiting_effect',
                'formation_uncertain_no_retry')
            post_count+=1
            record(runtime,'team_after_input_captured',action=deepcopy(pending),frame=raw,effect_verified=False,post_frame_number=post_count)
            native=formation_effect(runtime,raw,vision,pins,pending['kind'])
            if native is not None:
                result=runtime.observe_entry(native)
                require(runtime.entry_session.state['pending'] is None,'formation_effect_not_committed')
                record(runtime,'team_formation_effect_verified',action=deepcopy(pending),frame=raw,result=result,effect_verified=True)
                publish(service,task_id,'team_formation_effect_verified',frame_path=raw['original_path'],action_id=pending['action_id'],role=pending['kind'])
                if pending['kind']=='team_confirm_formation':
                    host._pause('team_layout_corrected_no_entry',reconcile=False);return
                post_count=0
                continue  # Confirmation always gets another current frame.
            if post_count>=grants['post_edit_frames']:
                host._pause('formation_effect_unknown_no_retry',reconcile=True);return
            continue
        role='team_confirm_formation' if runtime.entry_session.state.get('observed_formation_slots') else 'team_swap_slots'
        try:native=formation_projection(runtime,raw,vision,pins,role)
        except ValueError as exc:
            if str(exc)!='formation_reference_frame_required':raise
            record(runtime,'formation_reference_only',frame_id=raw['frame_id'],game_input=False)
            continue  # One bounded next capture; no input, no TTL extension.
        action=runtime.prepare_team(native,role)['action'];result=runtime.dispatch_entry(action['action_id'])
        record(runtime,'team_formation_native_returned',result=result)
        require((runtime.entry_session.state.get('pending') or {}).get('dispatch_state')=='awaiting_effect','formation_dispatch_unconfirmed')
    host._pause('formation_frame_budget_exhausted',reconcile=True)

def run(runtime,host,service,task_id,scope,publish):
    if scope['local_execution']['team_edits'] in ([{'kind':'dismiss_login_bonus'}],[{'kind':'home_list_scroll'}],[{'kind':'home_open_main_interlude'}],[{'kind':'main_interlude_list_scroll'}],[{'kind':'home_open_crown'}]):
        return run_notice(runtime,host,service,task_id,scope,publish)
    if scope['local_execution']['team_edits']==[{'kind':'swap_slots','slots':[1,2]}]:
        from execution_entry_reconcile import load_reader
        vision,pins=load_reader('team_swap_slots')
        return run_formation(runtime,host,service,task_id,scope,publish,vision,pins)
    from task_bootstrap import prepare_local_grants,validate_scope
    vision,pins=reader();grants=prepare_local_grants(service,task_id,runtime,scope)
    role=install(runtime,grants);post_count=0
    native=scope.get('device_config',{}).get('capture_encoding')=='mumu_native_rgba_v1'
    if native:native_preparation_projection()
    record(runtime,'team_preparation_scope_installed',role=role,reader_pins=pins,no_entry=True)
    for _ in range(scope['max_frames']):
        if host.stopping.is_set() or host.phase!='active':return
        validate_scope(service,task_id,scope,runtime.session.clock())
        rid='team-current-'+uuid.uuid4().hex
        raw=(capture_preparation(runtime,rid,vision,role) if native and not runtime.entry_session.state.get('pending') else runtime.capture(rid))
        runtime.validate_frame(raw)
        pending=runtime.entry_session.state.get('pending')
        if pending:
            require(pending['kind']==role and pending['dispatch_state']=='awaiting_effect','team_preparation_uncertain_no_retry')
            post_count+=1
            record(runtime,'team_after_input_captured',action=deepcopy(pending),frame=raw,effect_verified=False,post_frame_number=post_count)
            publish(service,task_id,'team_preparation_poststate_captured',frame_path=raw['original_path'],
                action_id=pending['action_id'],effect_verified=False,role=role)
            if post_count>=grants['post_edit_frames']:
                host._pause('team_preparation_poststate_verifier_pending',reconcile=True);return
            continue
        observed=preparation_projection(runtime,raw,vision,pins,role)
        action=runtime.prepare_team(observed,role)['action']
        result=runtime.dispatch_entry(action['action_id'])
        record(runtime,'team_preparation_native_returned',result=result)
        require((runtime.entry_session.state.get('pending') or {}).get('dispatch_state')=='awaiting_effect','team_preparation_dispatch_unconfirmed')
    host._pause('team_preparation_frame_budget_exhausted',reconcile=True)


def run_notice(runtime,host,service,task_id,scope,publish):
    """One exact free navigation leaf; poststate remains unverified until review."""
    from task_bootstrap import prepare_local_grants,validate_scope
    home=scope['local_execution']['team_edits'] in ([{'kind':'home_list_scroll'}],[{'kind':'home_open_main_interlude'}],[{'kind':'main_interlude_list_scroll'}],[{'kind':'home_open_crown'}])
    if home:
        from home_navigation01 import load_reader,project
        ROLE=scope['local_execution']['team_edits'][0]['kind'];reader,pins=load_reader(ROLE)
        native_projection()  # Fixed module/dependency imports precede capture.
    else:
        from login_interruption01 import load_reader,project,ROLE
        reader,pins=load_reader(runtime.entry_session.state.get('current_notice_kind','cumulative_login_bonus'))
    grants=prepare_local_grants(service,task_id,runtime,scope)
    require(install(runtime,grants)==ROLE,'notice_scope_role_changed');post=0
    for _ in range(scope['max_frames']):
        if host.stopping.is_set() or host.phase!='active':return
        # Free-notice transitions include network/loading animation. Keep the
        # bounded three-frame scope, but give natural state time to appear.
        # STOP wakes this wait; it is never used in the attack/close monitor.
        if runtime.entry_session.state.get('pending') and host.stopping.wait(1.0):return
        validate_scope(service,task_id,scope,runtime.session.clock())
        request_id='login-notice-'+uuid.uuid4().hex
        if home and not runtime.entry_session.state.get('pending'):
            from home_navigation01 import capture_current
            raw=capture_current(runtime,request_id,reader,pins,ROLE)
        else:raw=runtime.capture(request_id)
        runtime.validate_frame(raw)
        pending=runtime.entry_session.state.get('pending')
        if pending:
            require(pending['kind']==ROLE and pending['dispatch_state']=='awaiting_effect','notice_uncertain_no_retry')
            post+=1
            record(runtime,'entry_navigation_after_input_captured' if home else 'entry_notice_after_input_captured',
                action=deepcopy(pending),frame=raw,effect_verified=False,post_frame_number=post)
            publish(service,task_id,'entry_navigation_poststate_captured' if home else 'entry_notice_poststate_captured',
                frame_path=raw['original_path'],action_id=pending['action_id'],effect_verified=False)
            if post>=grants['post_edit_frames']:
                host._pause('home_navigation_poststate_requires_current_page_verification' if home else 'notice_poststate_requires_current_page_verification',reconcile=True);return
        else:
            native=project(runtime,raw,reader,pins,role=ROLE) if home else project(runtime,raw,reader,pins)
            action=(runtime.prepare_entry_navigation(native,ROLE) if home else runtime.prepare_entry_notice(native))['action']
            result=runtime.dispatch_entry(action['action_id'])
            record(runtime,'entry_navigation_native_returned' if home else 'entry_notice_native_returned',result=result)
            require((runtime.entry_session.state.get('pending') or {}).get('dispatch_state')=='awaiting_effect',
                'home_navigation_return_unconfirmed' if home else 'notice_return_uncertain')
    host._pause('notice_frame_budget_exhausted',reconcile=True)
