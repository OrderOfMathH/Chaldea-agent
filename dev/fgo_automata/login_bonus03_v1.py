"""Only the observed cumulative-login bonus title + close button. No input."""
from copy import deepcopy
from pathlib import Path
import hashlib,json,time
import cv2
import numpy as np
from support_vision import read_image,crop,score_template
from support_policy import digest
from team_native_projection03_v1 import native_source_evidence

APP=Path(__file__).resolve().parent
ASSETS=APP/'recognition/login_bonus03_v1'
VERSION='login-bonus03-1'
ROLE='dismiss_login_bonus'
KIND='cumulative_login_bonus'
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()

class LoginBonus03:
    def __init__(self):
        self.assets_sha256=sha(ASSETS/'manifest.json');self.meta=json.loads((ASSETS/'manifest.json').read_text(encoding='utf-8'));self.refs={}
        for k,e in self.meta['entries'].items():
            p=ASSETS/e['file']
            if sha(p)!=e['sha256']:raise ValueError('login_bonus_asset_changed')
            self.refs[k]=read_image(p)
    def match(self,im,key,box):
        region=crop(im,box);hit=score_template(region,self.refs[key],(1.,));hit.update(present=None,color_error=None)
        if hit['box']:
            x,y,w,h=hit['box'];patch=crop(region,[x,y,w,h]);error=float(np.mean(np.abs(patch.astype('float32')-self.refs[key].astype('float32'))))
            hit.update(box=[box[0]+x,box[1]+y,w,h],color_error=error)
            expected=self.meta['entries'][key]['source_roi_xywh_1280']
            if hit['score']>=.985 and error<=10 and abs(hit['box'][0]-expected[0])<=2 and abs(hit['box'][1]-expected[1])<=2:hit['present']=True
        return hit
    def analyze(self,path,*,frame_id=None):
        started=time.perf_counter();raw=read_image(path);h,w=raw.shape[:2];hashed=sha(path)
        if abs(w/h-16/9)>.012 or w<640:raise ValueError('login_bonus_full_16x9_required')
        im=cv2.resize(raw,(1280,720),interpolation=cv2.INTER_AREA)
        title=self.match(im,'title',[445,105,400,70]);caption=self.match(im,'close_caption',[565,528,150,65]);button=self.match(im,'button_face',[500,523,280,80])
        present=all(h['present'] is True for h in (title,caption,button))
        report=dict(version=VERSION,frame_id=frame_id or hashed,frame_sha256=hashed,resolution=[w,h],source_path=str(Path(path).resolve()),
            assets_sha256=self.assets_sha256,scene='login_bonus_popup' if present else None,
            popup_kind=KIND if present else None,title=title,close_caption=caption,button_face=button,controls=[],
            team=None,quest=None,mystic_code=None,ap_current=None,ap_max=None,accepted=False,device_dispatch=False,independent_test_battles=0)
        if present:
            x,y,bw,bh=button['box'];sx=w/1280;sy=h/720
            report['controls']=[dict(role=ROLE,caption='閉じる',binding=None,frame_id=report['frame_id'],
                evidence_id=digest(dict(frame=hashed,kind=KIND,title=title['box'],button=button['box'],assets=self.assets_sha256)),
                enabled=True,rect=[round(x*sx),round(y*sy),round((x+bw)*sx),round((y+bh)*sy)],
                title_roi_original_xywh=[round(v*s) for v,s in zip(title['box'],(sx,sy,sx,sy))],
                button_roi_original_xywh=[round(v*s) for v,s in zip(button['box'],(sx,sy,sx,sy))],accepted=False)]
        report['algorithm_ms']=(time.perf_counter()-started)*1000
        if sha(path)!=hashed:raise ValueError('login_bonus_frame_mutated')
        return report

def project_native_login_bonus(runtime,frame,reader,*,role,expected_code_sha256,expected_assets_sha256):
    from execution_trial import check
    from native_observation import binding_from_state
    with runtime.session.mutex:
        png=runtime.validate_frame(frame);state=runtime._check()
        if role!=ROLE or runtime.mode!='production':raise ValueError('exact_login_bonus_dismiss_role_required')
        if sha(__file__)!=expected_code_sha256 or type(reader) is not LoginBonus03 or reader.assets_sha256!=expected_assets_sha256:
            raise ValueError('login_bonus_fixed_producer_required')
        if sha(APP/'team_native_projection03_v1.py')!='7a37c9f667c62160e15ad401d5d2bde9e425d32abc814a529beedd6951258214':
            raise ValueError('frozen_native_source_verifier_changed')
        source=native_source_evidence(runtime.session,frame,png)
        entry=getattr(runtime,'entry_session',None)
        if entry is None or any(entry.state['context'][k]!=runtime.task_binding[v] for k,v in [('run_id','session_id'),('quest_attempt_id','quest_attempt_id')]):
            raise ValueError('login_bonus_original_task_or_attempt_changed')
        pending=deepcopy(entry.state.get('pending'))
        if pending and (pending.get('kind')!='team_confirm_formation' or pending.get('dispatch_state')!='awaiting_effect'):
            raise ValueError('login_bonus_unrelated_pending_operation')
        check(runtime,ROLE)
        report=reader.analyze(frame['original_path'],frame_id=frame['frame_id']);runtime.validate_frame(frame)
        if report['frame_sha256']!=frame['sha256'] or report['scene']!='login_bonus_popup' or len(report['controls'])!=1:
            raise ValueError('specific_login_bonus_title_and_close_required')
        control=deepcopy(report['controls'][0]);control['binding']=dict(popup_kind=KIND,
            party_generation=state['party_generation'],quest_attempt_id=runtime.task_binding['quest_attempt_id'])
        clock={k:frame['capture_started'][k] for k in ('host_id','boot_id','domain_id','source','unit')}
        clock.update(captured_ms=frame['capture_started']['now_ms'],published_ms=frame['consumer_readable']['now_ms'])
        value=dict(schema_version='automata-native-observation-2',frame_id=frame['frame_id'],owned_frame=deepcopy(frame),
            binding=binding_from_state(state),clock=clock,resolution=deepcopy(frame['resolution']),region='JP',
            scene='login_bonus_popup',popup_kind=KIND,quest_identity=None,controls=[control],
            purpose='one_cumulative_login_notification_dismiss_zero_resources',production_accepted=False,
            source_evidence=source,popup_report=report,preserved_entry_pending=pending,
            expected_poststate='observe_only_unknown_until_new_frame')
        runtime.validate_frame(frame);check(runtime,ROLE)
        if entry.state.get('pending')!=pending:raise ValueError('login_bonus_pending_changed_during_recognition')
        runtime._pin_native(value)
        return value
