"""Audit an already committed local formation effect in the ORIGINAL journals.

No capture, input, visual reclassification, time renewal, STOP removal or new
cursor. The original 06 continuation consumes the resulting immutable receipt.
"""
from copy import deepcopy
import hashlib,json
from pathlib import Path
from execution_native import require
from execution_pages import digest
from execution_timing import valid_clock,CLOCK

CONTRACT='owned_live_formation_checkpoint_v1'
VERSION='entry-live-audit01-20261104-2'

def replay_confirmation_candidate(previous_png,current_png):
    """Fixed 03 v3 offline consumer, independent of historical effect audit.

    A pixel candidate never registers an effect or supplies a runtime scope.
    """
    app=Path(__file__).resolve().parent
    pins={'team_formation03_v3.py':'ca8c355ef004a1520bd094ea7fb91f22de10acf799bd4c7b7c7195d6021cd591',
        'recognition/team_formation03_v3/manifest.json':'011b5a4b8e200ed2be81b7eb253bb48f87665523928011aeae7406fca20321d5'}
    require(all(hashlib.sha256((app/p).read_bytes()).hexdigest()==h for p,h in pins.items()),
        'offline_confirmation03_fixed_pin_changed')
    from team_formation03_v3 import FormationNavigation03
    report=FormationNavigation03().analyze(current_png,previous_path=previous_png)
    return dict(version=VERSION,status='independent_offline_candidate',reader_pins=pins,report=report,
        current_scene=None,current_clock=None,execution_eligible=False,device_dispatch=False)

def audit_saved_formation(directory,*,s0_history=False):
    """Public historical audit. SQLite is mode=ro; no service/Store constructor.

    This does not register a checkpoint or grant input. The formal06 public
    registration adapter re-audits under its original ownership lock.
    """
    import sqlite3
    from contextlib import contextmanager
    from execution_plan import PlanBridge
    class ReadOnlyStore:
        def __init__(self,path):
            self.directory=Path(path).resolve();self.stop_file=self.directory/'STOP'
        @contextmanager
        def connect(self):
            db=sqlite3.connect((self.directory/'bridge.sqlite3').as_uri()+'?mode=ro',uri=True)
            try:
                db.execute('PRAGMA query_only=ON');yield db
            finally:db.close()
        def state(self,db):return json.loads(db.execute('SELECT body FROM state WHERE id=1').fetchone()[0])
    bridge=object.__new__(PlanBridge);bridge.store=ReadOnlyStore(directory)
    proof=audit(bridge,s0_history=s0_history)
    return dict(version=VERSION,status='historical_effect_audited',proof=proof,
        current_scene=None,current_authorization=None,device_dispatch=False,
        registration_supported=True,registration_contract=CONTRACT,
        registration_api='TaskService.request_committed_entry_effect_reconciliation',
        registration_performed=False,blockers=[])

def replay_b1_source(directory,action,frame,proof):
    from io import BytesIO
    from PIL import Image
    from historical_sources01 import team_native_projection03_v1 as archive
    version='ea6bc3b273e937475dafb606eebf442aa1143c7c8fa9950a262122888a321e93'
    require(hashlib.sha256(str(directory.name).encode()).hexdigest()=='620dd57af1e4bf7b7f2899d62f3ace99a049e115cc544af77f02c5138f22de02' and
        hashlib.sha256(str(action.get('action_id')).encode()).hexdigest()=='2676d5c338f7f820d547ba20f3b6c05fae7fef8f8ab22712b2efeebb6e3b7251' and action.get('kind')=='team_swap_slots' and
        hashlib.sha256(str(frame.get('frame_id')).encode()).hexdigest()=='9f2a3e961731e4e782a1a904a3b96c930c3e573628ede7902a685888a030752a' and
        frame.get('sha256')=='708ce3e458a6f2248cf8ad4ff6720fe381f60473f0035e78ca57f596c6b77aa1' and
        frame['task_binding']['quest_attempt_id']==action['context']['quest_attempt_id'] and hashlib.sha256(str(action['context']['quest_attempt_id']).encode()).hexdigest()=='6ac4cdd1e77785684da43dcb3868fee5f22515a1af1efa702e5f7e81bb2b4e55' and
        proof.get('verifier_sha256')==version==hashlib.sha256(Path(archive.__file__).read_bytes()).hexdigest(),
        'B1_historical_source_binding_changed')
    p=frame.get('capture_provenance') or {}
    require(p.get('sdk_request_id') and proof.get('accepted') is False,'B1_capture_provenance_required')
    events=[json.loads(v) for v in (directory/'owner01/events.jsonl').read_bytes().splitlines()]
    require(all(e['session_id']==frame['device_session_id'] for e in events),'B1_capture_session_changed')
    def one(kind,key=None):
        matches=[(i,e) for i,e in enumerate(events) if e['event']==kind and
            (key is None or e[key]['request_id']==p['sdk_request_id'])]
        require(len(matches)==1,'B1_capture_record_missing:'+kind)
        return matches[0]
    a,worker=one('native_capture_leaf_connected');b,session=one('connected')
    c,requested=one('native_capture_leaf_requested','request');d,returned=one('native_capture_leaf_returned','reply')
    z,closed=one('native_capture_leaf_closed');reply=returned['reply']
    require(a<=b<c<d<z and session['owner']==frame['owner'] and session['binding']==frame['binding'] and
        worker['worker_pid']==requested['worker_pid']==closed['worker_pid'] and requested['request']['op']=='capture' and
        requested['request']['raw_path']==reply['raw_path']==p['raw_original_path'] and
        reply['raw_sha256']==p['raw_sha256'] and reply['captured']==p['sdk_capture_clock'] and
        requested['request']['display']==reply['display']==p['sdk_display_id'] and reply['resolution']==frame['resolution'],
        'B1_capture_return_changed')
    config=json.loads((directory/'owner-scope.json').read_bytes())['device_config']
    require(config['instance']==frame['binding']['instance'] and Path(frame['original_path']).parent==directory/'owner01',
        'B1_capture_instance_changed')
    # Historical receipt audit. Authenticate the worker metadata in the
    # journal whose bytes the original registered audit covers. A DLL now
    # installed at the old filename is not evidence of the old binary.
    meta=worker['metadata']
    dll=Path(config['install'])/'nx_device/12.0/shell/sdk/external_renderer_ipc.dll'
    require(str(dll.resolve())==meta['dll']==p['dll'] and meta['dll_sha256']==p['dll_sha256'] and
        meta['abi_source']==p['abi_source'] and frame['source']==archive.SOURCE and
        frame['capture_encoding']==archive.ENCODING and p['original_adb_png'] is False and
        p['png_hash_domain']==frame['png_hash_domain']==archive.PNG_DOMAIN and
        p['raw_hash_domain']=='original_MuMu_SDK_buffer_bytes_sha256' and
        p['conversion']=='bottom_up_RGBA_to_top_down_RGB_no_resize' and
        Path(p['raw_original_path']).parent==directory/'owner01','B1_historical_worker_source_changed')
    w,h=frame['resolution'];raw=Path(p['raw_original_path']).read_bytes()
    require(type(w) is int and type(h) is int and 0<w<=4096 and 0<h<=4096 and
        len(raw)==p['raw_bytes']==w*h*4 and p['row_bytes']==w*4 and archive.sha(raw)==p['raw_sha256'],
        'B1_historical_raw_changed')
    rgb=Image.frombytes('RGBA',(w,h),raw,'raw','RGBA',0,-1).convert('RGB').tobytes()
    png=Path(frame['original_path']).read_bytes()
    with Image.open(BytesIO(png)) as im:
        require(im.format=='PNG' and im.size==(w,h) and im.convert('RGB').tobytes()==rgb and
            archive.sha(rgb)==p['decoded_RGB_sha256'] and archive.sha(png)==frame['sha256'],'B1_historical_pixels_changed')
    clocks=[frame['capture_started'],p['sdk_capture_clock']['started'],p['sdk_capture_clock']['completed'],frame['capture_completed']]
    require(all(valid_clock(c) and all(c[k]==clocks[0][k] for k in CLOCK) for c in clocks) and
        all(a['now_ms']<=b['now_ms'] for a,b in zip(clocks,clocks[1:])),'B1_sdk_clock_changed')
    require(proof.get('evidence')==dict(source=archive.SOURCE,capture_encoding=archive.ENCODING,
        png_hash_domain=archive.PNG_DOMAIN,capture_provenance=p,original_sha256=frame['sha256'],
        byte_conversion_verified=True,visual_semantics_verified=False),'B1_replayed_source_changed')
    return version

def audit(bridge,state=None,entry=None,*,s0_history=False):
    with bridge.store.connect() as db:
        s=deepcopy(state) if state is not None else bridge.store.state(db)
        journal=[json.loads(x[0]) for x in db.execute('SELECT body FROM events')]
    bridge._check_plan(s)
    require(s.get('task_id')==bridge.store.directory.name,'live_effect_task_directory_changed')
    require(bridge.store.stop_file.exists() and s['phase']=='stopped' and not s.get('pending_operation') and
        not s.get('owned_runtime',{}).get('pending'),'live_effect_requires_released_stopped_task')
    path=Path(s['entry_session_path'])/'state.json';original=json.loads(path.read_bytes())
    entry=deepcopy(entry) if entry is not None else original
    require(entry==original and not entry.get('pending'),'live_effect_entry_changed_or_pending')
    row=s.get('local_execution_receipt') or {};action=row.get('action') or {};kind=action.get('kind')
    require(row.get('event')=='team_formation_effect_verified' and row.get('effect_verified') is True and
        kind in ('team_swap_slots','team_confirm_formation') and action.get('dispatch_state')=='awaiting_effect',
        'live_formation_effect_receipt_required')
    recorded=[e for e in journal if e.get('event')=='team_formation_effect_verified' and
        e.get('action',{}).get('action_id')==action['action_id']]
    require(len(recorded)==1 and all(recorded[0].get(k)==v for k,v in row.items() if k!='clock'),
        'live_effect_original_journal_required')
    frame=row['frame'];clocks=[frame['capture_started'],frame['consumer_readable'],row['clock']]
    require(action.get('context')==entry['context'] and
        frame['runtime_event']['party_generation']==s['party_generation']==entry['context']['identity_generation'] and
        frame['runtime_event']['card_generation']==s['card_generation'], 'live_effect_generation_changed')
    require(all(valid_clock(c) and all(c[k]==clocks[0][k] for k in CLOCK) for c in clocks) and
        clocks[0]['now_ms']<=clocks[1]['now_ms']<=clocks[2]['now_ms']<=clocks[0]['now_ms']+1500,
        'live_effect_was_not_fresh_at_commit')
    require(s['mode']=='supervised_trial' and s['owned_runtime'].get('mode')=='production' and
        frame.get('evidence_level')=='supervised_host' and
        frame['task_binding']=={k:s[k] for k in ('session_id','plan_sha256','quest_attempt_id')} and
        frame['owner']==s['owned_runtime']['owner'],'live_effect_real_owner_binding_required')
    require(entry['last_frame_ms']==frame['capture_started']['now_ms'] and frame['frame_id'] in entry['seen_frames'] and
        row['result']['context']==entry['context'] and row['result']['action'] is None,
        'live_effect_actual_entry_commit_required')
    from home_navigation01 import captured_pixels
    candidate=frame.get('local_pixel_analysis') or {};pins=candidate.get('report',{}).get('reader_pins')
    require(isinstance(pins,dict),'live_effect_original_reader_pins_missing')
    pixels,_=captured_pixels(frame,pins,'after:'+kind)
    require(pixels['frame_sha256']==frame['sha256'] and pixels['scene']==action['after_scene'],
        'live_effect_pixels_changed')
    slots=[dict(slot=x['slot'],svt_id=x['atlas_id'],is_support=x['support']) for x in pixels['slots']]
    from reentry_native import formation_slots
    formation_slots(dict(team_slots=slots),after=True)
    require(slots==entry['observed_formation_slots'],'live_effect_observed_slots_changed')
    png=Path(frame['original_path']);require(png.is_relative_to(bridge.store.directory) and
        hashlib.sha256(png.read_bytes()).hexdigest()==frame['sha256'],'live_effect_original_png_changed')
    sidecar=json.loads(png.with_suffix('.json').read_bytes())
    require(all(frame.get(k)==v for k,v in sidecar.items()),'live_effect_original_sidecar_changed')
    from support_native_overlap01 import source_fields,SOURCE_PIN
    proof=candidate.get('source_proof') or {};p=frame.get('capture_provenance') or {}
    source_pin=replay_b1_source(bridge.store.directory,action,frame,proof) if s0_history else SOURCE_PIN
    require(proof.get('verifier_sha256')==source_pin and proof.get('accepted') is False and
        proof.get('source_fields_sha256')==digest(source_fields(frame)) and
        proof.get('evidence',{}).get('byte_conversion_verified') is True and
        proof['evidence'].get('capture_provenance')==p and
        hashlib.sha256(Path(p['raw_original_path']).read_bytes()).hexdigest()==p['raw_sha256'],
        'live_effect_original_source_proof_changed')
    log=png.parent/'events.jsonl';raw=log.read_bytes();events=[json.loads(x) for x in raw.splitlines()]
    require(events[-1]['event']=='disconnected' and all(e['session_id']==frame['device_session_id'] for e in events) and
        not any(e['event'].startswith('lifecycle_') or e['event'] in ('fault','command_timeout','input_uncertain') for e in events),
        'live_effect_owner_log_not_closed_cleanly')
    calls=[e['sequence'] for e in events if e['event']=='command_requested']
    replies=[e['sequence'] for e in events if e['event']=='command_returned']
    require(len(set(calls))==len(calls) and sorted(calls)==sorted(replies),'live_effect_commands_unresolved')
    trial=s.get('supervised_trial') or {};leaves=trial.get('leaves') or {}
    grant=trial.get('authorization') or {};limits=grant.get('leaf_limits') or {}
    require(grant.get('owner')==frame['owner'] and grant.get('task_binding')==frame['task_binding'] and
        all(type(n)is int and n>=0 and type(limits.get(k))is int and n<=limits[k] for k,n in leaves.items()) and
        type(grant.get('max_inputs'))is int and trial.get('used',-1)<=grant['max_inputs'],
        'live_effect_used_exceeds_original_grant')
    wanted={'team_swap_slots':1} if kind=='team_swap_slots' else leaves
    require(leaves==wanted and (kind=='team_swap_slots' or leaves in
        ({'team_confirm_formation':1},{'team_swap_slots':1,'team_confirm_formation':1})) and
        trial.get('used')==sum(leaves.values()),'live_effect_trial_counts_changed')
    dispatches=[e for e in events if e['event']=='input_dispatch'];returns=[e for e in events if e['event']=='input_return']
    require(len(dispatches)==len(returns)==trial['used'] and
        all(d['clock']['now_ms']<=r['clock']['now_ms'] for d,r in zip(dispatches,returns)) and
        returns[-1]['clock']['now_ms']<frame['capture_started']['now_ms'],
        'live_effect_later_or_unresolved_input')
    verified=deepcopy(entry)
    if kind=='team_swap_slots':require(entry['phase']=='team_preparation','live_drag_checkpoint_phase_changed')
    else:
        commit=(s.get('team_formation_commits') or {}).get(action['action_id']) or {}
        verified=deepcopy(commit.get('verified_checkpoint',{}).get('entry_state'))
        require(commit.get('action')==action and commit.get('stopped_entry_sha256')==digest(entry) and
            commit.get('checkpoint_sha256')==digest(dict(entry_state=verified)) and verified and
            verified['phase']=='team' and verified['context']==entry['context'] and
            all(commit.get(k)==s[k] for k in ('party_generation','card_generation')),
            'live_confirmation_original_generation_commit_required')
    return dict(contract=CONTRACT,action=deepcopy(action),frame=deepcopy(frame),verified_at=deepcopy(row['clock']),
        reader_pins=deepcopy(pins),entry_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        owner_log_sha256=hashlib.sha256(raw).hexdigest(),effect_receipt_sha256=digest(row),
        stop_mtime_ns=bridge.store.stop_file.stat().st_mtime_ns,verified_checkpoint=dict(entry_state=verified),
        input_replayed=False,budget_refunded=False,clock_renewed=False)

def validate_registered(bridge,state,entry,review,commit,receipt):
    proof=audit(bridge,state,entry)
    return compare_registered(proof,review,commit,receipt)

def compare_registered(proof,review,commit,receipt):
    require(commit.get('contract')==CONTRACT and review.get('live_effect_audit')==proof and
        commit.get('after_state')==proof['verified_checkpoint']['entry_state'] and
        receipt.get('verified_checkpoint')==proof['verified_checkpoint'] and
        receipt.get('evidence',{}).get('review_sha256')==review.get('sha256') and
        review.get('sha256')==digest({k:v for k,v in review.items() if k!='sha256'}),
        'live_effect_registered_checkpoint_changed')
    return proof

def register(bridge,request,proof):
    """Persist the audit of an existing effect; does not apply it again."""
    # A caller-built dictionary is not a formal 06 request. The existing public
    # request must be the formal committed-effect06 record, never caller truth.
    from execution_entry_reconcile import original_request
    require(original_request(bridge,request['request_id'])==request,'live_effect_original06_request_required')
    require(request.get('registration_kind')==CONTRACT,'live_effect_formal06_adapter_required')
    with bridge.store.owner(),bridge.store.transaction() as db:
        s=bridge.store.state(db)
        require(audit(bridge,s)==proof and request['stop_mtime_ns']==proof['stop_mtime_ns'],
            'live_effect_changed_before_registration')
        rid=request['request_id'];old=s.get('entry_effect_reconciliations',{}).get(rid)
        if old:
            require(s['entry_selection_reviews'][rid]['request']==request and
                s['entry_selection_reviews'][rid]['live_effect_audit']==proof,'live_effect_registration_conflict')
            return deepcopy(old)
        frame=proof['frame'];review=dict(status='effect_verified',request=deepcopy(request),action=proof['action'],
            evidence_kind='supervised_current_pixels',live_effect_audit=deepcopy(proof),reader_pins=proof['reader_pins'])
        review['sha256']=digest(review)
        commit=dict(status='committed',contract=CONTRACT,review_sha256=review['sha256'],
            after_state=deepcopy(proof['verified_checkpoint']['entry_state']),
            after_digest=digest(proof['verified_checkpoint']['entry_state']))
        receipt=dict(schema='automata-entry-effect-reconciliation01-1',
            **{k:deepcopy(request[k]) for k in ('request_id','action_id','pending_sha256','task_binding','original_pending')},
            outcome='team_preparation_verified',verified_checkpoint=deepcopy(proof['verified_checkpoint']),
            evidence=dict(schema='automata-entry-effect-evidence01-1',source='owned_verified_team_preparation',
                evidence_kind=review['evidence_kind'],owner=frame['owner'],verifier=proof['reader_pins'],
                review_sha256=review['sha256'],device_binding=frame['binding'],
                frames=[dict(original_path=frame['original_path'],sha256=frame['sha256'],frame_id=frame['frame_id'],
                    capture_started=frame['capture_started'],consumer_readable=frame['consumer_readable'],verified_at=proof['verified_at'])]))
        s.setdefault('entry_selection_reviews',{})[rid]=review;s.setdefault('entry_selection_commits',{})[rid]=commit
        s.setdefault('entry_effect_reconciliations',{})[rid]=receipt
        bridge.store.save(db,s);bridge.store.event(db,'already_committed_live_entry_effect_audited',request_id=rid,receipt=receipt)
        return deepcopy(receipt)


def continuation_route(bridge,declared_scene=None):
    """Read-only routing of a declaration; historical config is not current UI."""
    with bridge.store.connect() as db:s=bridge.store.state(db)
    bridge._check_plan(s)
    require(declared_scene in (None,'support_list','team_formation_configuration'),'declared_scene_unsupported')
    if declared_scene=='support_list':
        return dict(status='awaiting_current_scene_reconciliation',route='player_support_restore',
            current_scene=None,declaration_only=True,confirm_allowed=False,device_dispatch=False,
            blocker='current_support_fresh_review_and_budget_reconciliation_required',
            original_api='declare_player_support_restoration -> request_current_support_reconciliation',
            original_contract='committed_swap_player_support_restore_v1',
            consumer_api='capture_current_support_review -> review_selection -> commit_selection',
            continuation_api='create_entry_continuation -> inspect_entry_continuation')
    return dict(status='awaiting_current_scene_reconciliation',route='historical_confirm_only_review',
        current_scene=None,declaration_only=True,confirm_allowed=False,device_dispatch=False,
        blocker='current_owner_ordered_pair_and_scope_required')
