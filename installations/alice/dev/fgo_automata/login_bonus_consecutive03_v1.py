"""Exact free-notice titles, sharing the original matcher."""
from copy import deepcopy
from pathlib import Path
import json
import login_bonus03_v1 as cumulative
from team_native_projection03_v1 import native_source_evidence
from support_policy import digest

APP=Path(__file__).resolve().parent
ASSETS=APP/'recognition/login_bonus_consecutive03_v1'
VERSION='login-bonus-consecutive03-1'
ROLE='dismiss_login_bonus'
KIND='consecutive_login_bonus'
sha=cumulative.sha

class ConsecutiveLoginBonus03(cumulative.LoginBonus03):
    kind=KIND
    version=VERSION
    asset_directory='recognition/login_bonus_consecutive03_v1'
    title_search=None
    close_caption_search=None
    button_face_search=None

    def match(self,image,key,area):
        areas=dict(title=self.title_search,close_caption=self.close_caption_search,button_face=self.button_face_search)
        return super().match(image,key,areas[key] or area)

    def __init__(self):
        if sha(APP/'login_bonus03_v1.py')!='d6460a3baf488aa434ffcfd632b1ae3fb6ddb9248ea997f97b760a59294a8b8a':raise ValueError('frozen_cumulative_reader_changed')
        assets=APP/self.asset_directory
        self.assets_sha256=sha(assets/'manifest.json');self.meta=json.loads((assets/'manifest.json').read_text(encoding='utf-8'));self.refs={}
        from support_vision import read_image
        for k,e in self.meta['entries'].items():
            p=assets/e['file']
            if sha(p)!=e['sha256']:raise ValueError('consecutive_asset_changed')
            self.refs[k]=read_image(p)
    def analyze(self,path,*,frame_id=None):
        # Reuse the sealed matching/geometry algorithm with only this specific
        # title bank. Rebind kind and its evidence hash before returning.
        report=super().analyze(path,frame_id=frame_id);report['version']=self.version
        report['popup_kind']=self.kind if report['scene']=='login_bonus_popup' else None
        for c in report['controls']:
            c['evidence_id']=digest(dict(frame=report['frame_sha256'],kind=self.kind,title=report['title']['box'],
                button=report['button_face']['box'],assets=self.assets_sha256))
        return report

class WinterCountdownLoginBonus03(ConsecutiveLoginBonus03):
    kind='winter_countdown_login_bonus'
    version='login-bonus-winter-countdown03-1'
    asset_directory='recognition/login_bonus_winter03_v1'
    title_search=[309,109,673,52]


class WinterSpecialLoginBonus03(ConsecutiveLoginBonus03):
    kind='winter_special_login_bonus'
    version='login-bonus-winter-special03-1'
    asset_directory='recognition/login_bonus_winter_special03_v1'
    title_search=[236,98,813,73]


class FriendPointsNotice03(ConsecutiveLoginBonus03):
    kind='friend_points_notice'
    version='friend-points-notice03-1'
    asset_directory='recognition/friend_points_notice03_v1'
    title_search=[349,28,563,50]
    close_caption_search=[220,599,112,48]
    button_face_search=[153,587,239,69]


def free_notice_transition_candidate(before,after):
    successors={KIND:'winter_countdown_login_bonus','winter_countdown_login_bonus':'winter_special_login_bonus',
        'winter_special_login_bonus':'friend_points_notice'}
    valid=(before.get('scene')==after.get('scene')=='login_bonus_popup' and
        before.get('popup_kind') in successors and successors[before['popup_kind']]==after.get('popup_kind') and
        before.get('frame_sha256')!=after.get('frame_sha256') and
        len(before.get('controls',[]))==len(after.get('controls',[]))==1)
    return dict(status='candidate' if valid else 'unknown',dismiss_effect_candidate=True if valid else None,
        before_frame_sha256=before.get('frame_sha256'),after_frame_sha256=after.get('frame_sha256'),
        from_kind=before.get('popup_kind'),to_kind=after.get('popup_kind'),home_restored=None,quest_restored=None,accepted=False)


def cumulative_to_consecutive_candidate(before,after):
    valid=(before.get('scene')==after.get('scene')=='login_bonus_popup' and
        before.get('popup_kind')=='cumulative_login_bonus' and after.get('popup_kind')==KIND and
        before.get('frame_sha256')!=after.get('frame_sha256') and
        len(before.get('controls',[]))==len(after.get('controls',[]))==1)
    return dict(status='candidate' if valid else 'unknown',first_dismiss_effect_candidate=True if valid else None,
        before_frame_sha256=before.get('frame_sha256'),after_frame_sha256=after.get('frame_sha256'),
        from_kind='cumulative_login_bonus',to_kind=KIND,transition='next_specific_free_login_notice' if valid else None,
        home_restored=None,team_restored=None,quest_restored=None,parent_confirm_verified=False,accepted=False,
        reason='two_distinct_specific_title_and_close_observations_require_original_action_receipt_and_clock_binding')

def project_native_consecutive_bonus(runtime,frame,reader,*,role,expected_code_sha256,expected_assets_sha256):
    from execution_trial import check
    from native_observation import binding_from_state
    with runtime.session.mutex:
        png=runtime.validate_frame(frame);state=runtime._check()
        if role!=ROLE or runtime.mode!='production':raise ValueError('exact_consecutive_dismiss_role_required')
        if sha(__file__)!=expected_code_sha256 or type(reader) not in (ConsecutiveLoginBonus03,WinterCountdownLoginBonus03,WinterSpecialLoginBonus03,FriendPointsNotice03) or reader.assets_sha256!=expected_assets_sha256:
            raise ValueError('consecutive_fixed_producer_required')
        if sha(APP/'team_native_projection03_v1.py')!='591169a29fa29ec17446b2e1c14c0d23f3567f8009656194b4de88b623bb21e9':raise ValueError('frozen_native_source_verifier_changed')
        source=native_source_evidence(runtime.session,frame,png)
        entry=getattr(runtime,'entry_session',None)
        if entry is None or any(entry.state['context'][k]!=runtime.task_binding[v] for k,v in [('run_id','session_id'),('quest_attempt_id','quest_attempt_id')]):raise ValueError('consecutive_task_or_attempt_changed')
        # The first close must be formally reconciled, never retried as this one.
        if entry.state.get('pending'):raise ValueError('previous_cumulative_dismiss_transition_reconciliation_required')
        interrupted=deepcopy(entry.state.get('interrupted_pending'))
        from notice_contract01 import verified_interruption
        if not verified_interruption(entry.state):raise ValueError('original_verified_login_interruption_required')
        from notice_contract01 import verified_transition
        kind=reader.kind
        if entry.state.get('current_notice_kind')!=kind or not verified_transition(entry.state):raise ValueError('specific_login_transition_required')
        check(runtime,ROLE)
        report=reader.analyze(frame['original_path'],frame_id=frame['frame_id']);runtime.validate_frame(frame)
        if report['frame_sha256']!=frame['sha256'] or report['popup_kind']!=kind or len(report['controls'])!=1:raise ValueError('specific_consecutive_title_and_close_required')
        c=deepcopy(report['controls'][0]);c['binding']=dict(popup_kind=kind,party_generation=state['party_generation'],quest_attempt_id=runtime.task_binding['quest_attempt_id'])
        clock={k:frame['capture_started'][k] for k in ('host_id','boot_id','domain_id','source','unit')}
        clock.update(captured_ms=frame['capture_started']['now_ms'],published_ms=frame['consumer_readable']['now_ms'])
        value=dict(schema_version='automata-native-observation-2',frame_id=frame['frame_id'],owned_frame=deepcopy(frame),
            binding=binding_from_state(state),clock=clock,resolution=deepcopy(frame['resolution']),region='JP',
            scene='login_bonus_popup',popup_kind=kind,quest_identity=None,controls=[c],
            purpose='one_'+kind.removesuffix('_bonus')+'_notification_dismiss_zero_resources',production_accepted=False,
            source_evidence=source,popup_report=report,preserved_interrupted_pending=interrupted,
            expected_poststate='observe_only_unknown_until_new_frame')
        runtime.validate_frame(frame);check(runtime,ROLE)
        if entry.state.get('pending') or entry.state.get('interrupted_pending')!=interrupted:raise ValueError('consecutive_pending_changed_during_recognition')
        runtime._pin_native(value)
        return value
