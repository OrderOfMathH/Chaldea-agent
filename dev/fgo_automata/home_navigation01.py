"""Sealed 03 home pixels consumed by the original entry, never a device owner."""
import hashlib,importlib,json
from copy import deepcopy
from pathlib import Path
from execution_native import require

APP=Path(__file__).resolve().parent
_READERS={}
ROLE='home_list_scroll'
PURPOSE='one_home_list_scroll_zero_resources'
OPEN_ROLE='home_open_main_interlude'
LIST_ROLE='main_interlude_list_scroll'
CROWN_ROLE='home_open_crown'
ROLES=(ROLE,OPEN_ROLE,LIST_ROLE,CROWN_ROLE)
SCROLL_ROLES=(ROLE,LIST_ROLE)
SCENES={ROLE:'home',OPEN_ROLE:'home',LIST_ROLE:'main_interlude_list',CROWN_ROLE:'home'}
AFTER_SCENES={ROLE:'home',OPEN_ROLE:'main_interlude_list',LIST_ROLE:'main_interlude_list',CROWN_ROLE:'crown_class_selection'}
PURPOSES={ROLE:PURPOSE,OPEN_ROLE:'one_home_open_main_interlude_zero_resources',LIST_ROLE:'one_main_interlude_list_scroll_zero_resources'}
PURPOSES[CROWN_ROLE]='one_home_open_crown_zero_resources'
NAV_REVIEWS={
    'crown_open':dict(role=CROWN_ROLE,before='home',after='crown_class_selection',status='crown_open_verified',source='owned_verified_crown_open'),
    'main_interlude_open':dict(role=OPEN_ROLE,before='home',after='main_interlude_list',status='main_interlude_open_verified',source='owned_verified_main_interlude_open'),
    'main_interlude_scroll':dict(role=LIST_ROLE,before='main_interlude_list',after='main_interlude_list',status='main_interlude_scroll_verified',source='owned_verified_main_interlude_scroll')}
MAIN_READER_VERSIONS={'main_interlude_list03_v1':'main-interlude-list03-1',
                      'main_interlude_list03_v2':'main-interlude-list03-2',
                      'main_interlude_list03_v3':'main-interlude-list03-3'}


def unissued_home_ticket(action,reason):
    """Eligibility only. Original journal/zero reservation proof is still required."""
    return (isinstance(action,dict) and action.get('kind') in ROLES and
        action.get('next_phase')=='entry_interrupted' and action.get('after_scene')==AFTER_SCENES[action['kind']] and
        ((action.get('dispatch_state')=='requested' and reason=='reentry_deadline_before_dispatch') or
         (action.get('dispatch_state')=='uncertain' and reason in (
            'dispatch_uncertain_no_retry: input_geometry_mismatch',
            'dispatch_uncertain_no_retry: reentry_stop_or_expiry_at_native_boundary',
            'dispatch_uncertain_no_retry: input_uncertain_reconcile_required'))))


def read_source_and_pixels(source_call,pixel_call,clock):
    """Two immutable reads, fully joined; never two owners/captures or cached proof."""
    from concurrent.futures import ThreadPoolExecutor
    def measured(call):
        start=clock();value=call();return value,dict(started=start,completed=clock())
    with ThreadPoolExecutor(max_workers=2,thread_name_prefix='home-readonly') as pool:
        source=pool.submit(measured,source_call);pixels=pool.submit(measured,pixel_call)
        a,at=source.result();b,bt=pixels.result()
    return a,b,dict(source=at,pixels=bt,parallel_readonly=True)


def audit_reserved_precommand(state,action,events,store_events):
    """One original reservation, terminal expiry, and NO native command sent."""
    from execution_timing import CLOCK,valid_clock
    require(action and action['kind'] in ROLES and action['dispatch_state']=='uncertain',
        'precommand_exact_navigation_ticket_required')
    inputs=[e for e in events if e['event'].startswith('input_')]
    require([e['event'] for e in inputs]==['input_pre_guard_completed','input_intent','input_dispatch','input_uncertain'] and
        inputs[-1].get('error')=='frame_expired_at_native_boundary' and
        inputs[0].get('frame_id')==action['frame_id'],'precommand_exact_expiry_sequence_required')
    stamps=[e['clock'] for e in inputs];owner=state['owned_runtime']['owner']
    require(all(valid_clock(c) and all(c[k]==owner[k] for k in CLOCK) for c in stamps) and
        all(a['now_ms']<=b['now_ms'] for a,b in zip(stamps,stamps[1:])) and
        stamps[-1]['now_ms']-action['captured_ms']>1500,'precommand_clock_or_expiry_unproven')
    boundary=events.index(inputs[2]);require(not any(e['event']=='command_requested' for e in events[boundary:]) and
        not any(e['event'].startswith('lifecycle_') for e in events),'precommand_native_command_may_have_run')
    requested=[e['sequence'] for e in events if e['event']=='command_requested']
    returned=[e['sequence'] for e in events if e['event']=='command_returned']
    require(requested==list(range(1,len(requested)+1)) and sorted(returned)==requested,
        'precommand_complete_readonly_command_journal_required')
    trial=state['supervised_trial'];reservation=trial['requests'].get(action['action_id']) or {}
    rows=[e for e in store_events if e.get('event')=='trial_leaf_reserved']
    dispatch=[e for e in store_events if e.get('event')=='owned_entry_leaf_dispatching']
    require(trial['used']==1 and trial['leaves']=={action['kind']:1} and len(trial['requests'])==1 and
        not any(trial['costs_used'].values()) and reservation.get('frame_id')==action['frame_id'] and
        reservation.get('role')==action['kind'] and reservation.get('point')==inputs[1].get('point')==inputs[2].get('point') and
        inputs[1].get('gesture')==inputs[2].get('gesture') and len(rows)==len(dispatch)==1 and
        rows[0].get('request_id')==dispatch[0].get('action_id')==action['action_id'] and
        rows[0].get('receipt')==reservation and not any(rows[0].get('costs',{}).values()) and
        not any(e.get('event')=='t1_lifecycle_intent' for e in store_events),
        'precommand_single_original_zero_cost_reservation_required')
    return dict(reservations=1,native_commands=0,reason='frame_expired_at_native_boundary',
        frame_age_ms=stamps[-1]['now_ms']-action['captured_ms'],budget_refunded=False,
        game_counter_delta=1 if state['owned_runtime']['mode']=='production' else 0,native_counter_delta=1)


def gesture_point(frame,binding,role=ROLE):
    """A scroll viewport is not a tap target. Preserve 03's observed start/end."""
    from execution_native import control_point
    from execution_pages import finite
    require(role in SCROLL_ROLES,'navigation_scroll_role_required')
    control_point(frame,role,binding)  # Existing current-control/rectangle guard.
    c=next(c for c in frame['controls'] if c.get('role')==role and c.get('binding')==binding)
    g=c.get('gesture') or {};start=g.get('start');end=g.get('end');l,t,r,b=c['rect']
    require((g.get('kind')=='swipe' or c.get('input_semantics')=='swipe_only_never_tap') and
        all(isinstance(p,list) and len(p)==2 and all(finite(v) for v in p) and l<=p[0]<=r and t<=p[1]<=b for p in (start,end)) and
        type(g.get('duration_ms')) is int and 300<=g['duration_ms']<=1000 and
        end[1]<start[1] and abs(end[0]-start[0])<=frame['resolution'][0]*.05,
        'home_observed_bounded_upward_scroll_required')
    return list(start)


def pixel_report(reader,frame):
    raw=reader.analyze(frame['original_path'],frame_id=frame['frame_id'])
    return report_fields(raw,frame)


def capture_current(runtime,request_id,reader,pins,role):
    """Fixed pure reader during capture; no public caller-supplied candidates."""
    fixed,expected=load_reader(role)
    require(reader is fixed and pins==expected,'home_fixed_current_reader_required')
    def pixels(path,frame_id):
        return dict(reader_pins=deepcopy(pins),role=role,
                    pixels=reader.analyze(path,frame_id=frame_id))
    return runtime.capture(request_id,_local_pixels=pixels)


def captured_pixels(frame,pins,role):
    candidate=frame.get('local_pixel_analysis')
    require(isinstance(candidate,dict) and candidate.get('accepted') is False and
        candidate.get('publication_pending_full_guard') is True and
        candidate.get('frame_id')==frame['frame_id'] and candidate.get('sha256')==frame['sha256'],
        'home_capture_pixel_candidate_unbound')
    value=candidate.get('report') or {}
    require(value.get('reader_pins')==pins and value.get('role')==role,
        'home_capture_reader_changed')
    clocks=[frame['capture_started'],candidate['available_unpublished'],candidate['recognition_completed'],
            frame['published'],frame['consumer_readable']]
    from execution_timing import valid_clock,CLOCK
    require(all(valid_clock(c) and all(c[k]==clocks[0][k] for k in CLOCK) for c in clocks) and
        all(a['now_ms']<=b['now_ms'] for a,b in zip(clocks,clocks[1:])),
        'home_capture_pixel_clock_invalid')
    return deepcopy(value['pixels']),dict(started=candidate['available_unpublished'],
        completed=candidate['recognition_completed'],source='unpublished_original_png',
        full_guard_join_before_publication=True)


def report_fields(raw,frame):
    require(raw.get('version')=='home-navigation03-1' and raw.get('resolution')==frame['resolution'],
        'home_reader_version_or_resolution_changed')
    require(raw.get('frame_sha256')==frame['sha256'] and raw.get('frame_id')==frame['frame_id'],
        'home_current_pixels_unbound')
    sha=raw.get('frame_sha256');anchors=raw.get('home_anchors') or {}
    rois=raw.get('stable_ui_rois_original_xywh') or {}
    # Positive anchors only; no-match never fills a scene or a control.
    scene_roi=rois.get('notice') if all(anchors.get(k,{}).get('present') is True for k in ('notice','menu')) else None
    list_roi=(raw.get('list_viewport') or {}).get('original_xywh') if raw.get('scrollbar',{}).get('status')=='candidate' else None
    return dict(source_png_sha256=sha,scene=raw.get('scene'),raw_report=raw,evidence={
        'scene':dict(current_png_sha256=sha,roi=scene_roi,method='03_notice_menu_scrollbar_current_anchors'),
        'home_list':dict(current_png_sha256=sha,roi=list_roi,method='03_current_home_scroll_viewport')})


def project(runtime,frame,reader,pins,role=ROLE):
    """Bind a sealed current pixel control to the original owner's native v2."""
    from native_observation import binding_from_state
    from execution_trial import check
    from execution_entry import vision_generation
    from owned_team_loop import native_projection
    with runtime.session.mutex:
        png=runtime.validate_frame(frame);state=runtime._check()
        require(role in ROLES,'home_navigation_leaf_unsupported')
        fixed,fixed_pins=load_reader(role)
        require(runtime.mode=='production' and reader is fixed and pins==fixed_pins,'home_fixed_current_reader_required')
        require(verified_page_checkpoint(runtime.entry_session.state,SCENES[role]) and not runtime.entry_session.state.get('pending'),
            'home_original_checkpoint_and_reconciled_input_required')
        check(runtime,role);projection,source_pins=native_projection()
        if 'local_pixel_analysis' in frame:
            report,pixel_timing=captured_pixels(frame,pins,role)
            began=runtime.session.clock();source=projection.native_source_evidence(runtime.session,frame,png)
            timing=dict(source=dict(started=began,completed=runtime.session.clock()),pixels=pixel_timing,
                pixels_overlapped_capture_post_guard=True)
        else:
            source,report,timing=read_source_and_pixels(
                lambda:projection.native_source_evidence(runtime.session,frame,png),
                lambda:reader.analyze(frame['original_path'],frame_id=frame['frame_id']),runtime.session.clock)
        require(report.get('version')=={ROLE:'home-navigation03-1',OPEN_ROLE:'home-main-interlude03-1',
            LIST_ROLE:MAIN_READER_VERSIONS.get(pins['module']),CROWN_ROLE:'home-crown03-1'}[role],
            'home_reader_version_changed')
        runtime.validate_frame(frame)
        controls=[c for c in report.get('controls',[]) if c.get('role')==role]
        require(report.get('scene')==SCENES[role] and report.get('frame_sha256')==frame['sha256'] and
            report.get('frame_id')==frame['frame_id'] and report.get('resolution')==frame['resolution'] and
            len(controls)==1 and controls[0].get('enabled') is True,'current_home_scroll_control_unproven')
        generation=vision_generation(runtime);require(generation is not None,'home_current_list_generation_required')
        control=deepcopy(controls[0]);control['binding']=dict(party_generation=state['party_generation'],
            quest_attempt_id=runtime.task_binding['quest_attempt_id'],list_generation=generation)
        clock={k:frame['capture_started'][k] for k in ('host_id','boot_id','domain_id','source','unit')}
        clock.update(captured_ms=frame['capture_started']['now_ms'],published_ms=frame['consumer_readable']['now_ms'])
        value=dict(schema_version='automata-native-observation-2',frame_id=frame['frame_id'],owned_frame=deepcopy(frame),
            binding=binding_from_state(state),clock=clock,resolution=deepcopy(frame['resolution']),region='JP',scene=SCENES[role],
            quest_identity=None,controls=[control],purpose=PURPOSES[role],list_generation=generation,production_accepted=False,
            source_evidence=source,native_projection_pins=source_pins,home_report=report,reader_pins=pins,
            readonly_projection_timing=timing)
        if role in SCROLL_ROLES:gesture_point(value,control['binding'],role)
        else:
            from execution_native import control_point
            require(report.get('target_entry',{}).get('status')=='candidate' and
                report['target_entry'].get('kind')==('crown_class_selection_entry' if role==CROWN_ROLE else 'main_interlude_list_entry'),
                'current_main_interlude_title_required')
            require(not control.get('gesture'),'home_entry_tap_only')
            control_point(value,role,control['binding'])
        runtime.validate_frame(frame);check(runtime,role);runtime._pin_native(value)
        return value


def load_reader(role=ROLE):
    require(role in ROLES,'home_navigation_leaf_unsupported')
    path=APP/{ROLE:'home_navigation_reader01.json',OPEN_ROLE:'home_interlude_reader01.json',LIST_ROLE:'main_interlude_reader01.json',CROWN_ROLE:'home_crown_reader01.json'}[role]
    require(path.is_file(),'home_navigation03_fixed_reader_not_delivered')
    pins=json.loads(path.read_bytes())
    require(set(pins)=={'module','class','code_sha256','assets_path','assets_sha256'} and
        pins['module'].isidentifier(),'home_reader_pin_shape')
    if role==LIST_ROLE:
        require(pins['module'] in MAIN_READER_VERSIONS and pins['class']=='MainInterludeList03',
            'main_interlude_fixed_reader_required')
    source=APP/(pins['module']+'.py');assets=(APP/pins['assets_path']).resolve()
    require(assets.is_relative_to(APP) and hashlib.sha256(source.read_bytes()).hexdigest()==pins['code_sha256'] and
        hashlib.sha256(assets.read_bytes()).hexdigest()==pins['assets_sha256'],'home_reader_fixed_pins_changed')
    key=pins['code_sha256']+pins['assets_sha256']
    if key not in _READERS:_READERS[key]=getattr(importlib.import_module(pins['module']),pins['class'])()
    return _READERS[key],pins


def transition_report(source,frame,*,kind='waxing_moon_login_bonus'):
    """The positive next page is required; disappearance alone is insufficient."""
    from login_interruption01 import load_reader as notice_reader,pixel_report as notice_report
    reader,pins=load_reader()
    before,before_pins=notice_reader(kind)
    prior=notice_report(before,source)
    report=pixel_report(reader,frame);current=report['raw_report']
    module=importlib.import_module(pins['module'])
    transition=module.waxing_to_home_candidate(prior['raw_report'],current,kind=kind)
    return dict(report,transition=transition,before_report=prior,before_reader_pins=before_pins),pins


def load_scroll_verifier():
    path=APP/'home_scroll_verifier01.json'
    require(path.is_file(),'home_scroll03_fixed_verifier_not_delivered')
    pins=json.loads(path.read_bytes())
    require(set(pins)=={'module','function','code_sha256'} and pins['module'].isidentifier() and
        pins['function'].isidentifier(),'home_scroll_verifier_pin_shape')
    require(hashlib.sha256((APP/(pins['module']+'.py')).read_bytes()).hexdigest()==pins['code_sha256'],
        'home_scroll_verifier_fixed_pin_changed')
    return getattr(importlib.import_module(pins['module']),pins['function']),pins


def scroll_report(source,frame):
    reader,pins=load_reader();fn,verifier_pins=load_scroll_verifier()
    transition=fn(source['original_path'],frame['original_path'],before_frame_id=source['frame_id'],after_frame_id=frame['frame_id'])
    before=report_fields(transition.get('before') or {},source);after=report_fields(transition.get('after') or {},frame)
    transition=dict(transition,before_frame_sha256=before['source_png_sha256'],after_frame_sha256=after['source_png_sha256'])
    return dict(after,transition=transition,before_report=before),dict(reader=pins,scroll_verifier=verifier_pins)


def main_report_fields(raw,frame):
    require(raw.get('version') in MAIN_READER_VERSIONS.values() and raw.get('resolution')==frame['resolution'] and
        raw.get('frame_sha256')==frame['sha256'] and raw.get('frame_id')==frame['frame_id'],
        'main_interlude_current_reader_pixels_unbound')
    anchors=raw.get('list_anchors') or {};rois=raw.get('stable_ui_rois_original_xywh') or {}
    scene_roi=rois.get('close') if all(anchors.get(k,{}).get('present') is True for k in ('close','menu')) and len(raw.get('list_headings',[]))>=2 else None
    viewport=(raw.get('list_viewport') or {}).get('original_xywh') if raw.get('scrollbar',{}).get('status')=='candidate' else None
    return dict(source_png_sha256=raw['frame_sha256'],scene=raw.get('scene'),raw_report=raw,evidence={
        'scene':dict(current_png_sha256=raw['frame_sha256'],roi=scene_roi,method='03_close_menu_multiple_current_Main_Interlude_labels'),
        'navigation_list':dict(current_png_sha256=raw['frame_sha256'],roi=viewport,method='03_current_list_viewport_and_unique_scrollbar')})


def load_main_scroll_verifier():
    path=APP/'main_interlude_scroll_verifier01.json'
    require(path.is_file(),'main_interlude_scroll_fixed_verifier_not_delivered')
    pins=json.loads(path.read_bytes())
    require(set(pins)=={'module','function','code_sha256'} and pins['module'].isidentifier() and pins['function'].isidentifier(),
        'main_interlude_scroll_pin_shape')
    require(hashlib.sha256((APP/(pins['module']+'.py')).read_bytes()).hexdigest()==pins['code_sha256'],
        'main_interlude_scroll_pin_changed')
    return getattr(importlib.import_module(pins['module']),pins['function']),pins


def navigation_report(source,frame,kind):
    require(kind in NAV_REVIEWS,'navigation_review_unsupported')
    if kind=='crown_open':
        from home_crown03_v1 import transition_report as crown_transition
        reader,pins=load_reader(CROWN_ROLE)
        return crown_transition(reader,source,frame),pins
    reader,pins=load_reader(LIST_ROLE)
    if kind=='main_interlude_open':
        before,bp=load_reader(OPEN_ROLE);old=before.analyze(source['original_path'],frame_id=source['frame_id'])
        require(old.get('frame_sha256')==source['sha256'],'interlude_source_changed')
        raw=reader.analyze(frame['original_path'],frame_id=frame['frame_id'])
        transition=importlib.import_module(pins['module']).home_to_main_interlude_candidate(old,raw)
        return dict(main_report_fields(raw,frame),transition=transition,before_report=old),dict(reader=pins,before_reader=bp)
    fn,fp=load_main_scroll_verifier()
    require(fp['module']==pins['module'].replace('_list03_','_scroll03_'),
        'main_interlude_reader_motion_version_mismatch')
    transition=fn(source['original_path'],frame['original_path'],before_frame_id=source['frame_id'],after_frame_id=frame['frame_id'])
    before=main_report_fields(transition.get('before') or {},source);after=main_report_fields(transition.get('after') or {},frame)
    transition=dict(transition,before_frame_sha256=before['source_png_sha256'],after_frame_sha256=after['source_png_sha256'])
    return dict(after,transition=transition,before_report=before),dict(reader=pins,scroll_verifier=fp)


def verified_home_checkpoint(entry):
    return _root_home_checkpoint(entry) and entry.get('navigation_checkpoint',{}).get('scene','home')=='home'


def verified_page_checkpoint(entry,scene):
    if scene=='home':return verified_home_checkpoint(entry)
    if scene=='crown_class_selection':
        proof=entry.get('navigation_checkpoint') or {};action=proof.get('action') or {}
        return (_root_home_checkpoint(entry) and proof.get('scene')==scene and bool(proof.get('review_sha256')) and
            proof.get('team_confirm_verified') is False and proof.get('old_support_valid') is False and
            action.get('kind')==CROWN_ROLE and action.get('dispatch_state')=='awaiting_effect')
    if scene!='main_interlude_list':return False
    proof=entry.get('navigation_checkpoint') or {};action=proof.get('action') or {}
    return (_root_home_checkpoint(entry) and proof.get('scene')==scene and bool(proof.get('review_sha256')) and
        proof.get('team_confirm_verified') is False and proof.get('old_support_valid') is False and
        action.get('kind') in (OPEN_ROLE,LIST_ROLE) and action.get('dispatch_state')=='awaiting_effect')


def _root_home_checkpoint(entry):
    from notice_contract01 import home_notice_pair
    proof=entry.get('home_checkpoint') or {};action=proof.get('action') or {}
    return (entry.get('phase')=='entry_interrupted' and entry.get('current_notice_kind') is None and
        home_notice_pair(entry,action) and
        proof.get('scene')=='home' and bool(proof.get('review_sha256')) and
        proof.get('team_confirm_verified') is False and proof.get('old_support_valid') is False and
        action.get('kind')=='dismiss_login_bonus' and action.get('dispatch_state')=='awaiting_effect')
