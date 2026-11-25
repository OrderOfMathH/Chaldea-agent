"""One native-source team master-equipment caption projection. No device IO."""
from copy import deepcopy
import hashlib,time
from pathlib import Path
from team_preparation03_v1 import TeamPreparation03
from team_native_projection03_v1 import native_source_evidence

APP=Path(__file__).resolve().parent
VERSION='team-prep-native03-1'
ROLE='team_open_master_equipment'
ASSETS_SHA='32b162d2916e3ab240662b470c8d22c0da21a1c0b3dbf2c8b2ac986c8de53b41'
DEPENDENCIES={
    'team_preparation03_v1.py':'895b1d219fd88e56e89b3ce7dbb3649cde86e988419f263e8bac0c560a9f3ece',
    'team_native_projection03_v1.py':'7a37c9f667c62160e15ad401d5d2bde9e425d32abc814a529beedd6951258214',
}
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()

def project_native_preparation(runtime,frame,reader,*,role,expected_code_sha256,expected_assets_sha256):
    """Current owner/grant required. Opens nothing, fills no outfit ID or Lv."""
    from execution_trial import check
    from native_observation import binding_from_state
    with runtime.session.mutex:
        started=time.perf_counter();png=runtime.validate_frame(frame);state=runtime._check()
        if role!=ROLE:raise ValueError('native_master_equipment_role_only')
        if runtime.mode!='production' or sha(__file__)!=expected_code_sha256:
            raise ValueError('native_prep_fixed_producer_required')
        if any(sha(APP/name)!=value for name,value in DEPENDENCIES.items()):raise ValueError('native_prep_frozen_dependency_changed')
        if type(reader) is not TeamPreparation03 or reader.assets_sha256!=ASSETS_SHA or expected_assets_sha256!=ASSETS_SHA:
            raise ValueError('native_prep_fixed_assets_required')
        source=native_source_evidence(runtime.session,frame,png)
        entry=getattr(runtime,'entry_session',None)
        if entry is None or entry.state.get('pending'):raise ValueError('native_prep_previous_effect_reconciliation_required')
        if any(entry.state['context'][k]!=runtime.task_binding[v] for k,v in [('run_id','session_id'),('quest_attempt_id','quest_attempt_id')]):
            raise ValueError('native_prep_task_or_attempt_changed')
        check(runtime,ROLE)
        report=reader.analyze(frame['original_path'],frame_id=frame['frame_id']);runtime.validate_frame(frame)
        if report['scene']!='team_confirmation' or report['frame_sha256']!=frame['sha256']:raise ValueError('native_prep_normal_team_pixels_required')
        controls=[deepcopy(c) for c in report['controls'] if c['role']==ROLE]
        if len(controls)!=1:raise ValueError('native_prep_caption_missing_or_ambiguous')
        quest=entry.state['contract']['settings']['quest_identity']
        controls[0]['binding']=dict(quest_identity=quest,party_generation=state['party_generation'],quest_attempt_id=runtime.task_binding['quest_attempt_id'])
        clock={k:frame['capture_started'][k] for k in ('host_id','boot_id','domain_id','source','unit')}
        clock.update(captured_ms=frame['capture_started']['now_ms'],published_ms=frame['consumer_readable']['now_ms'])
        value=dict(schema_version='automata-native-observation-2',frame_id=frame['frame_id'],owned_frame=deepcopy(frame),
            binding=binding_from_state(state),clock=clock,resolution=deepcopy(frame['resolution']),
            scene='team_confirmation',region='JP',quest_identity=quest,controls=controls,
            purpose='team_preparation_only_no_entry_or_battle_commit',production_accepted=False,
            preparation_report=report,source_evidence=source,producer=VERSION,
            projection_ms=(time.perf_counter()-started)*1000)
        runtime.validate_frame(frame);check(runtime,ROLE);runtime._pin_native(value)
        return value
