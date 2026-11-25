"""Read the stopped six-person inspect source from its original operation and append-only journal."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path

from execution_native import require
from execution_pages import digest
from execution_entry_reconcile import completed_enter_proof

PLAN='alice-max-t1-independent-test-20261029'
FILE='ca54cfe5fec1f8ee16a43a3e97162b4d26ebff031900471889e7d4070bd7873c'


def released_owner(service,task_id):
    health=json.loads((service.directory/'session-host/state.json').read_bytes())
    require(health.get('task_id')==task_id and health.get('phase')=='stopped' and health.get('owner_released') is True and
            all(health.get(k) is False for k in ('owner_attached','lease_held','device_connected')),
            'inspect_post_original_owner_release_required')
    return {k:health[k] for k in ('task_id','phase','owner_released','owner_attached','lease_held','device_connected')}


def stop_identity(bridge):
    stat=bridge.store.stop_file.stat()
    return dict(mtime_ns=stat.st_mtime_ns,ctime_ns=stat.st_ctime_ns)


def check_task_binding(service, task_id, state):
    with service.registry.connect() as db:
        task=service._row(db,task_id)
    b=task['binding']
    require(b['file_sha256']==FILE and b['plan_sha256']==state['plan_sha256'] and
            hashlib.sha256(Path(task['frozen_path']).read_bytes()).hexdigest()==FILE,
            'inspect_post_alice_frozen_file_required')


def six_source(bridge, state, op):
    pre=op['pre_observation'];before=pre['owned_frame'];step=op['native_steps'][0]
    trial=state.get('supervised_trial') or {};auth=trial.get('authorization') or {}
    require(state['handoff']['plan']['plan_id']==PLAN and state['turn_index']==0 and state['wave']==state['turn']==1 and
            trial.get('used')==1 and trial.get('leaves')=={'inspect_cards':1} and
            auth.get('stop_at')=={'kind':'first_leaf'} and auth.get('leaf_limits')=={'inspect_cards':1} and
            auth.get('max_inputs')==1 and auth.get('action_refs')==[] and auth.get('evidence_kind')=='supervised_real' and
            set(auth.get('costs',{}))=={'ap','entries','retreats','refills','quartz','command_spells'} and
            all(type(n) is int and n==0 for n in auth['costs'].values()) and auth.get('owner')==op['owned_binding'] and
            auth.get('scope')==op['owned_scope'] and auth.get('device')==before['binding'],
            'inspect_post_original_alice_first_leaf_trial_required')
    require(step.get('binding')=={'purpose':'card_gate'} and step['receipt'].get('actual_device_dispatch') is True and
            step['receipt'].get('command_kind')=='tap' and not op.get('effect_confirmed') and pre['pinned'] is True and
            pre['source']=='supervised_battle_marker03' and pre['purpose']=='card_gate' and
            pre['battle_context']=={'wave':1,'turn':1} and pre['source_evidence']['original_sha256']==before['sha256'] and
            pre['source_evidence']['byte_conversion_verified'] is True,'inspect_post_original_native_leaf_required')
    marker=pre['battle_marker_report'];party=pre['party_continuity'];entry=completed_enter_proof(state)
    require(entry and entry['action']['kind']=='enter_quest' and party['enter_action']==entry['action'] and
            party['receipt']['action_id']==entry['action']['action_id'] and
            party['receipt']['receipt'].get('actual_device_dispatch') is True and
            party['events_sha256']==entry['report']['party_continuity']['events_sha256'] and
            party['owner_events_sha256']==entry['report']['party_continuity']['owner_events_sha256'] and
            party['source_team_report']==entry['report']['party_continuity']['source_team_report'] and
            party['source_team_report']['frame_sha256']==party['source_proof']['original_sha256'] and
            pre['front']==party['front'] and pre['party_slots']==party['party_slots'] and
            marker['frame_id']==before['frame_id']==pre['frame_id'] and marker['frame_sha256']==before['sha256'] and
            marker['scene']=='battle_attack_marker','inspect_post_original_enter_six_slots_required')
    from card_appearance_join import observed_front_join
    from battle_marker03_v1 import _bind_six_observed_members
    observed_front_join(party,marker)
    require(_bind_six_observed_members(party['source_team_report'],marker,state['handoff']['plan'])==party['party_slots'],
            'inspect_post_frozen_six_member_join_changed')
    root=bridge.store.directory.resolve()
    names=(entry['source_task_id'],entry['source_entry_name'],entry['action']['frame_id'])
    require(all(isinstance(n,str) and n not in ('','.','..') and Path(n).name==n for n in names) and
            names[0]!=root.name,'inspect_post_original_enter_parent_required')
    old=root.parent/names[0]
    owner=Path(entry['selection_frame']['original_path']).resolve().parent
    require(owner.is_relative_to(old) and
            hashlib.sha256((old/names[1]/'events.jsonl').read_bytes()).hexdigest()==party['events_sha256'] and
            hashlib.sha256((owner/'events.jsonl').read_bytes()).hexdigest()==party['owner_events_sha256'],
            'inspect_post_original_enter_journal_changed')
    team_path=owner/(names[2]+'.png')
    team_frame=json.loads(team_path.with_suffix('.json').read_bytes())
    require(team_frame['frame_id']==names[2] and Path(team_frame['original_path']).resolve()==team_path and
            hashlib.sha256(team_path.read_bytes()).hexdigest()==team_frame['sha256']==party['source_team_report']['frame_sha256'],
            'inspect_post_original_enter_team_png_changed')
    path=Path(before['original_path']).resolve()
    require(path.is_relative_to(bridge.store.directory.resolve()) and path.stem==before['frame_id'] and
            json.loads(path.with_suffix('.json').read_bytes())==before and
            hashlib.sha256(path.read_bytes()).hexdigest()==before['sha256'],'inspect_post_preframe_path_changed')
    journal=[json.loads(line) for line in (path.parent/'events.jsonl').read_bytes().splitlines() if line]
    inputs=[e for e in journal if e['event'].startswith('input_') and
            e.get('clock',{}).get('now_ms',-1)>=before['capture_started']['now_ms']]
    require([e['event'] for e in inputs]==['input_dispatch','input_return'] and
            all(e['session_id']==before['device_session_id'] and all(e['clock'][k]==before['capture_started'][k]
                for k in ('host_id','boot_id','domain_id','source','unit')) for e in inputs) and
            inputs[0].get('actual_device_dispatch') is True and inputs[0].get('gesture') is None and
            inputs[0]['point']==[int(v) for v in step['point']] and
            step['dispatched_ms']<=inputs[0]['clock']['now_ms']<=inputs[1]['clock']['now_ms']<=step['returned_ms'],
            'inspect_post_only_original_inspect_return_required')


def original(service, ref):
    from execution_inspect_reconcile import get_request,original as returned
    bridge=service._bridge(ref['parent_task_id'])
    req=get_request(bridge,ref['review_id'])
    with bridge.store.connect() as db:
        state=bridge.store.state(db)
    check_task_binding(service,ref['parent_task_id'],state)
    op,before=returned(bridge,state,new_request=True)
    require(state['handoff']['plan']['plan_id']==PLAN and len(state['handoff']['plan']['party'])==6 and
            req['task_id']==ref['parent_task_id'] and req['request_id']==ref['review_id'] and
            req['original_owner_release']['task_id']==ref['parent_task_id'] and req['parent_stop']==stop_identity(bridge) and
            op['operation_id']==req['operation_id']==ref['operation_id'] and
            op==req['original_operation'] and digest(op)==req['operation_sha256']==ref['operation_sha256'],
            'inspect_post_original_request_changed')
    return dict(source_ref=deepcopy(ref),before=before,operation=op,entry_task_id=completed_enter_proof(state)['source_task_id'])
