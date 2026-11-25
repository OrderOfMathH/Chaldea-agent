"""Gen14 actual drag configuration pixels; frozen previous readers reused."""
from copy import deepcopy
import hashlib,json,time
from pathlib import Path
import cv2
from support_vision import read_image,score_template,crop
from support_policy import digest
from team_navigation03_v1 import TeamNavigation03
from team_formation03_delta import compare_requested_swap_1_2

APP=Path(__file__).resolve().parent
ASSETS=APP/'recognition/team_formation03_v1'
VERSION='team-formation03-1'
BASE=[505500,605200,1001800,205400,106500,1102200]
ROLES=('team_swap_slots','team_confirm_formation')
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def observed_baseline():
    # Explicitly sourced gen14 before-state identities, never a plan fill.
    return dict(slots=[dict(slot=i,atlas_id=n,support=True if i==4 else None) for i,n in enumerate(BASE,1)])

class FormationNavigation03:
    def __init__(self):
        if sha(APP/'team_navigation03_v1.py')!='568470a499609e691ad6729f95fbca3aa3f388a2a89ad4db021c7a7efadeea15':
            raise ValueError('frozen_team_reader_changed')
        self.assets_sha256=sha(ASSETS/'manifest.json');self.meta=json.loads((ASSETS/'manifest.json').read_text(encoding='utf-8'))
        self.refs={}
        for k,e in self.meta['entries'].items():
            p=ASSETS/e['file']
            if sha(p)!=e['sha256']:raise ValueError('formation_asset_changed')
            self.refs[k]=read_image(p)
        self.config_reader=TeamNavigation03();self.returned_reader=TeamNavigation03()
        if self.config_reader.assets_sha256!='fcd33dea72eaa926a7c6189ca401d61be8345c60f7180fa116c012506cf784d7':
            raise ValueError('frozen_team_assets_changed')
        # Reuse the frozen face/slot algorithm, configuring only this PRIVATE
        # instance's two page references. No old file or global is changed.
        self.config_reader.templates['page']=self.refs['configuration_title']
        self.config_reader.templates['start']=self.refs['confirm']

    def analyze(self,path,*,frame_id=None):
        import numpy as np
        started=time.perf_counter()
        report=self.config_reader.analyze(path);report['version']=VERSION
        report['frame_id']=frame_id or report['frame_sha256'];report['formation_assets_sha256']=self.assets_sha256
        report['controls']=[];report['interaction_mode']=None;report['selected_slot']=None
        report['selection_state_reason']='no_selected_slot_inferred_from_blue_configuration_borders'
        report['scene']='team_formation_configuration' if report['scene']=='team_confirmation' else None
        im=cv2.resize(read_image(path),(1280,720),interpolation=cv2.INTER_AREA)
        box=[300,614,700,30];region=crop(im,box);hit=score_template(region,self.refs['drag_caption'],(1.,))
        error=float(np.mean(np.abs(region.astype('float32')-self.refs['drag_caption'].astype('float32'))))
        hit.update(color_error=error,canonical_roi=box,present=True if hit['score']>=.985 and error<=10 else None)
        report['drag_caption']=hit
        if report['scene'] is None or not hit['present']:
            report['formation_pipeline_ms']=(time.perf_counter()-started)*1000
            return report
        report['interaction_mode']='drag'
        ids=[s['atlas_id'] for s in report['slots']]
        diff=compare_requested_swap_1_2(observed_baseline(),report);report['requested_swap']=diff
        support=[s['slot'] for s in report['slots'] if s['support'] is True]
        def control(role,rect,gesture=None):
            w,h=report['resolution'];sx=w/1280;sy=h/720
            c=dict(role=role,frame_id=report['frame_id'],binding=None,
                evidence_id=digest(dict(frame=report['frame_sha256'],role=role,ids=ids,assets=self.assets_sha256)),
                enabled=True,rect=[round(rect[0]*sx),round(rect[1]*sy),round(rect[2]*sx),round(rect[3]*sy)],
                accepted=False)
            if gesture:c['gesture']=dict(kind='drag',start=[round(v*s) for v,s in zip(gesture[0],(sx,sy))],
                end=[round(v*s) for v,s in zip(gesture[1],(sx,sy))],duration_ms=800)
            report['controls'].append(c)
        if ids==BASE and support==[4]:
            # Portrait-only path, far above the CE row. Native source center
            # exactly equals the original control_point result.
            control('team_swap_slots',[115,290,135,310],([125,300],[326,300]))
        if diff.get('requested_layout_candidate'):
            control('team_confirm_formation',[1085,630,1265,710])
        report['formation_pipeline_ms']=(time.perf_counter()-started)*1000
        return report

    def analyze_returned_team(self,path):
        report=self.returned_reader.analyze(path)
        report['requested_swap']=compare_requested_swap_1_2(observed_baseline(),report)
        report['accepted']=False
        return report

def project_owned_formation(runtime,frame,reader,*,role,expected_code_sha256,expected_assets_sha256):
    from execution_trial import check
    from native_observation import binding_from_state
    with runtime.session.mutex:
        runtime.validate_frame(frame);state=runtime._check()
        if role not in ROLES:raise ValueError('scoped_formation_role_required')
        if runtime.mode!='production' or frame['source'] not in ('mumu_adb_original','mumu_adb_raw_lossless_png'):
            raise ValueError('current_real_owned_formation_required')
        if type(reader) is not FormationNavigation03 or sha(__file__)!=expected_code_sha256 or reader.assets_sha256!=expected_assets_sha256:
            raise ValueError('formation_fixed_producer_required')
        entry=getattr(runtime,'entry_session',None)
        if entry is None or entry.state.get('pending'):raise ValueError('formation_previous_leaf_effect_reconciliation_required')
        if entry.state['context']['run_id']!=runtime.task_binding['session_id'] or entry.state['context']['quest_attempt_id']!=runtime.task_binding['quest_attempt_id']:
            raise ValueError('formation_task_or_attempt_changed')
        check(runtime,role)
        report=reader.analyze(frame['original_path'],frame_id=frame['frame_id']);runtime.validate_frame(frame)
        if report['frame_sha256']!=frame['sha256'] or report['scene']!='team_formation_configuration':raise ValueError('current_configuration_unknown')
        controls=[deepcopy(c) for c in report['controls'] if c['role']==role]
        if len(controls)!=1:raise ValueError('formation_current_layout_does_not_allow_requested_role')
        controls[0]['binding']=dict(quest_identity=entry.state['contract']['settings']['quest_identity'],
            party_generation=state['party_generation'],quest_attempt_id=runtime.task_binding['quest_attempt_id'])
        clock={k:frame['capture_started'][k] for k in ('host_id','boot_id','domain_id','source','unit')}
        clock.update(captured_ms=frame['capture_started']['now_ms'],published_ms=frame['consumer_readable']['now_ms'])
        value=dict(schema_version='automata-native-observation-2',frame_id=frame['frame_id'],owned_frame=deepcopy(frame),
            binding=binding_from_state(state),clock=clock,resolution=deepcopy(frame['resolution']),
            scene='team_formation_configuration',region='JP',quest_identity=entry.state['contract']['settings']['quest_identity'],
            controls=controls,formation_report=report,production_accepted=False)
        runtime.validate_frame(frame);check(runtime,role);runtime._pin_native(value)
        return value
