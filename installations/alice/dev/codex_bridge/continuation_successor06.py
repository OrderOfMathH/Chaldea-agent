"""Audit the existing, zero-input Support successor without changing B1.

No initializer, device, refund, scope renewal or registry migration here.
The original historical budget equation is checked by support_review_window06.
"""
from copy import deepcopy
import hashlib,json,re
from pathlib import Path
from legacy import digest

VERSION='s0-continuation06-20261105-1'

def need(value,reason):
    if not value:raise ValueError('s0_successor_'+reason)

def load(path):return json.loads(Path(path).read_bytes())

def committed_exists(service,parent):
    with service.registry.connect() as db:
        if not db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='entry_continuations'").fetchone():return False
        return any(json.loads(x[0]).get('status')=='continuation_created' for x in
            db.execute('SELECT body FROM entry_continuations WHERE parent=?',(parent,)))

def lineage(service,parent,request_id):
    with service.registry.connect() as db:
        if not db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='entry_continuations'").fetchone():return None
        rows=[json.loads(x[0]) for x in db.execute('SELECT body FROM entry_continuations WHERE parent=?',(parent,))]
        if not rows:return None
        need(len(rows)==1,'intent_not_unique');intent=rows[0]
        need(intent['reconciliation_request_id']==request_id and intent['status']=='continuation_created' and
             intent['task_created'] is True,'creation_not_committed')
        p=service._row(db,parent);t=service._row(db,intent['target_task_id'])
    b=service._bridge(parent)
    with b.store.connect() as db:s=b.store.state(db)
    receipt=s.get('entry_effect_reconciliations',{}).get(request_id)
    need(receipt and digest(receipt)==intent['receipt_sha256'],'receipt_changed')
    provenance=dict(task_id=parent,action_id=receipt['action_id'],reconciliation_request_id=request_id,receipt_sha256=digest(receipt))
    need(intent.get('continuation_parent')==provenance and t.get('continuation_parent')==provenance and
         t['run_family']==p['run_family'] and t['binding']==p['binding'] and t['frozen_budget']==p['frozen_budget'] and
         t['run_generation']==p['run_generation']+1 and t['previous_task_id']==parent,'target_provenance')
    child=service._bridge(t['task_id'])
    with child.store.connect() as db:
        c=child.store.state(db);child._check_plan(c)
        events=[json.loads(x[0]) for x in db.execute('SELECT body FROM events ORDER BY seq')]
        need(db.execute('SELECT count(*) FROM operations').fetchone()[0]==0,'operations_present')
        need(db.execute('SELECT count(*) FROM frames').fetchone()[0]==0,'execution_frames_present')
    need(b.store.stop_file.exists() and b.store.stop_file.stat().st_mtime_ns==
         service.entry_reconciliation_request(parent,request_id)['stop_mtime_ns'],'parent_STOP_changed')
    need(not child.store.stop_file.exists(),'child_STOP_present')
    need(c.get('continuation_parent')==provenance and c.get('continuation_checkpoint')==receipt,'checkpoint_changed')
    for k in ('session_id','plan_sha256','quest_attempt_id','cursor','used_actions','retry','party_generation','card_generation','wave','turn','turn_id','game_actions','native_v2_dispatches'):
        need(c.get(k)==s.get(k),'progress_changed:'+k)
    need(c['cursor']==0 and c['used_actions']==[] and c.get('phase') in ('entry','paused') and
         not any(c.get(k) for k in ('pending_operation','owned_runtime','collector_binding','observation','native_v2_observation',
             'supervised_trial','t1_lifecycle_trial','card_snapshot','native_v2_snapshot','native_v2_active','temporary_support_policy','player_entry_declaration')),
         'not_unexecuted_support_child')
    folder=Path(c['entry_session_path']).resolve()
    need(folder.is_relative_to(service.path(t['task_id']).resolve()),'entry_path')
    entry=load(folder/'state.json')
    need(receipt.get('outcome')=='player_support_restored' and entry==receipt['verified_checkpoint']['entry_state'] and
         entry['phase']=='support' and not entry.get('pending'),'support_checkpoint_changed')
    created=[x for x in events if x['event']=='entry_checkpoint_continued']
    need(len(created)==1 and created[0]['provenance']==provenance and
         created[0]['receipt']==c.get('entry_continuation_receipt') and
         created[0]['parent_STOP_preserved'] is True and created[0]['cost_events_copied'] is False,'creation_event_changed')
    cr=c['entry_continuation_receipt']
    need(cr['task_id']==t['task_id'] and cr['parent_task_id']==parent and cr['reconciliation_sha256']==digest(receipt) and
         cr['quest_attempt_id']==c['quest_attempt_id'] and cr['cursor']==0 and cr['used_actions']==[] and
         cr['input_granted'] is False,'creation_receipt_changed')
    for name in ('frozen-plan.json','task-marker.json'):
        need((service.path(t['task_id'])/name).is_file(),'target_file_missing:'+name)
    need(hashlib.sha256((service.path(t['task_id'])/'frozen-plan.json').read_bytes()).hexdigest()==p['binding']['file_sha256'],'frozen_plan_changed')
    need(load(service.path(t['task_id'])/'task-marker.json')==dict(task_id=t['task_id'],plan_sha256=p['binding']['plan_sha256']),'marker_changed')
    return dict(intent=intent,parent=p,task=t,state=c,receipt=receipt,events=events,entry=entry)

def owner_reservation(service,proof):
    """Existing original host: one claim, one acquiring event and frozen scope.

    No caller-supplied duration; execution_budget and claimed reservation must
    agree and fit that scope. Historical scopes are evidence, not reusable TTL.
    """
    t=proof['task'];events=proof['events'];folder=service.path(t['task_id'])
    amount=t.get('execution_budget',{}).get('timeout_ms',0) if t.get('owner_launch_claimed') else t.get('session_reserved_ms',0)
    if not t.get('owner_launch_claimed'):
        need(amount==0 and not t.get('startup'),'unclaimed_reservation');return 0
    scope_path=folder/'owner-scope.json';raw=scope_path.read_bytes();scope=json.loads(raw)
    need(hashlib.sha256(raw).hexdigest()==t['startup']['scope_sha256'],'owner_scope_digest')
    need(scope['schema']=='automata-task-owner-launch-scope-1' and scope['task_id']==t['task_id'] and
         Path(scope['root']).resolve()==service.directory and scope['binding']==t['binding'] and
         scope['budget']==t['frozen_budget'] and scope['run_generation']==t['run_generation'] and
         scope['permission']=='capture_calibration_only' and scope['max_frames']==1 and
         scope['runtime_event'] is None and scope['collector'] is None,'owner_scope_not_S0')
    from execution_timing import CLOCK,valid_clock
    a,z=scope['issued'],scope['expires']
    need(valid_clock(a) and valid_clock(z) and all(a[k]==z[k] for k in CLOCK) and
         0<z['now_ms']-a['now_ms']<=60000 and scope['operator'] and scope['user_authorization_ref'],'owner_scope_clock')
    need(type(amount)is int and 0<amount<=z['now_ms']-a['now_ms'] and
         t.get('execution_budget',{}).get('timeout_ms')==amount,'reservation_amount')
    start=[x for x in events if x['event']=='owner_launch_state' and x.get('state')=='not_connected']
    need(len(start)==1 and start[0].get('reason')=='acquiring_original_01_owner','reservation_once')
    allowed={'entry_checkpoint_continued','owner_launch_state','owner_launch_failed','pause_requested','task_pause_requested'}
    need(all(x['event'] in allowed and not x.get('device_dispatch') for x in events),'unexplained_child_event')
    need(t['status']=='paused' and t.get('requires_reconciliation') is True and t.get('owner_launch_claimed') is True and
         t['startup'].get('owner_released') is True and t['startup'].get('device_connected') is False and
         t['startup'].get('state')=='stopped' and proof['state']['phase']=='paused','owner_release_or_pause_missing')
    ended=[x for x in events if x['event']=='owner_launch_state' and x.get('state')=='stopped']
    need(len(ended)==1 and ended[0].get('owner_released') is True and ended[0].get('device_connected') is False,'release_event')
    launch=load(folder/'owner-launch.json')
    need(set(launch)=={'root','task_id','scope_file'} and Path(launch['root']).resolve()==service.directory and
         launch['task_id']==t['task_id'] and Path(launch['scope_file']).resolve()==scope_path.resolve(),'launch_provenance')
    journal=[json.loads(x) for x in (folder/'owner01/events.jsonl').read_bytes().splitlines()]
    allowed_owner={'command_requested','command_returned','host_vm_binding_verified','native_capture_leaf_connected',
        'connected','native_capture_leaf_closed','capture_lifecycle_ended','disconnected'}
    need(journal and all(x['event'] in allowed_owner for x in journal),'owner_not_precapture_readonly')
    connected=[x for x in journal if x['event']=='connected'];released=[x for x in journal if x['event']=='disconnected']
    need(len(connected)==len(released)==1 and released[0].get('android_app_changed') is False and
         all(x['session_id']==connected[0]['session_id'] for x in journal),'owner_journal_session')
    calls=[x for x in journal if x['event']=='command_requested'];returns=[x for x in journal if x['event']=='command_returned']
    need(sorted(x['sequence'] for x in calls)==list(range(1,len(calls)+1)) and calls and
         sorted(x['sequence'] for x in returns)==sorted(x['sequence'] for x in calls),'owner_command_pairing')
    need(all(valid_clock(x['clock']) and all(x['clock'][k]==a[k] for k in CLOCK) and
         z['now_ms']-amount<=x['clock']['now_ms']<=z['now_ms'] for x in journal),'owner_reservation_clock')
    serial=connected[0]['binding']['serial'];instance=scope['device_config']['instance'];package=connected[0]['binding']['package']
    from device_session import binding_script
    for call in calls:
        argv=call['argv'];exe=Path(argv[0]);tail=argv[1:]
        need(exe.parent==Path(scope['device_config']['install'])/'nx_main','owner_command_installation')
        if exe.name.lower()=='mumumanager.exe':
            good=tail==['info','-v','all'] or tail==['adb','--vmindex',str(instance),'--cmd','exec-out cat /proc/sys/kernel/random/boot_id']
        else:
            good=exe.name.lower()=='adb.exe' and tail==['connect',serial]
            if exe.name.lower()=='adb.exe' and tail[:2]==['-s',serial]:
                command=tail[2:];good=command in (['get-state'],['shell','am','get-current-user'])
                good=good or (len(command)==7 and command[:5]==['shell','pm','list','packages','--user'] and
                    command[5].isdigit() and command[6]==package)
                if len(command)==4 and command[:3]==['exec-out','sh','-c']:
                    match=re.search('__AUTOMATA_([0-9a-f]{32})_',command[3])
                    good=bool(match and command[3]==binding_script(match[1]))
        need(good,'owner_command_not_original_readonly')
    return amount

def audit_delta(service,parent,request_id,expected,ledger):
    """Verify exact historical ledger plus ONLY the proven successor capacity."""
    from support_review_window06 import accounting
    proof=lineage(service,parent,request_id)
    need(proof is not None,'unexplained_family_change')
    child=proof['task'];target=child['task_id'];need(target not in ledger,'target_in_historical_baseline')
    duration=owner_reservation(service,proof)
    current=accounting(service,parent);later=deepcopy(ledger)
    if duration:
        row=dict(run_family=child['run_family'],binding=child['binding'],frozen_budget=child['frozen_budget'],
            run_generation=child['run_generation'],session_reserved_ms=duration,charges=[],
            entry_poststate_scopes=deepcopy(ledger[parent]['entry_poststate_scopes']),
            current_support_windows=deepcopy(ledger[parent]['current_support_windows']))
        later[target]=row
    # Zero-input observation windows on the same existing child are independently
    # journalled below; they do not modify the original owner reservation.
    from continuation_support06 import window_delta
    settled={}
    extra=window_delta(service,proof,expected,duration,settled=settled)
    if extra:
        need(target in later,'observation_without_original_owner_history')
        later[target]['session_reserved_ms']+=extra
    need(current==later,'budget_journal_delta_unproven')
    budget=deepcopy(expected);budget['used']['timeout_ms']+=duration+extra
    from task_runs import s0_time_budget
    current_budget=service.family_budget(parent)
    from s0_prefix_projection import project
    from registration import registration_evidence
    time_evidence=registration_evidence(service,proof,current_budget['time_batches'])
    budget=project(s0_time_budget,budget,current_budget['time_batches'],settled=settled,evidence=time_evidence)
    need(budget['used']['timeout_ms']<=budget['total']['timeout_ms'],'family_ceiling_exceeded')
    budget['remaining']['timeout_ms']=budget['total']['timeout_ms']-budget['used']['timeout_ms']
    need(current_budget==budget,'complete_family_changed')
    from task_runs import family_rows
    with service.registry.connect() as db:rows=family_rows(db,child['run_family'])
    need(all(x['binding']==child['binding'] and x['frozen_budget']==child['frozen_budget'] and
        (x['task_id']==target or x['run_generation']<=proof['parent']['run_generation']) for x in rows),'unexplained_family_member')
    return dict(schema='automata-s0-successor-audit06-1',continuation_id=proof['intent']['request_id'],child_task_id=target,
        original_owner_reserved_ms=duration,observation_reserved_ms=extra,game_input_delta=0,
        historical_budget_sha256=digest(expected),current_budget_sha256=digest(budget),creation_completed=True,
        child_status=child['status'],requires_reconciliation=child.get('requires_reconciliation',False),
        initializer_called=False,budget_refunded=False,input_granted=False)

def inspect_created(service,intent,request,parent,state,receipt):
    proof=lineage(service,parent['task_id'],request['request_id'])
    need(proof is not None and proof['intent']==intent,'intent_changed')
    # Full original receipt audit ran before this function. Never rewrite target,
    # its registry row, old receipt, or immutable creation intent on an inspect.
    return dict(intent,retry_allowed=False,creation_completed=True,child_status=proof['task']['status'],
        child_phase=proof['state']['phase'],requires_reconciliation=proof['task'].get('requires_reconciliation',False),
        requires_current_owner_revalidation=True,initializer_called=False,input_granted=False)
