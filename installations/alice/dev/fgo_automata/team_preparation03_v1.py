"""Exact team preparation captions; no controller or battle-master-menu alias."""
from copy import deepcopy
import hashlib,json,time
from pathlib import Path
import cv2
import numpy as np
from support_vision import read_image,crop,score_template
from support_policy import digest

APP=Path(__file__).resolve().parent
ASSETS=APP/'recognition/team_preparation03_v1'
VERSION='team-preparation03-1'
ROLES={
    'team_change_formation':dict(template='formation_caption',search=[186,642,75,70],
        button=[186,647,73,62],caption='配置変更',expected_poststate='team_formation_configuration'),
    'team_open_master_equipment':dict(template='master_caption',search=[88,642,92,70],
        button=[10,642,171,68],caption='マスター装備',expected_poststate='team_master_equipment_details'),
}
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()

class TeamPreparation03:
    def __init__(self):
        self.assets_sha256=sha(ASSETS/'manifest.json')
        self.meta=json.loads((ASSETS/'manifest.json').read_text(encoding='utf-8'));self.refs={}
        for key,e in self.meta['entries'].items():
            p=ASSETS/e['file']
            if sha(p)!=e['sha256']:raise ValueError('team_preparation_asset_changed')
            self.refs[key]=read_image(p)

    def match(self,im,key,box):
        region=crop(im,box);hit=score_template(region,self.refs[key],(1.,));hit.update(present=None,color_error=None)
        if hit['box']:
            x,y,w,h=hit['box'];patch=crop(region,[x,y,w,h])
            error=float(np.mean(np.abs(patch.astype('float32')-self.refs[key].astype('float32'))))
            hit.update(box=[x+box[0],y+box[1],w,h],color_error=error)
            if hit['score']>=.985 and error<=10:hit['present']=True
        return hit

    def analyze(self,path,*,frame_id=None):
        start=time.perf_counter();raw=read_image(path);h,w=raw.shape[:2];hash_before=sha(path)
        if abs(w/h-16/9)>.012 or w<640:raise ValueError('team_preparation_full_16x9_required')
        im=cv2.resize(raw,(1280,720),interpolation=cv2.INTER_AREA)
        title=self.match(im,'team_title',[935,0,335,90]);start_button=self.match(im,'start_caption',[1085,630,180,80])
        page=title['present'] is True and start_button['present'] is True
        report=dict(version=VERSION,frame_id=frame_id or hash_before,frame_sha256=hash_before,
            source_path=str(Path(path).resolve()),resolution=[w,h],assets_sha256=self.assets_sha256,
            scene='team_confirmation' if page else None,title=title,start_anchor=start_button,
            controls=[],diagnostics={},accepted=False,device_dispatch=False,independent_test_battles=0)
        for role,rule in ROLES.items():
            hit=self.match(im,rule['template'],rule['search']);report['diagnostics'][role]=hit
            if not page or hit['present'] is not True:continue
            # The caption must land at the reviewed place within the button;
            # no nearby duplicate-caption match becomes another control.
            expected=self.meta['entries'][rule['template']]['source_roi_xywh_1280']
            if abs(hit['box'][0]-expected[0])>2 or abs(hit['box'][1]-expected[1])>2:continue
            x,y,bw,bh=rule['button'];sx=w/1280;sy=h/720
            eid=digest(dict(frame=hash_before,role=role,caption=hit['box'],assets=self.assets_sha256))
            report['controls'].append(dict(role=role,caption=rule['caption'],frame_id=report['frame_id'],
                evidence_id=eid,enabled=True,rect=[round(x*sx),round(y*sy),round((x+bw)*sx),round((y+bh)*sy)],
                caption_roi_original_xywh=[round(hit['box'][0]*sx),round(hit['box'][1]*sy),round(hit['box'][2]*sx),round(hit['box'][3]*sy)],
                canonical_button_xywh=deepcopy(rule['button']),expected_poststate=rule['expected_poststate'],
                binding=None,accepted=False))
        report['algorithm_ms']=(time.perf_counter()-start)*1000
        if sha(path)!=hash_before:raise ValueError('team_preparation_frame_mutated')
        return report

def project_owned_preparation(runtime,frame,reader,*,role,expected_code_sha256,expected_assets_sha256):
    """Fixed local producer for ONE explicitly scoped preparation role only.

    Does not consume the old selection ticket, clear STOP or send an input.
    Original 01 must add its distinct preparation leaf and grant first.
    """
    from native_observation import binding_from_state
    from execution_trial import check
    with runtime.session.mutex:
        runtime.validate_frame(frame);state=runtime._check()
        if role not in ROLES:raise ValueError('distinct_team_preparation_role_required')
        if runtime.mode!='production' or frame['source'] not in ('mumu_adb_original','mumu_adb_raw_lossless_png'):
            raise ValueError('current_real_owned_team_preparation_required')
        if type(reader) is not TeamPreparation03 or expected_code_sha256!=sha(__file__) or reader.assets_sha256!=expected_assets_sha256:
            raise ValueError('team_preparation_fixed_producer_required')
        entry=getattr(runtime,'entry_session',None)
        if entry is None or entry.state.get('pending'):raise ValueError('original_selection_effect_reconciliation_required')
        if entry.state['context']['run_id']!=runtime.task_binding['session_id'] or entry.state['context']['quest_attempt_id']!=runtime.task_binding['quest_attempt_id']:
            raise ValueError('team_preparation_entry_binding_changed')
        check(runtime,role) # no battle master_menu alias; absent new grant rejects
        report=reader.analyze(frame['original_path'],frame_id=frame['frame_id'])
        runtime.validate_frame(frame)
        if report['frame_sha256']!=frame['sha256'] or report['scene']!='team_confirmation':raise ValueError('team_preparation_current_page_unknown')
        controls=[deepcopy(c) for c in report['controls'] if c['role']==role]
        if len(controls)!=1:raise ValueError('team_preparation_caption_missing_or_ambiguous')
        quest=entry.state['contract']['settings']['quest_identity']
        controls[0]['binding']=dict(quest_identity=quest,party_generation=state['party_generation'],
            quest_attempt_id=runtime.task_binding['quest_attempt_id'])
        clock={k:frame['capture_started'][k] for k in ('host_id','boot_id','domain_id','source','unit')}
        clock.update(captured_ms=frame['capture_started']['now_ms'],published_ms=frame['consumer_readable']['now_ms'])
        value=dict(schema_version='automata-native-observation-2',frame_id=frame['frame_id'],owned_frame=deepcopy(frame),
            binding=binding_from_state(state),clock=clock,resolution=deepcopy(frame['resolution']),
            scene='team_confirmation',region='JP',quest_identity=quest,controls=controls,
            purpose='team_preparation_only_no_entry_or_battle_commit',production_accepted=False,
            preparation_report=report)
        runtime.validate_frame(frame);check(runtime,role)
        runtime._pin_native(value)
        return value
