"""Deterministic synthetic documents for interface review. No capture or input."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
from observation_contract import FIELDS
from legacy import digest

SAMPLE=b'SYNTHETIC-CONTRACT-FIXTURE-NOT-AN-IMAGE'


def examples():
    identity=dict(collector_id='SYNTHETIC-existing-collector',capture_session_id='SYNTHETIC-capture-1',
                  generation=1,device_session_id='SYNTHETIC-device-session')
    binding=dict(session_id='SYNTHETIC-session',plan_sha256='dfa40aa2a15ee37f30a6edfb5b1935e0cdb96b8455026f2407abbfb217082875',
        quest_attempt_id='SYNTHETIC-attempt',wave=1,turn=1,phase='awaiting_observation',state_version=1,identity_generation=0,card_generation=0)
    clock=dict(host_id='1'*64,boot_id='2'*64,domain_id='3'*64,source='windows.GetTickCount64',unit='ms',
               captured_ms=1000,published_ms=1020,unix_ms=1792800000000)
    fields={k:dict(status='unknown',value=None,evidence=[],verified_by=None) for k in FIELDS}
    values=dict(scene='battle_attack_marker',battle_context=dict(wave=1,turn=1),
        party_slots={'member'+str(i):i for i in range(1,7)},
        cards=[dict(slot=i+1,owner='member2',color=c,selectable=True) for i,c in enumerate('QAABA')],
        skills={'t1-skill-1':dict(available=True,cooldown=0,target_semantics_confirmed=True)},
        mystic_code=dict(id=210,level=10,order_change_ready=True))
    frame=dict(frame_id='SYNTHETIC-frame-1',sequence=1,sha256=hashlib.sha256(SAMPLE).hexdigest(),
               relative_path='synthetic-frame.bin',width=1280,height=720,evidence_kind='synthetic_test_double')
    for k,value in values.items():
        fields[k]=dict(status='candidate',value=value,verified_by=None,evidence=[dict(evidence_id='SYNTHETIC-'+k,
            frame_id=frame['frame_id'],frame_sha256=frame['sha256'],producer_id='SYNTHETIC-03',method='synthetic_fixture',
            model_sha256=None,confidence=None)])
    envelope=dict(schema_version='automata-observation-envelope-1',producer=dict(module='03',producer_id='SYNTHETIC-03',adapter_sha256='4'*64),
        binding=binding,clock=clock,lifecycle=dict(identity,status='running',started_ms=900,heartbeat_ms=1025,ended_ms=None),
        frame=frame,fields=fields)
    owner=dict(owner_id='SYNTHETIC-01',device_session_id=identity['device_session_id'],lease_id='SYNTHETIC-lease',
               lease_generation=1,host_id=clock['host_id'],boot_id=clock['boot_id'],domain_id=clock['domain_id'])
    action=dict(kind='skill',source_action_id='SYNTHETIC-frozen-plan-action',
                semantic=dict(kind='skill',actor_ref='member1',skill=3,target_ref='member2'))
    request=dict(schema_version='automata-adapter-request-1',reference_only=True,operation_id='SYNTHETIC-operation',
        action_id='SYNTHETIC-local-allowed-action',idempotency_key='SYNTHETIC-once',binding=deepcopy(binding),owner=owner,
        pre_frame=dict(frame_id=frame['frame_id'],frame_sha256=frame['sha256'],captured_ms=1000),action=action,deadline_ms=2500)
    receipt=dict(schema_version='automata-adapter-receipt-1',operation_id=request['operation_id'],action_id=request['action_id'],
        idempotency_key=request['idempotency_key'],request_sha256=digest(request),owner=deepcopy(owner),status='returned',
        dispatched_ms=1035,returned_ms=1040,transport_request_id=None,native_request_id_echoed=False,native_command=None,
        native_return={'synthetic_only':True},effect_confirmed=False)
    effect=dict(schema_version='automata-adapter-effect-1',operation_id=request['operation_id'],action_id=request['action_id'],
        request_sha256=digest(request),owner=deepcopy(owner),post_binding=dict(binding,state_version=2),
        post_frame=dict(frame_id='SYNTHETIC-frame-2',frame_sha256='5'*64,captured_ms=1050),post_observation_sha256='6'*64,
        field_evidence_ids=['SYNTHETIC-cooldown-after'],outcome='observed',source='observed_frame',
        local_verifier_id='SYNTHETIC-01-verifier',checkpoint_sha256=None)
    return dict(identity=identity,envelope=envelope,request=request,receipt=receipt,effect=effect)


def export():
    target=Path(__file__).parent/'examples';target.mkdir(exist_ok=True)
    for name,value in examples().items():
        (target/(name+'.json')).write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')
    (target/'synthetic-frame.bin').write_bytes(SAMPLE)


if __name__=='__main__':export()
