"""Bounded JP battle markers/card-gate candidates. No capture/input/registry edit."""
from copy import deepcopy
from repeat_entry01 import is_entry,is_repeat_select,previous_party,current_party
from io import BytesIO
from pathlib import Path
import hashlib,json,time
import cv2
import numpy as np
from PIL import Image
from alice_t1_vision import Assets,IndependentSkillReader
from fast_cards import FastCardDetector
from t1_pixel_evidence03 import PixelEvidence03
from native_skill_state03 import NativeSkillState03
from support_vision import read_image,score_template,crop
from support_policy import digest
from team_native_projection03_v1 import native_source_evidence

APP=Path(__file__).resolve().parent
VERSION='battle-marker03-1'
ASSETS=APP/'recognition/battle_marker03_v1'
BASE_PINS={
 'alice_t1_vision.py':'e079e1b493de6e4a72b203e8608e25e89e72def773650db4a6e17e2b58402d18',
 'vision03_skill.py':'00d8c20b1ede639ac33d597fafd20581a8bd7a5f31e8c677afd4499ab682e652',
 'support_vision.py':'93cb0a4a8b9ad2253b362aacbd4f6acababc23c61327591a06ae3654ff0b45f4',
 'fast_cards.py':'8a42855056de54ab4ada6d2a2832bf6b161f2c03fdfcbfebd29a1e0ffe8d2453',
 'team_navigation03_v2.py':'bafa23950a875fb93eeac93a9725701d6a462252d8c7bb7a6d414af362f82850',
 'team_native_projection03_v1.py':'591169a29fa29ec17446b2e1c14c0d23f3567f8009656194b4de88b623bb21e9',
 'recognition/alice_t1_v3/manifest.json':'b0a7c819f6bf597ca0f566e81b9e2c2121b18b0680d6ae1f3fcc641adf14f82c'}

def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def check_bases():
    for p,h in BASE_PINS.items():
        if sha(APP/p)!=h:raise ValueError('battle_frozen_dependency_changed:'+p)

class BattleMarker03:
    def __init__(self):
        check_bases();self.assets=Assets();self.skill=IndependentSkillReader(self.assets)
        self.assets_sha256=sha(ASSETS/'manifest.json');self.meta=json.loads((ASSETS/'manifest.json').read_text(encoding='utf-8'))
        if self.meta['base_assets_sha256']!=self.assets.sha256:raise ValueError('battle_base_assets_changed')
        self.native=PixelEvidence03()
        self.native_skills=NativeSkillState03()
        self.names=[]
        for e in self.meta['entries']:
            p=ASSETS/e['file']
            if sha(p)!=e['sha256']:raise ValueError('battle_name_asset_changed')
            self.names.append((e,read_image(p)))
        self.card_page=FastCardDetector(assets=self.assets.folder,bindings=(),workers=1)

    def close(self):self.card_page.close()

    def analyze(self,path,*,frame_id=None,viewport=None):
        started=time.perf_counter();hashed=sha(path)
        with Image.open(BytesIO(Path(path).read_bytes())) as image:
            w,h=image.size;fmt=image.format;v=list(viewport or [0,0,w,h])
            if (len(v)!=4 or any(type(x)is not int for x in v) or not 0<=v[0]<v[2]<=w or not 0<=v[1]<v[3]<=h
                    or abs((v[2]-v[0])/(v[3]-v[1])-16/9)>.012 or v[2]-v[0]<640):raise ValueError('battle_explicit_full_16x9_viewport_required')
            view=image.convert('RGB').crop(v);rgb=np.array(view.resize((1280,720),Image.Resampling.LANCZOS))
        sr=self.skill.predict_path(path,viewport=v,frame_id=frame_id or hashed)
        sx=(v[2]-v[0])/1280;sy=(v[3]-v[1])/720
        def box_original(box):
            return [round(v[0]+box[0]*sx),round(v[1]+box[1]*sy),round(v[0]+box[2]*sx),round(v[1]+box[3]*sy)]
        fronts=[];bgr=cv2.cvtColor(rgb,cv2.COLOR_RGB2BGR)
        for slot in range(1,4):
            roi=[(slot-1)*318,675,318,45]
            hits=[]
            old=self.assets.match(rgb,'ally_name',roi,.92,(.95,1.,1.05))
            if old['ref']:hits.append(dict(old,atlas_id=old['ref'].get('atlas_id'),identity_ambiguity=False))
            for e,ref in self.names:
                hit=score_template(crop(bgr,roi),ref,(.9,.95,1.,1.05,1.1))
                if hit['box']:
                    x,y,bw,bh=hit['box'];hit['box']=[x+roi[0],y+roi[1],bw,bh]
                hits.append(dict(hit,atlas_id=e['atlas_id'],present=True if hit['score']>=.92 else None,
                    identity_ambiguity=e['identity_ambiguity'],reference=e['file']))
            hits.sort(key=lambda q:q['score'],reverse=True);positive=[q for q in hits if q['present'] is True]
            known={q['atlas_id'] for q in positive if q['atlas_id'] is not None}
            ambiguous=any(q['identity_ambiguity'] for q in positive)
            identity=next(iter(known)) if len(known)==1 and not ambiguous else None
            best=positive[0] if positive else hits[0]
            bb=best.get('box');original=box_original([bb[0],bb[1],bb[0]+bb[2],bb[1]+bb[3]]) if bb else None
            fronts.append(dict(front_slot=slot,appearance_atlas_id=identity,runtime_member_id=None,
                status='candidate' if identity is not None else 'unknown',roi_original_xyxy=original,
                reason='positive_unique_name_appearance_only' if identity else 'nonunique_name_or_no_supported_reference',
                hit=best,supported_unique_name_ids=sorted({505500}|{e['atlas_id'] for e in self.meta['entries'] if e['atlas_id'] is not None}),
                native_name_layout_acceptance='not_yet_tested',accepted=False))
        ids=[r['appearance_atlas_id'] for r in fronts if r['appearance_atlas_id'] is not None]
        for r in fronts:
            if r['appearance_atlas_id'] is not None and ids.count(r['appearance_atlas_id'])>1:
                r.update(appearance_atlas_id=None,status='unknown',reason='duplicate_appearance_cannot_bind_same_named_members')
        scene={'battle_skill_page':'battle_attack_marker','command_cards':'battle_cards'}.get(sr['scene'])
        battle_context=dict(wave=sr['wave'],turn=sr['turn']);native=None
        if [w,h]==[2560,1440] and v==[0,0,w,h]:
            native=self.native.read(path,stage='battle',frame_id=frame_id or hashed,context={})
            values=native['values']
            complete=(values.get('scene')=='battle_attack_marker' and values.get('battle.attack.control') is True and
                all(type(values.get('battle.'+key))is int and values['battle.'+key]>0 for key in ('wave','turn')) and
                all(type(values.get(f'ally.{slot}.atlas_id'))is int and
                    fronts[slot-1]['appearance_atlas_id']==values[f'ally.{slot}.atlas_id'] for slot in (1,2,3)))
            if complete:
                if (scene not in (None,'battle_attack_marker') or any(battle_context[key] not in (None,values['battle.'+key]) for key in ('wave','turn'))):
                    raise ValueError('native_battle_context_conflicts_with_original_markers')
                scene=values['scene'];battle_context={key:values['battle.'+key] for key in ('wave','turn')}
        # Existing five-color page detector corroborates Back without allocating
        # owners, entities or selectable states. This does not accept a card gate.
        cards=self.card_page.predict(view)
        if cards.get('card_page_candidate') and len(cards.get('cards',[]))==5 and all(c['color'] in ('B','A','Q') for c in cards['cards']):
            if scene=='battle_attack_marker':scene=None
            else:scene='battle_cards'
            back=sr['diagnostics']['markers']['back']
            if back['score']>=.70:back.update(present=True,threshold=.70,corroboration='existing_fast_page_plus_five_color_ribbons')
        controls=[];control_diagnostics={}
        for role,key,wanted in [('inspect_cards','attack','battle_attack_marker'),('back_from_cards','back','battle_cards')]:
            marker=deepcopy(sr['diagnostics']['markers'][key]);box=marker.get('box');error=None
            if box:
                x,y,x2,y2=box;sample=rgb[y:y2,x:x2]
                ref=cv2.resize(self.skill.templates[key],(x2-x,y2-y),interpolation=cv2.INTER_AREA)
                error=float(np.abs(sample.astype('float32')-ref.astype('float32')).mean())
            # Exact scene/positive reference appearance and undimmed color are
            # required. Missing markers never mean disabled=False or enabled=True.
            enabled=True if scene==wanted and marker['present'] is True and error is not None and error<=30 else None
            control_diagnostics[role]=dict(marker=marker,color_error=error,enabled_candidate=enabled,
                reason='positive_current_template_and_undimmed_color' if enabled else 'scene_marker_or_enabled_appearance_unknown')
            if enabled:
                rect=box_original(box)
                controls.append(dict(role=role,binding={'purpose':'card_gate'},frame_id=frame_id or hashed,
                    evidence_id=digest(dict(frame=hashed,role=role,rect=rect,assets=self.assets_sha256)),
                    rect=rect,enabled=True,accepted=False,enabled_evidence=deepcopy(control_diagnostics[role])))
        value=dict(version=VERSION,frame_id=frame_id or hashed,frame_sha256=hashed,resolution=[w,h],file_format=fmt,
            source_path=str(Path(path).resolve()),viewport_xyxy=v,base_assets_sha256=self.assets.sha256,assets_sha256=self.assets_sha256,
            scene=scene,battle_context=battle_context,front_appearances=fronts,native_context=native,
            card_page_corroboration=dict(page_score=cards.get('page_score'),colors=[c['color'] for c in cards.get('cards',[])],owners=None,selectable=None),
            controls=controls,control_diagnostics=control_diagnostics,skill_page=sr,
            party_slots=None,front=None,accepted=False,production_accepted=False,device_dispatch=False,
            unsupported=['current_native_layout_acceptance','card_owner_selectability','skills_targets_effects',
                'back_action_continuity_after_inspect'],
            source_calibration_only=True,independent_tests=0)
        if [w,h]==[2560,1440] and v==[0,0,w,h] and scene=='battle_attack_marker':
            value['native_skill_state']=self.native_skills.analyze_rgb(np.array(view),
                frame_id=frame_id or hashed,frame_sha256=hashed,page_visible=True)
        if sha(path)!=hashed:raise ValueError('battle_source_mutated')
        value['algorithm_ms']=(time.perf_counter()-started)*1000
        return value

def _bind_six_observed_members(team_report,battle_report,plan):
    """Internal semantic join only; callers cannot pass this to the projector."""
    rows=team_report.get('slots',[]);fronts=battle_report['front_appearances'];members=plan['party']
    count=len(members)
    if count==3:rows=[r for r in rows if r.get('slot') in (1,2,3)]
    if count not in (3,6) or team_report.get('scene')!='team_confirmation' or len(rows)!=count or sorted(r.get('slot',0) for r in rows)!=list(range(1,count+1)):
        raise ValueError('original_complete_six_team_pixels_required')
    party={};atlas={}
    for row in rows:
        matches=[m for m in members if (m.get('data_ref') or {}).get('svt_id')==row.get('atlas_id') and row.get('atlas_id') is not None]
        if len(matches)!=1 or matches[0]['party_member_id'] in party:raise ValueError('team_identity_unknown_duplicate_or_unmapped')
        member=matches[0]['party_member_id'];party[member]=row['slot'];atlas[row['slot']]=row['atlas_id']
    if len(fronts)!=3 or sorted(f['front_slot'] for f in fronts)!=[1,2,3]:raise ValueError('three_current_front_appearances_required')
    if any(f['appearance_atlas_id'] is None or f['appearance_atlas_id']!=atlas[f['front_slot']] for f in fronts):
        raise ValueError('current_front_unknown_changed_or_conflicting')
    return party

def original_team_continuity(runtime,frame,report,*,source_directory=None,restored_process=None):
    """Read the actual enter_quest intent/return and its source pixels, no dict API."""
    state=runtime._check();entry=getattr(runtime,'entry_session',None)
    directory=Path(state.get('entry_session_path','')).resolve()
    if entry is not None:directory=Path(entry.directory).resolve()
    from execution_entry_reconcile import completed_enter_proof,load_reader
    completed=completed_enter_proof(state)
    base=runtime.bridge.store.directory.resolve()
    if completed:
        name=completed['source_entry_name'];task=completed['source_task_id']
        if Path(name).name!=name or Path(task).name!=task:raise ValueError('completed_enter_source_path_invalid')
        base=base.parent/task;directory=base/name
        source_directory=Path(completed['selection_frame']['original_path']).parent
    if not directory.is_relative_to(base):raise ValueError('original_entry_directory_required')
    source_directory=runtime.session.directory if source_directory is None else Path(source_directory).resolve()
    if not source_directory.is_relative_to(base):raise ValueError('original_enter_source_directory_required')
    path=directory/'events.jsonl'
    if not path.is_file() or path.stat().st_size>8*1024*1024:raise ValueError('original_entry_events_missing_or_oversized')
    raw=path.read_bytes();events=[json.loads(s) for s in raw.decode('utf-8').splitlines() if s]
    intents=[(i,e['action']) for i,e in enumerate(events) if e.get('event')=='dispatch_intent' and is_entry(e.get('action'))]
    if not intents:raise ValueError('original_enter_quest_intent_required')
    index,action=intents[-1];aid=action['action_id']
    if completed and (aid!=completed['action']['action_id'] or
            hashlib.sha256(raw).hexdigest()!=completed['report']['party_continuity']['events_sha256']):
        raise ValueError('completed_enter_original_events_changed')
    receipts=[e for e in events[index+1:] if e.get('event')=='dispatch_returned_effect_unverified' and e.get('action_id')==aid and e.get('receipt',{}).get('actual_device_dispatch') is True]
    if len(receipts)!=1:raise ValueError('original_enter_quest_return_required')
    if state.get('cursor')!=0 or state.get('used_actions'):raise ValueError('initial_battle_continuity_only_no_prior_actions')
    if report['battle_context']!={'wave':1,'turn':1}:raise ValueError('initial_battle_wave_turn_unknown')
    context=action.get('context',{})
    if context.get('run_id')!=state['session_id']:raise ValueError('original_entry_session_changed')
    if context.get('quest_attempt_id')!=state['quest_attempt_id']:
        born_events=events[index+1:]
        if completed:
            born_events=[json.loads(s) for s in (Path(state['entry_session_path'])/'events.jsonl').read_bytes().splitlines()]
        births=[e for e in born_events if e.get('event')=='new_attempt' and e.get('context',{}).get('quest_attempt_id')==state['quest_attempt_id']]
        if len(births)!=1 or births[0]['context'].get('identity_generation')!=state['party_generation']:
            raise ValueError('original_new_attempt_link_required')
    name=action['frame_id']
    if Path(name).name!=name:raise ValueError('original_enter_frame_name_invalid')
    source_path=source_directory/(name+'.json')
    before_bytes=source_path.read_bytes();before=json.loads(before_bytes)
    if (before['frame_id']!=name or before['capture_started']['now_ms']!=action['captured_ms'] or
        Path(before['original_path']).resolve()!=source_path.with_suffix('.png').resolve()):raise ValueError('original_enter_team_frame_unbound')
    keys=('instance','serial','instance_identity','android_boot_id','package','app_pids','logical_display_id','physical_display_id')
    if completed:
        restored_process=completed['report']['party_continuity'].get('restored_process')
    if restored_process is None:
        if any(before['binding'][k]!=frame['binding'][k] for k in keys):raise ValueError('entry_battle_device_or_lifecycle_changed')
    else:
        from execution_entry_reconcile import same_review_binding
        if (aid!=restored_process['action_id'] or action['context']['quest_attempt_id']!=restored_process['quest_attempt_id']
                or action['kind']!='enter_quest' or not same_review_binding(before['binding'],frame['binding'],restored_process)):
            raise ValueError('restored_entry_device_or_action_changed')
    if any(before['capture_started'][k]!=frame['capture_started'][k] for k in ('host_id','boot_id','domain_id','source','unit')):
        raise ValueError('entry_battle_clock_domain_changed')
    if not before['capture_started']['now_ms']<=action['dispatch_ms']<frame['capture_started']['now_ms']:
        raise ValueError('entry_battle_frame_order_invalid')
    owner_path=source_directory/'events.jsonl'
    if not owner_path.is_file() or owner_path.stat().st_size>8*1024*1024:raise ValueError('original_enter_owner_events_required')
    owner_raw=owner_path.read_bytes();owner_events=[json.loads(s) for s in owner_raw.decode('utf-8').splitlines() if s]
    if completed and hashlib.sha256(owner_raw).hexdigest()!=completed['report']['party_continuity']['owner_events_sha256']:
        raise ValueError('completed_enter_original_owner_log_changed')
    if source_directory!=runtime.session.directory:
        current=[json.loads(s) for s in (runtime.session.directory/'events.jsonl').read_bytes().splitlines()]
        if any(e.get('event','').startswith('input_') for e in current):
            raise ValueError('continued_enter_intervening_input')
    start,end=before['capture_started']['now_ms'],frame['capture_started']['now_ms']
    dispatch=[e for e in owner_events if e.get('event')=='input_dispatch' and start<=e.get('clock',{}).get('now_ms',-1)<end]
    returns=[e for e in owner_events if e.get('event')=='input_return' and start<=e.get('clock',{}).get('now_ms',-1)<end]
    if len(dispatch)!=1 or len(returns)!=1:raise ValueError('initial_enter_only_no_intervening_input_or_missing_return')
    if dispatch[0].get('actual_device_dispatch') is not True or any(
            e.get('event')=='input_uncertain' and start<=e.get('clock',{}).get('now_ms',-1)<end for e in owner_events):
        raise ValueError('original_enter_dispatch_unverified_or_uncertain')
    clocks=[dispatch[0]['clock'],returns[0]['clock']]
    if any(c.get(k)!=frame['capture_started'][k] for c in clocks for k in ('host_id','boot_id','domain_id','source','unit')):
        raise ValueError('original_enter_receipt_clock_domain_changed')
    if not action['dispatch_ms']<=clocks[0]['now_ms']<=clocks[1]['now_ms']<end:
        raise ValueError('original_enter_return_order_invalid')
    proof=native_source_evidence(runtime.session,before)
    if is_repeat_select(action):
        baseline=state.get('entry_effect_baselines',{}).get(aid) or {}
        facts=baseline.get('payload',{}).get('repeat_entry')
        if facts!=previous_party(runtime.bridge,entry.state):raise ValueError('repeat_original_party_changed')
        keys=('instance','serial','instance_identity','android_boot_id','package','app_pids','logical_display_id','physical_display_id')
        if any(facts['device'][k]!=frame['binding'][k] for k in keys):raise ValueError('repeat_previous_game_session_changed')
        party=current_party(facts,report,state['handoff']['plan'])
        if path.read_bytes()!=raw or owner_path.read_bytes()!=owner_raw or source_path.read_bytes()!=before_bytes:
            raise ValueError('entry_continuity_events_or_source_changed')
        return dict(party_slots=party,front=party,repeat_entry=facts,source_support_frame=before,
            source_proof=proof,enter_action=action,receipt=receipts[0],events_sha256=hashlib.sha256(raw).hexdigest(),
            owner_events_sha256=hashlib.sha256(owner_raw).hexdigest(),
            identity_basis='previous_completed_entry_and_current_three_fronts',current_team_pixels=False)
    if completed:
        # Already committed entry evidence is historical Team identity. Current
        # source bytes, journals and the three visible fronts are still checked.
        team=deepcopy(completed['report']['party_continuity']['source_team_report'])
    elif aid in state.get('entry_effect_baselines',{}):
        # The same owner's enter prestate already contains this exact Team
        # analysis. Reuse that historical fact; source/journal and current
        # visible fronts are still checked in this call.
        from execution_pages import digest
        baseline=state['entry_effect_baselines'][aid];payload=baseline['payload']
        observed=payload['observation']
        if (baseline.get('status')!='pre_dispatch_not_effect' or baseline.get('sha256')!=digest(payload) or
                payload['action']!=action or observed.get('native_evidence_kind')!='supervised_owned' or
                observed.get('scene')!='team_confirmation' or observed.get('frame_id')!=before['frame_id'] or
                observed.get('owned_frame',{}).get('sha256')!=before['sha256']):
            raise ValueError('original_enter_team_baseline_changed')
        team=deepcopy(observed['team_report'])
    else:
        team_reader,_=load_reader('select_support')
        team=team_reader.analyze(before['original_path'])
    if team['frame_sha256']!=before['sha256']:raise ValueError('entry_team_original_pixels_changed')
    party=_bind_six_observed_members(team,report,state['handoff']['plan'])
    if (path.read_bytes()!=raw or owner_path.read_bytes()!=owner_raw or source_path.read_bytes()!=before_bytes):
        raise ValueError('entry_continuity_events_or_source_changed')
    return dict(party_slots=party,front={k:v for k,v in party.items() if v<=3},source_team_report=team,
        source_proof=proof,enter_action=action,receipt=receipts[0],events_sha256=hashlib.sha256(raw).hexdigest(),
        owner_events_sha256=hashlib.sha256(owner_raw).hexdigest(),**({'restored_process':deepcopy(restored_process)} if restored_process else {}),
        rear_identity_basis='original_six_team_pixels_plus_enter_receipt_and_current_three_fronts_not_current_rear_pixels')

def project_native_battle_marker(runtime,frame,reader,*,expected_code_sha256,expected_assets_sha256,role=None):
    """Diagnostic returns are unpinned. Only a complete exact card-gate leaf pins."""
    from native_observation import binding_from_state
    from execution_trial import check
    with runtime.session.mutex:
        png=runtime.validate_frame(frame);state=deepcopy(runtime._check());event=deepcopy(runtime.event);check(runtime)
        if (runtime.mode!='production' or type(reader) is not BattleMarker03 or sha(__file__)!=expected_code_sha256 or
                reader.assets_sha256!=expected_assets_sha256):raise ValueError('fixed_battle_marker_producer_required')
        check_bases();source=native_source_evidence(runtime.session,frame,png)
        report=reader.analyze(frame['original_path'],frame_id=frame['frame_id'])
        if report['frame_sha256']!=frame['sha256'] or report['resolution']!=frame['resolution']:raise ValueError('battle_owned_pixels_unbound')
        continuity=None;unknown=None
        try:continuity=original_team_continuity(runtime,frame,report)
        except (ValueError,KeyError,OSError) as exc:unknown=str(exc)
        clock={k:frame['capture_started'][k] for k in ('host_id','boot_id','domain_id','source','unit')}
        clock.update(captured_ms=frame['capture_started']['now_ms'],published_ms=frame['consumer_readable']['now_ms'])
        value=dict(schema_version='automata-native-observation-2',frame_id=frame['frame_id'],owned_frame=deepcopy(frame),
            binding=binding_from_state(state),clock=clock,region='JP',resolution=deepcopy(frame['resolution']),source='supervised_battle_marker03',
            scene=report['scene'],battle_context=report['battle_context'],party_slots=continuity['party_slots'] if continuity else None,
            front=continuity['front'] if continuity else None,controls=[],field_evidence={},source_evidence=source,
            battle_marker_report=report,party_continuity=continuity,party_unknown_reason=unknown,
            production_accepted=False,pinned=False,purpose='battle_marker_readonly' if role is None else 'card_gate')
        if role is not None:
            if role not in ('inspect_cards','back_from_cards'):raise ValueError('only_exact_card_gate_roles_supported')
            if role=='back_from_cards':raise ValueError('back_action_continuity_after_inspect_unsupported')
            if not continuity:raise ValueError('battle_party_continuity_unknown:'+str(unknown))
            if runtime.event is None or runtime.event.get('kind')=='entry_navigation':raise ValueError('original_battle_event_rebind_required')
            if report['battle_context']!={'wave':state['wave'],'turn':state['turn']}:raise ValueError('battle_wave_turn_not_current')
            controls=[deepcopy(c) for c in report['controls'] if c['role']==role and c['enabled'] is True]
            if len(controls)!=1:raise ValueError('current_card_gate_control_or_enabled_state_unknown')
            check(runtime,role);value['controls']=controls
            value['field_evidence']={k:frame['frame_id'] for k in ('scene','battle_context','party_slots','controls')}
            value['pinned']=True
        runtime.validate_frame(frame);check(runtime)
        if state!=runtime._check() or event!=runtime.event:raise ValueError('battle_state_or_event_changed_during_projection')
        if role is not None:check(runtime,role);runtime._pin_native(value)
        return value
