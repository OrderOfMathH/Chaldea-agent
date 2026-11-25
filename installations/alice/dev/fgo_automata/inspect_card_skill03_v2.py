"""Original inspect producer extension and pure offline continuity validation.

No frame capture or device service is constructed here. Consumers must still
use their original source/clock/operation checks. This module never accepts or
publishes a frame, invents entity IDs, or supplies a current clock to recordings.
"""
from copy import deepcopy
from pathlib import Path
import hashlib

APP=Path(__file__).resolve().parent
VERSION='inspect-card-skill03-2'
BASE_PIN='a2e4e1004aa167b690b115e3f490a101cc448a13461bcc7153902bd4fe3fee27'
CONTEXT=('session_id','plan_sha256','quest_attempt_id','wave','turn','party_generation','card_generation')

def inspect_card_candidates(runtime,frame,reader,*,inspect_operation_id,expected_code_sha256,stage='inspect_effect'):
    """Same original API, preserving original 02 join + runtime validations.

    Native per-card state remains unsupported until calibrated; original owner
    and color evidence still work. This is not a trusted-source registration.
    """
    if hashlib.sha256(Path(__file__).read_bytes()).hexdigest()!=expected_code_sha256:
        raise ValueError('fixed_inspect_card_skill03_required')
    from inspect_cards03_v1 import inspect_card_candidates as base
    report=base(runtime,frame,reader,inspect_operation_id=inspect_operation_id,
                expected_code_sha256=BASE_PIN,stage=stage)
    report.update(version=VERSION,frame_id=frame['frame_id'],frame_sha256=frame['sha256'],
        source_domain='native_original_owner_frame',inspect_operation_id=inspect_operation_id,
        generations=deepcopy(report['continuity']['context']),state_reader_status='unsupported',
        state_reader_reason='native_card_state_positive_and_selected_layout_uncalibrated')
    for row in report['cards']:
        row.update(observation_instance=f"{frame['frame_id']}:{row['slot']}",
            selected_order=None,selection_state='unknown',disabled=None,selectable=None,entity_id=None,
            state_roi_original_xywh=None,
            appearance_roi_original_xyxy=deepcopy((row.get('raw_candidate') or {}).get('xyxy')),
            unknown_reasons=['native_state_roi_uncalibrated','positive_preinput_selectability_missing',
                             'physical_entity_binding_not_run'])
    return report

def validate_inspect_back_evidence(*,frames,operations,context,evidence_kind):
    """Validate four original evidence records and two original operation leaves.

    frames: preinspect, cards, preback, skill_home; reports must carry source
    SHA/frame ID, domain, full original dimensions, clock domain, observed scene,
    context, and positive card completeness for cards/preback. operations retain
    ORIGINAL native_route/native_steps/native_v2_commit; journal_verified and
    intervening_inputs are evidence summaries from the original private journal
    verifier, not Store fields or authorization. This checks field consistency,
    NOT the authenticity of arbitrary dictionaries. Synthetic inputs are
    explicitly labelled and cannot produce current readiness.
    """
    result=dict(version=VERSION,status='unknown',candidate=False,accepted=False,
        production_accepted=False,current_clock=None,device_dispatch=False,
        evidence_kind=evidence_kind,reasons=[],checked_links=[],first_skill_ready=None,
        source_admission_performed=False,original_runtime_validation_required=True)
    reasons=result['reasons']
    def need(ok,reason):
        if not ok:reasons.append(reason)
        return ok
    if evidence_kind not in ('historical','synthetic_contract','original_owner_evidence'):
        reasons.append('explicit_evidence_kind_required');return result
    if not isinstance(frames,dict) or set(frames)!= {'preinspect','cards','preback','skill_home'}:
        reasons.append('four_explicit_stage_frames_required');return result
    if any(not isinstance(context.get(k), (int,str)) or isinstance(context.get(k),bool) for k in CONTEXT):
        reasons.append('original_context_incomplete')
    if context.get('wave')!=1 or context.get('turn')!=1:
        reasons.append('only_initial_w1_t1_supported')
    expected={'preinspect':'battle_attack_marker','cards':'battle_cards','preback':'battle_cards','skill_home':'battle_attack_marker'}
    sources=[]
    for name,frame in frames.items():
        need(frame.get('scene')==expected[name],name+':scene_unknown')
        need(bool(frame.get('frame_id')) and isinstance(frame.get('frame_sha256'),str) and len(frame['frame_sha256'])==64,name+':source_missing')
        need(frame.get('context')==context,name+':generation_changed')
        need(frame.get('source_verified') is True,name+':original_source_not_verified')
        need(frame.get('selected_entities')==[],name+':selection_state_or_intervening_input_unknown')
        if name in ('cards','preback'):
            cards=frame.get('cards') or []
            need(len(cards)==5 and sorted(c.get('slot',0) for c in cards)==[1,2,3,4,5],name+':five_distinct_slots_required')
            need(frame.get('five_slots_complete_candidate') is True,name+':full_hand_unknown')
            need(all(c.get('owner') and c.get('color') in ('B','A','Q') for c in cards),name+':owner_or_color_unknown')
        clock=frame.get('capture_started') or {}
        need(all(clock.get(k) is not None for k in ('host_id','boot_id','domain_id','source','unit','now_ms')) and
             clock.get('unit')=='ms' and type(clock.get('now_ms')) is int,name+':original_millisecond_clock_missing')
        sources.append((frame.get('source_domain'),frame.get('dimensions'),frame.get('device_binding'),
                        {k:clock.get(k) for k in ('host_id','boot_id','domain_id','source','unit')}))
    need(sources[0][0]=='native_original_owner_frame' and sources[0][1]==[2560,1440], 'native_domain_not_reference_video')
    need(bool(sources[0][2]) and all(s==sources[0] for s in sources), 'source_or_device_or_clock_domain_changed')
    pre,cards,back,home=[frames[k] for k in ('preinspect','cards','preback','skill_home')]
    need(cards.get('cards')==back.get('cards'),'current_hand_changed_between_inspect_and_back')
    tc=(cards.get('capture_started') or {}).get('now_ms');tb=(back.get('capture_started') or {}).get('now_ms')
    need(type(tc)is int and type(tb)is int and tc<=tb,'preback_precedes_inspect_effect')
    if not isinstance(operations,list) or len(operations)!=2:
        reasons.append('exact_original_inspect_and_back_operations_required');return result
    for op,role,before,after in zip(operations,('inspect_cards','back_from_cards'),(pre,back),(cards,home)):
        need(op.get('context')==context and bool(op.get('operation_id')),role+':operation_context_missing')
        need(op.get('status')=='effect_confirmed',role+':effect_not_committed')
        need(op.get('native_route')==[role],role+':route_changed')
        steps=op.get('native_steps') or []
        if not need(len(steps)==1,role+':single_leaf_required'):continue
        step=steps[0];receipt=step.get('receipt') or {}
        need(step.get('role')==role and step.get('status')=='returned' and receipt.get('actual_device_dispatch') is True and
             receipt.get('command_kind')=='tap',role+':returned_receipt_missing')
        commit=(op.get('native_v2_commit') or {}).get('receipt') or {}
        need(step.get('frame_id')==before.get('frame_id') and commit.get('frame_id')==after.get('frame_id') and
             commit.get('operation_id')==op.get('operation_id') and commit.get('effect_confirmed') is True,
             role+':frame_links_wrong')
        t0=(before.get('capture_started') or {}).get('now_ms');t1=(after.get('capture_started') or {}).get('now_ms')
        td=step.get('dispatched_ms');tr=step.get('returned_ms')
        need(all(type(t)is int for t in (t0,t1,td,tr)) and t0<=td<=tr<t1,role+':ordered_original_clocks_required')
        need(op.get('journal_verified') is True and op.get('intervening_inputs')==[],role+':original_journal_gap')
        result['checked_links'].append(dict(role=role,operation_id=op.get('operation_id'),before=before.get('frame_id'),after=after.get('frame_id')))
    need(operations[0].get('operation_id')!=operations[1].get('operation_id'),'distinct_operations_required')
    if not reasons:result.update(status='candidate',candidate=True)
    return result
