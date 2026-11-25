"""Only Grand campaign login notification, distinct from frozen cumulative v1."""
from copy import deepcopy
from pathlib import Path
import json
import login_bonus03_v1 as cumulative
from team_native_projection03_v1 import native_source_evidence
from support_policy import digest

APP=Path(__file__).resolve().parent
ASSETS=APP/'recognition/login_bonus_grand03_v1'
VERSION='login-bonus-grand03-1'
ROLE='dismiss_login_bonus'
KIND='grand_campaign_login_bonus'
sha=cumulative.sha

class GrandCampaignLoginBonus03(cumulative.LoginBonus03):
    def __init__(self):
        if sha(APP/'login_bonus03_v1.py')!='78c00a097f8656a81b9bfa25f766384b837e09a7189bf38ef1562e0ce7648ca0':raise ValueError('frozen_cumulative_reader_changed')
        self.assets_sha256=sha(ASSETS/'manifest.json');self.meta=json.loads((ASSETS/'manifest.json').read_text(encoding='utf-8'));self.refs={}
        from support_vision import read_image
        for k,e in self.meta['entries'].items():
            p=ASSETS/e['file']
            if sha(p)!=e['sha256']:raise ValueError('dramalogue_asset_changed')
            self.refs[k]=read_image(p)
    def analyze(self,path,*,frame_id=None):
        import time,cv2
        from support_vision import read_image
        started=time.perf_counter();raw=read_image(path);h,w=raw.shape[:2];hashed=sha(path)
        if abs(w/h-16/9)>.012 or w<640:raise ValueError('dramalogue_full_16x9_required')
        im=cv2.resize(raw,(1280,720),interpolation=cv2.INTER_AREA)
        title=self.match(im,'title',[265,100,760,72])
        caption=self.match(im,'close_caption',[565,528,150,65]);button=self.match(im,'button_face',[500,523,280,80])
        present=all(x['present'] is True for x in (title,caption,button))
        report=dict(version=VERSION,frame_id=frame_id or hashed,frame_sha256=hashed,resolution=[w,h],
            source_path=str(Path(path).resolve()),assets_sha256=self.assets_sha256,
            scene='login_bonus_popup' if present else None,popup_kind=KIND if present else None,
            title=title,close_caption=caption,button_face=button,controls=[],team=None,quest=None,
            mystic_code=None,ap_current=None,ap_max=None,accepted=False,device_dispatch=False,independent_test_battles=0)
        if present:
            x,y,bw,bh=button['box'];sx=w/1280;sy=h/720
            report['controls']=[dict(role=ROLE,caption='閉じる',binding=None,frame_id=report['frame_id'],
                evidence_id=digest(dict(frame=hashed,kind=KIND,title=title['box'],button=button['box'],assets=self.assets_sha256)),
                enabled=True,rect=[round(x*sx),round(y*sy),round((x+bw)*sx),round((y+bh)*sy)],title_roi_original_xywh=[round(v*z) for v,z in zip(title['box'],(sx,sy,sx,sy))],button_roi_original_xywh=[round(v*z) for v,z in zip(button['box'],(sx,sy,sx,sy))],accepted=False)]
        report['algorithm_ms']=(time.perf_counter()-started)*1000
        if sha(path)!=hashed:raise ValueError('dramalogue_frame_mutated')
        return report

def dramalogue_to_grand_candidate(before,after):
    valid=(before.get('scene')==after.get('scene')=='login_bonus_popup' and
        before.get('popup_kind')=='dramalogue_login_bonus' and after.get('popup_kind')==KIND and
        before.get('frame_sha256')!=after.get('frame_sha256') and
        len(before.get('controls',[]))==len(after.get('controls',[]))==1)
    return dict(status='candidate' if valid else 'unknown',third_dismiss_effect_candidate=True if valid else None,
        before_frame_sha256=before.get('frame_sha256'),after_frame_sha256=after.get('frame_sha256'),
        from_kind='dramalogue_login_bonus',to_kind=KIND,transition='next_specific_free_login_notice' if valid else None,
        home_restored=None,team_restored=None,quest_restored=None,parent_confirm_verified=False,accepted=False,
        reason='two_distinct_specific_title_and_close_observations_require_original_action_receipt_and_clock_binding')

def project_native_grand_bonus(runtime,frame,reader,*,role,expected_code_sha256,expected_assets_sha256):
    from execution_trial import check
    from native_observation import binding_from_state
    with runtime.session.mutex:
        png=runtime.validate_frame(frame);state=runtime._check()
        if role!=ROLE or runtime.mode!='production':raise ValueError('exact_dramalogue_dismiss_role_required')
        if sha(__file__)!=expected_code_sha256 or type(reader) is not GrandCampaignLoginBonus03 or reader.assets_sha256!=expected_assets_sha256:
            raise ValueError('dramalogue_fixed_producer_required')
        if sha(APP/'team_native_projection03_v1.py')!='7a37c9f667c62160e15ad401d5d2bde9e425d32abc814a529beedd6951258214':raise ValueError('frozen_native_source_verifier_changed')
        source=native_source_evidence(runtime.session,frame,png)
        entry=getattr(runtime,'entry_session',None)
        if entry is None or any(entry.state['context'][k]!=runtime.task_binding[v] for k,v in [('run_id','session_id'),('quest_attempt_id','quest_attempt_id')]):raise ValueError('dramalogue_task_or_attempt_changed')
        # The first close must be formally reconciled, never retried as this one.
        if entry.state.get('pending'):raise ValueError('previous_dramalogue_dismiss_transition_reconciliation_required')
        interrupted=deepcopy(entry.state.get('interrupted_pending'))
        if not interrupted or interrupted.get('kind')!='team_confirm_formation':raise ValueError('original_interrupted_confirm_required')
        from notice_contract01 import verified_transition
        if entry.state.get('current_notice_kind')!=KIND or not verified_transition(entry.state):raise ValueError('specific_dramalogue_to_grand_transition_required')
        check(runtime,ROLE)
        report=reader.analyze(frame['original_path'],frame_id=frame['frame_id']);runtime.validate_frame(frame)
        if report['frame_sha256']!=frame['sha256'] or report['popup_kind']!=KIND or len(report['controls'])!=1:raise ValueError('specific_dramalogue_title_and_close_required')
        c=deepcopy(report['controls'][0]);c['binding']=dict(popup_kind=KIND,party_generation=state['party_generation'],quest_attempt_id=runtime.task_binding['quest_attempt_id'])
        clock={k:frame['capture_started'][k] for k in ('host_id','boot_id','domain_id','source','unit')}
        clock.update(captured_ms=frame['capture_started']['now_ms'],published_ms=frame['consumer_readable']['now_ms'])
        value=dict(schema_version='automata-native-observation-2',frame_id=frame['frame_id'],owned_frame=deepcopy(frame),
            binding=binding_from_state(state),clock=clock,resolution=deepcopy(frame['resolution']),region='JP',
            scene='login_bonus_popup',popup_kind=KIND,quest_identity=None,controls=[c],
            purpose='one_grand_campaign_login_notification_dismiss_zero_resources',production_accepted=False,
            source_evidence=source,popup_report=report,preserved_interrupted_pending=interrupted,
            expected_poststate='observe_only_unknown_until_new_frame')
        runtime.validate_frame(frame);check(runtime,ROLE)
        if entry.state.get('pending') or entry.state.get('interrupted_pending')!=interrupted:raise ValueError('dramalogue_pending_changed_during_recognition')
        runtime._pin_native(value)
        return value
