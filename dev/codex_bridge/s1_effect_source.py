"""Read the returned selection from TaskService.inspect_s1_support(original_request_id)."""
from copy import deepcopy

from execution_timing import valid_clock

DOMAINS=('source','domain_id','host_id','boot_id','unit')


def need(ok,reason):
    if not ok:raise ValueError(reason)


def original(inspected,ref):
    need(inspected.get('inspect_only') is True and inspected.get('device_dispatch') is False
         and inspected.get('status')=='failed' and inspected.get('stop_latched') is False
         and inspected.get('request_id')==inspected.get('original_request_id')==ref['request_id'],
         's1_effect_original_inspection_required')
    a=inspected.get('s1_attempt') or {}
    grant=inspected['s1_support']
    op=ref['operation_id']
    need(a.get('status')=='team_unknown' and a.get('owner_released') is True
         and a.get('input_reserved') is True and type(inspected.get('game_actions')) is int
         and inspected['game_actions']==1 and not a.get('team_consumption')
         and a.get('request_id')==ref['request_id'] and a.get('operation_id')==op
         and a.get('scope_id')==grant['scope_id'] and a.get('authorization_ref')==grant['authorization_ref']
         and grant['action']=='select_support','s1_effect_original_attempt_required')
    before,post,sel,ticket=a['support_frame'],a['team_frame'],a['selection'],a['ticket']
    expected=grant['device_binding']
    binding=before['binding']
    need(before['source']==post['source']=='mumu_native_raw_lossless_png'
         and before['device_session_id']==post['device_session_id']==a['binding']['device_session_id']
         and before['owner']==post['owner']==a['binding']['owner']
         and post['binding']==binding==a['binding']['device_binding'] and str(binding['instance'])==expected['instance']
         and binding['instance_identity'][2]==expected['created_timestamp']
         and post['lifecycle_generation']==before['lifecycle_generation']
         and post['capture_generation']>before['capture_generation'] and before['frame_id']!=post['frame_id'],
         's1_effect_original_owner_or_frames_changed')
    team=a.get('team') or {}
    need(team.get('status')=='unknown' and team.get('operation_id')==op
         and team.get('team_frame_id')==post['frame_id'] and team.get('team_sha256')==post['sha256']
         and sel['frame_sha256']==before['sha256'] and sel['frame_id']==before['frame_id']
         and sel['list_generation']==op+':'+before['frame_id']
         and ticket['kind']=='select_support' and ticket['action_id']==op
         and all(ticket['target'][k]==sel[k] for k in ('list_generation','candidate_id','row_id')),
         's1_effect_selection_or_poststate_changed')
    receipt=a['native_receipt']
    cmd=receipt['native_command']
    edge=cmd['boundary']
    need(receipt.get('kind')=='native_call_returned' and receipt.get('command_kind')=='tap'
         and receipt.get('actual_device_dispatch') is True and receipt.get('effect_confirmed') is False
         and type(cmd.get('sequence')) is int and cmd['sequence']>0 and cmd['sequence']==a['command_sequence']
         and edge['operation_id']==op,'s1_effect_original_native_return_required')
    clocks=[before['capture_started'],edge['at'],a['native_returned_at'],post['capture_started']]
    need(all(valid_clock(c) and all(c[k]==clocks[0][k] for k in DOMAINS) for c in clocks),
         's1_effect_original_clock_domain_changed')
    start,send,returned,after=(c['now_ms'] for c in clocks)
    need(start<=send<=returned<=after and type(edge['elapsed_ms']) is int and
         0<=edge['elapsed_ms']==send-start<=1500,'s1_effect_original_time_or_order_changed')
    return deepcopy(dict(task_id=inspected['task_id'],request_id=ref['request_id'],operation_id=op,
                         support_frame=before,initial_post_frame=post,selection=sel,native_receipt=receipt,
                         native_returned_at=a['native_returned_at']))
