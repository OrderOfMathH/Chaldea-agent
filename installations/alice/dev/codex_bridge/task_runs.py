"""Explicit run generations; budgets are summed from original 01 journals."""
import hashlib,json,os
from copy import deepcopy
from pathlib import Path
from store import Store

CONTROL_TIME_BATCH_ID='control-time-20261031-sentinel-b301f883-extra20m-1'
CONTROL_TIME_SECOND_BATCH_ID='control-time-20261031-ooku-t1-extra10m-2'
CONTROL_TIME_S0_BATCH_ID='control-time-20261105-support-s0-extra27955ms-3'
CONTROL_TIME_S0_FAMILY='b0b62e2d7eabc2789eecbf6a1040c9d22355788ba7b4e9206b0a8051adcf353d'
CONTROL_TIME_S0_SCOPE=dict(child_task_id='historical-child-not-shipped',
    timeout_ms=60000,max_frames=1,max_inputs=0,lifecycle_actions=0)
# Fixed proposals only; availability is not user authorization or scope renewal.
CONTROL_TIME_BATCHES=((CONTROL_TIME_BATCH_ID,1200000,1200000),
                      (CONTROL_TIME_SECOND_BATCH_ID,2400000,600000),
                      (CONTROL_TIME_S0_BATCH_ID,3000000,27955))
CONTROL_TIME_BASIC_FAMILY='22732c027abd971ddff305762dc7a994283bc61c94c5a01d7712d93afc0655df'
CONTROL_TIME_BASIC_PLAN='201d6812ec9e3e4b48dc64fd6c35be0e747015b4bdfd320be8834497a5b1acb6'
CONTROL_TIME_BASIC_BATCH=('control-time-20261110-basic-completion-extra15m-1',600000,900000)
CONTROL_TIME_BASIC_SECOND_BATCH=('control-time-20261110-basic-completion-extra15m-2',1500000,900000)
CONTROL_TIME_BASIC_THIRD_BATCH=('control-time-20261110-basic-completion-extra15m-3',2400000,900000)
CONTROL_TIME_BASIC_FOURTH_BATCH=('control-time-20261110-basic-completion-extra15m-4',3300000,900000)
CONTROL_TIME_BASIC_FIFTH_BATCH=('control-time-20261111-basic-completion-extra15m-5',4200000,900000)
CONTROL_TIME_BASIC_SIXTH_BATCH=('control-time-20261111-basic-completion-extra15m-6',5100000,900000)
ENTRY_BASIC_BATCH_ID='entry-20261110-basic-support-expired-retry-1'
CONTROL_INPUT_BASIC_BATCH_ID='control-input-20261110-basic-completion-extra50-refresh3-1'


def control_input_batches(db,family):
    if not db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='family_control_input_batches'").fetchone():return []
    return [json.loads(r[0]) for r in db.execute('SELECT body FROM family_control_input_batches WHERE family=? ORDER BY rowid',(family,))]


def control_input_totals(batches,frozen,family,plan_sha256,scope):
    total={k:frozen[k] for k in ('max_inputs','support_refreshes')}
    if not batches:return total
    if (len(batches)!=1 or total!=dict(max_inputs=50,support_refreshes=1) or
            family!=CONTROL_TIME_BASIC_FAMILY or plan_sha256!=CONTROL_TIME_BASIC_PLAN or
            scope!=dict(first_turn=1,last_turn=1,plan_sha256=CONTROL_TIME_BASIC_PLAN)):
        raise ValueError('unknown_control_input_batch')
    batch=batches[0];extra=dict(max_inputs=50,support_refreshes=3)
    effective={k:total[k]+extra[k] for k in total}
    if (batch.get('batch_id')!=CONTROL_INPUT_BASIC_BATCH_ID or batch.get('run_family')!=family or
            batch.get('plan_sha256')!=plan_sha256 or batch.get('scope')!=scope or
            batch.get('expected_total')!=total or batch.get('additional')!=extra or batch.get('effective_total')!=effective or
            not all(isinstance(batch.get(name),dict) and set(batch[name])==set(total) and
                all(type(v) is int for v in batch[name].values())
                for name in ('expected_total','expected_used','additional','effective_total')) or
            any(not 0<=batch['expected_used'][k]<=total[k] for k in total) or
            batch.get('resources_added') is not False or batch.get('budget_refunded') is not False or
            batch.get('automatic_renewal') is not False):raise ValueError('unknown_control_input_batch')
    return effective


def entry_batches(db,family):
    if not db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='family_entry_batches'").fetchone():return []
    return [json.loads(r[0]) for r in db.execute('SELECT body FROM family_entry_batches WHERE family=? ORDER BY rowid',(family,))]


def entry_total(batches,frozen_entries,family,plan_sha256,scope):
    if not batches:return frozen_entries
    expected_scope=dict(first_turn=1,last_turn=1,plan_sha256=CONTROL_TIME_BASIC_PLAN)
    if (len(batches)!=1 or frozen_entries!=1 or family!=CONTROL_TIME_BASIC_FAMILY or
            plan_sha256!=CONTROL_TIME_BASIC_PLAN or scope!=expected_scope):
        raise ValueError('unknown_entry_batch')
    batch=batches[0]
    if (batch.get('batch_id')!=ENTRY_BASIC_BATCH_ID or batch.get('run_family')!=family or
            batch.get('plan_sha256')!=plan_sha256 or batch.get('scope')!=scope or
            any(type(batch.get(k)) is not int or batch[k]!=v for k,v in
                dict(expected_total_entries=1,expected_used_entries=1,additional_entries=1,effective_total_entries=2).items()) or
            batch.get('budget_refunded') is not False or batch.get('resources_added') is not False or
            batch.get('automatic_renewal') is not False):raise ValueError('unknown_entry_batch')
    return 2


def control_time_specs(family,plan_sha256,scope):
    if family==CONTROL_TIME_BASIC_FAMILY:
        if plan_sha256!=CONTROL_TIME_BASIC_PLAN or scope!=dict(first_turn=1,last_turn=1,plan_sha256=CONTROL_TIME_BASIC_PLAN):
            raise ValueError('basic_control_time_plan_scope_changed')
        return (CONTROL_TIME_BASIC_BATCH,CONTROL_TIME_BASIC_SECOND_BATCH,CONTROL_TIME_BASIC_THIRD_BATCH,CONTROL_TIME_BASIC_FOURTH_BATCH,CONTROL_TIME_BASIC_FIFTH_BATCH,CONTROL_TIME_BASIC_SIXTH_BATCH)
    return CONTROL_TIME_BATCHES


def control_time_total(batches,frozen_ms,family,plan_sha256,scope):
    """Sum explicit additions in order, including unchanged historical receipts."""
    total=frozen_ms
    for batch in batches:
        extra=batch.get('additional_ms')
        if (not isinstance(batch.get('batch_id'),str) or not batch['batch_id'].strip() or
            type(extra) is not int or extra<=0 or
            type(batch.get('expected_total_ms')) is not int or batch['expected_total_ms']!=total or
            batch.get('effective_total_ms')!=total+extra or
            batch.get('run_family')!=family or batch.get('plan_sha256')!=plan_sha256 or batch.get('scope')!=scope or
            batch.get('automatic_renewal') is not False or batch.get('resources_added') is not False):
            raise ValueError('invalid_control_time_batch')
        total+=extra
    return total


def s0_time_budget(budget,batches):
    """Compare a historical snapshot across the single fixed S0 addition.

    Earlier windows retain their original totals. The new batch applies only
    at/after its recorded used value; callers still compare the complete ledger.
    `batches` comes from family_budget, which validates the original batch table.
    """
    result=deepcopy(budget);old=result['time_batches'];later=batches[len(old):]
    if batches[:len(old)]!=old or any(b['batch_id']!=CONTROL_TIME_S0_BATCH_ID for b in later):
        raise ValueError('s0_time_batch_history_changed')
    for batch in later:
        if result['used']['timeout_ms']<batch['expected_used_ms']:continue
        if result['total']['timeout_ms']!=batch['expected_total_ms']:
            raise ValueError('s0_time_batch_total_changed')
        result['total']['timeout_ms']=batch['effective_total_ms']
        result['remaining']['timeout_ms']+=batch['additional_ms']
        old.append(deepcopy(batch))
    return result


def ensure_time_batch_table(db,backup_directory):
    """Explicit append API only; transactional v1 migration with exact body backup."""
    old=db.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='family_time_batches'").fetchone()
    if not old:
        db.execute('CREATE TABLE family_time_batches(id TEXT PRIMARY KEY,family TEXT NOT NULL,body TEXT NOT NULL)')
        return
    unique_family=False
    for row in db.execute('PRAGMA index_list(family_time_batches)'):
        if row[2] and [r[2] for r in db.execute('PRAGMA index_info("'+row[1].replace('"','""')+'")')]==['family']:
            unique_family=True
    if not unique_family:return
    rows=db.execute('SELECT rowid,id,family,body FROM family_time_batches ORDER BY rowid').fetchall()
    payload=dict(schema='control-time-table-v1-backup-1',original_sql=old[0],rows=rows)
    raw=json.dumps(payload,ensure_ascii=False,sort_keys=True).encode('utf-8')
    checksum=hashlib.sha256(raw).hexdigest();folder=Path(backup_directory);folder.mkdir(parents=True,exist_ok=True)
    path=folder/('family-time-v1-'+checksum+'.json')
    if path.exists():
        if path.read_bytes()!=raw:raise ValueError('time_batch_migration_backup_changed')
        # A previous transaction may have aborted after writing this backup.
        with path.open('r+b') as f:f.flush();os.fsync(f.fileno())
    else:
        with path.open('xb') as f:f.write(raw);f.flush();os.fsync(f.fileno())
    db.execute('CREATE TABLE family_time_batches_v2_pending(id TEXT PRIMARY KEY,family TEXT NOT NULL,body TEXT NOT NULL)')
    db.execute('INSERT INTO family_time_batches_v2_pending(rowid,id,family,body) SELECT rowid,id,family,body FROM family_time_batches ORDER BY rowid')
    if db.execute('SELECT rowid,id,family,body FROM family_time_batches_v2_pending ORDER BY rowid').fetchall()!=rows:
        raise ValueError('time_batch_migration_body_changed')
    db.execute('DROP TABLE family_time_batches')
    db.execute('ALTER TABLE family_time_batches_v2_pending RENAME TO family_time_batches')
    db.execute('CREATE TABLE IF NOT EXISTS control_time_schema_audit(id TEXT PRIMARY KEY,body TEXT NOT NULL)')
    audit=dict(from_version=1,to_version=2,backup_path=str(path.resolve()),backup_sha256=checksum,
               old_rows=len(rows),old_body_preserved=True,accounting_source='family_time_batches')
    db.execute('INSERT INTO control_time_schema_audit VALUES(?,?)',('family-time-v2',json.dumps(audit,sort_keys=True)))

def time_batches(db,family):
    if not db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='family_time_batches'").fetchone():return []
    return [json.loads(r[0]) for r in db.execute('SELECT body FROM family_time_batches WHERE family=? ORDER BY rowid',(family,))]


def family_rows(db,family):
    return [item for item in (json.loads(r[0]) for r in db.execute(
        "SELECT body FROM tasks WHERE json_type(body)!='object' OR json_extract(body,'$.run_family')=?",(family,)))
        if item.get('run_family')==family]


def usage(service,rows,budget):
    frozen=dict(budget);budget=dict(budget);batches=[]
    if rows:
        with service.registry.connect() as db:
            batches=time_batches(db,rows[0]['run_family'])
            entries=entry_batches(db,rows[0]['run_family'])
            inputs=control_input_batches(db,rows[0]['run_family'])
        budget['entries']=entry_total(entries,frozen['entries'],rows[0]['run_family'],
            rows[0]['binding']['plan_sha256'],rows[0]['binding']['scope'])
        budget.update(control_input_totals(inputs,frozen,rows[0]['run_family'],
            rows[0]['binding']['plan_sha256'],rows[0]['binding']['scope']))
    else:entries=[];inputs=[]
    if batches:
        budget['timeout_ms']=control_time_total(batches,frozen['timeout_ms'],rows[0]['run_family'],
            rows[0]['binding']['plan_sha256'],rows[0]['binding']['scope'])
    used={k:0 for k in budget};seen=set()
    for row in rows:
        used['timeout_ms']+=row.get('session_reserved_ms',0)
        if not (service.path(row['task_id'])/'bridge.sqlite3').is_file():raise ValueError('original_budget_journal_missing')
        store=Store(service.path(row['task_id']))
        with store.connect() as db:
            for (raw,) in db.execute("SELECT body FROM events WHERE json_type(body)!='object' OR json_type(body,'$.event') IS NULL OR json_extract(body,'$.event') IN ('trial_leaf_reserved','t1_lifecycle_intent')"):
                e=json.loads(raw);key=(row['task_id'],e.get('event'),e.get('request_id'))
                if key in seen:continue
                if e['event']=='trial_leaf_reserved':
                    seen.add(key);used['max_inputs']+=1
                    if e['receipt']['role']=='refresh_support':used['support_refreshes']+=1
                    for name,value in e['costs'].items():used[name]+=value
                elif e['event']=='t1_lifecycle_intent':
                    seen.add(key);used[e['action']]+=1
    result=dict(total=budget,used=used,remaining={k:max(0,v-used[k]) for k,v in budget.items()},
                source='original_01_durable_reservations_plus_session_time_reservation',uncertain_refunded=False,
                time_batches=batches,frozen_timeout_ms=frozen['timeout_ms'])
    if entries:result['entry_batches']=entries
    if inputs:result['control_input_batches']=inputs
    return result


def assert_settled(service,row):
    if row['status'] not in ('stopped','completed','failed') and not (service.path(row['task_id'])/'STOP').exists():
        raise ValueError('previous_run_not_terminal')
    with Store(service.path(row['task_id'])).connect() as db:
        s=json.loads(db.execute('SELECT body FROM state').fetchone()[0])
        pending=[json.loads(x[0]) for x in db.execute('SELECT body FROM operations')
                 if json.loads(x[0])['status'] in ('intent','dispatched','returned','uncertain')]
    if s['pending_operation'] or pending:raise ValueError('previous_run_operations_unreconciled')


def verify_abandoned_skill(service, parent, restart):
    """Only a fresh support entry on a different instance may leave this skill unknown."""
    folder=service.path(parent['task_id'])
    if (set(restart)!={'operation_id','authorization_ref','instance'} or
            not isinstance(restart['authorization_ref'],str) or not restart['authorization_ref'].strip() or
            type(restart['instance']) is not int or restart['instance']<0 or
            parent['status']!='stopped' or not (folder/'STOP').is_file()):
        raise ValueError('explicit_abandonment_of_stopped_skill_required')
    host=json.loads((service.directory/'session-host/state.json').read_bytes())
    if (host.get('task_id')!=parent['task_id'] or host.get('phase')!='stopped' or
            host.get('owner_released') is not True or any(host.get(k) for k in
            ('owner_attached','device_connected','lease_held'))):
        raise ValueError('abandoned_skill_owner_not_released')
    config=json.loads((folder/'owner-scope.json').read_bytes())['device_config']
    if restart['instance']==config['instance']:
        raise ValueError('fresh_entry_requires_different_instance')
    store=Store(folder)
    with store.connect() as db:
        state=store.state(db)
        pending=[op for (raw,) in db.execute('SELECT body FROM operations')
                 if (op:=json.loads(raw))['status'] in ('intent','dispatched','returned','uncertain')]
    if (state['pending_operation']!=restart['operation_id'] or len(pending)!=1 or
            pending[0]['operation_id']!=restart['operation_id'] or
            pending[0].get('status')!='dispatched' or
            [step.get('role') for step in pending[0].get('native_steps',[])]!=['skill'] or
            state.get('entry_session_path') or (state.get('owned_runtime') or {}).get('pending')):
        raise ValueError('abandoned_original_skill_changed')


def require_released_owner_lineage(service,task_id,host):
    """New-run policy/start only, while caller holds the original host OS lock.

    A stopped admission is not a device start. Cross only recorded, unstarted
    middle runs; effect reconciliation retains its exact parent-task guard.
    """
    if (host.get('phase')!='stopped' or host.get('owner_released') is not True or
            host.get('device_connected') or host.get('lease_held') or host.get('owner_attached')):
        raise ValueError('entry_reconciliation_owner_not_released')
    owner_id=host.get('task_id')
    if owner_id in (None,task_id):return
    with service.registry.transaction() as db:
        rows={ident:json.loads(body) for ident,body in db.execute('SELECT id,body FROM tasks')}
        new=rows.get(task_id)
        if not new or not new.get('run_family'):raise ValueError('owner_lineage_task_missing')
        family=[r for r in rows.values() if r.get('run_family')==new['run_family']]
        generations=[r.get('run_generation') for r in family]
        if (any(type(g) is not int or g<0 for g in generations) or
                len(set(generations))!=len(generations) or new['run_generation']!=max(generations)):
            raise ValueError('owner_lineage_not_latest_unique_generation')
        binding={k:v for k,v in new['binding'].items() if k!='saved_path'}
        ident=task_id;chain=[]
        while True:
            row=rows.get(ident)
            if not row or ident in chain or row.get('task_id')!=ident:
                raise ValueError('owner_lineage_missing_or_cyclic')
            if (row.get('run_family')!=new['run_family'] or row.get('mode')!=new.get('mode') or
                    row.get('frozen_budget')!=new['frozen_budget'] or
                    {k:v for k,v in row.get('binding',{}).items() if k!='saved_path'}!=binding or
                    row.get('run_generation')!=new['run_generation']-len(chain)):
                raise ValueError('owner_lineage_binding_or_generation_changed')
            chain.append(ident)
            if ident==owner_id:break
            if row.get('completed_batch_origin') and not row.get('previous_task_id'):
                from completed_batch06 import validate
                validate(service,row,host)
                break
            ident=row.get('previous_task_id')
        for ident in chain[1:]:
            row=rows[ident];folder=service.path(ident)
            if not (folder/'bridge.sqlite3').is_file():raise ValueError('owner_lineage_journal_missing')
            with Store(folder).connect() as journal:
                state=json.loads(journal.execute('SELECT body FROM state WHERE id=1').fetchone()[0])
                events=[json.loads(x[0]) for x in journal.execute('SELECT body FROM events')]
                frames=journal.execute('SELECT count(*) FROM frames').fetchone()[0]
            if chain==[task_id,ident] and new.get('fresh_after_abandoned_skill') and not new.get('continuation_kind'):
                verify_abandoned_skill(service,row,new['fresh_after_abandoned_skill'])
            elif (state.get('pending_operation') and chain==[task_id,ident] and
                    new.get('continuation_kind')=='settled_battle'):
                from execution_battle_continue import assert_unissued_parent
                assert_unissued_parent(service,ident,task_id)
            else:assert_settled(service,row)
            if (state.get('owned_runtime') or {}).get('pending'):
                raise ValueError('previous_run_operations_unreconciled')
            if state.get('entry_session_path'):
                entry=Path(state['entry_session_path']).resolve()
                if not entry.is_relative_to(folder.resolve()):raise ValueError('owner_lineage_entry_path_changed')
                if json.loads((entry/'state.json').read_bytes()).get('pending'):
                    # An immutable reviewed parent keeps its original pending
                    # ticket. Only its exact, formally created continuation may
                    # cross it; other pending runs still need reconciliation.
                    link=new.get('continuation_parent') or {}
                    if (chain!=[task_id,ident] or
                            link.get('task_id')!=ident or not link.get('reconciliation_request_id')):
                        raise ValueError('previous_run_entry_unreconciled')
                    from legacy import digest
                    if new.get('continuation_kind')=='verified_effect':
                        request,_,_,receipt=service._verified_entry_receipt(ident,link['reconciliation_request_id'])
                        checkpoint=receipt
                    elif new.get('continuation_kind')=='unissued_preleaf':
                        request,_,_,receipt=service._unissued_entry_material(ident,state.get('unissued_entry_review') or {})
                        checkpoint=receipt.get('support_precommand_checkpoint') or state.get('continuation_checkpoint')
                        if (service._continuation_stop_stamp(ident)!=receipt['stop_mtime_ns'] or
                                digest(checkpoint)!=receipt['checkpoint_sha256']):
                            raise ValueError('owner_lineage_unissued_checkpoint_changed')
                    else:raise ValueError('previous_run_entry_unreconciled')
                    with Store(service.path(task_id)).connect() as child_db:
                        child=json.loads(child_db.execute('SELECT body FROM state WHERE id=1').fetchone()[0])
                    expected=dict(task_id=ident,action_id=receipt['action_id'],
                        reconciliation_request_id=request['request_id'],receipt_sha256=digest(receipt))
                    if (link!=expected or child.get('continuation_parent')!=expected or
                            child.get('continuation_checkpoint')!=checkpoint):
                        raise ValueError('owner_lineage_verified_continuation_changed')
            if ident!=owner_id and (row.get('startup') is not None or row.get('owner_launch_claimed') or
                    row.get('session_reserved_ms',0) or row.get('device_id') or row.get('device_dispatch') or
                    row.get('game_actions') or state.get('owned_runtime') is not None or frames or
                    any((folder/name).exists() for name in ('owner-scope.json','owner-launch.json','owner01')) or
                    any(e.get('event') in ('trial_leaf_reserved','t1_lifecycle_intent','owned_runtime_attached') for e in events)):
                raise ValueError('owner_lineage_intermediate_started')


def summary(service,task):
    if not task.get('run_family'):return None
    with service.registry.connect() as db:rows=family_rows(db,task['run_family'])
    return usage(service,rows,task['frozen_budget'])


def retire_readonly_connection_failure(service,task_id,authorization_ref):
    """Explicit new authorization; retire only a proven zero-action failed run.

    Does not clear failure/STOP/cursor, refund budget or attach/reconnect a device.
    Original host OS lock must be free. New run still goes through admit/owner.
    """
    from legacy import ROOT
    from device_session import binding_script
    import re
    if not isinstance(authorization_ref,str) or not authorization_ref.strip():
        raise ValueError('explicit_reconciliation_authorization_required')
    control=Store(service.directory/'session-host')
    with control.owner():
        health=json.loads((control.directory/'state.json').read_text(encoding='utf-8'))
        if (health.get('phase')!='stopped' or health.get('owner_released') is not True or
            health.get('device_connected') or health.get('lease_held') or
            health.get('task_id') not in (None,task_id) or
            (ROOT/'dev/fgo_automata/probe.lock').exists()):
            raise ValueError('old_owner_release_not_proven')
        with service.registry.connect() as db:t=service._row(db,task_id)
        reason=t.get('startup',{}).get('reason')
        if (reason not in ('device_command_timeout','frame_expired_at_consumer_readable','capture_probe_deadline_insufficient') or
            t['startup'].get('owner_released') is not True):
            raise ValueError('readonly_connection_timeout_required')
        store=Store(service.path(task_id))
        with store.connect() as db:
            state=store.state(db)
            operations=[json.loads(r[0]) for r in db.execute('SELECT body FROM operations')]
            inherited=state.get('battle_continuation_checkpoint') is not None
            if inherited:
                from execution_battle_continue import inherited_checkpoint
                inherited_checkpoint(state,operations,[json.loads(r[0]) for r in db.execute('SELECT body FROM events')])
            if state.get('pending_operation') or (operations and not inherited):
                raise ValueError('operations_require_effect_reconciliation')
            if db.execute('SELECT count(*) FROM frames').fetchone()[0]:
                raise ValueError('pre_frame_failure_required')
            if any(json.loads(r[0]).get('event') in ('trial_leaf_reserved','t1_lifecycle_intent')
                   for r in db.execute('SELECT body FROM events')):
                raise ValueError('action_reservations_require_effect_reconciliation')
        events_path=service.path(task_id)/'owner01/events.jsonl'
        events=[json.loads(x) for x in events_path.read_text(encoding='utf-8').splitlines()]
        if inherited:
            allowed_events={'command_requested','command_returned','command_timeout','connect_failed','capture_lifecycle_ended','disconnected'}
            requested=[e['sequence'] for e in events if e['event']=='command_requested']
            finished=[e['sequence'] for e in events if e['event'] in ('command_returned','command_timeout')]
            if (not events or not all(e['event'] in allowed_events and e.get('session_id')==events[0].get('session_id') for e in events) or
                    sum(e['event']=='connect_failed' for e in events)!=1 or not requested or
                    requested!=list(range(1,len(requested)+1)) or sorted(finished)!=requested):
                raise ValueError('readonly_connection_journal_incomplete')
        if not events or events[-1]['event']!='disconnected' or (reason=='device_command_timeout' and any(
            e['event'] in ('capture_started','capture_published') for e in events)):
            raise ValueError('pre_frame_disconnect_not_proven')
        if reason=='capture_probe_deadline_insufficient' and (
                not any(e['event']=='connect_failed' and e.get('error')==reason for e in events) or
                any(e['event'] in ('connected','capture_started','capture_published') for e in events)):
            raise ValueError('pre_frame_disconnect_not_proven')
        for e in events:
            if e['event']!='command_requested':continue
            a=e['argv'];tail=a[1:]
            allowed=tail==['info','-v','all'] or (len(tail)==5 and tail[:2]==['adb','--vmindex'] and
                tail[2].isdigit() and tail[3]=='--cmd' and tail[4] in (
                    'shell cat /proc/sys/kernel/random/boot_id','exec-out cat /proc/sys/kernel/random/boot_id'))
            allowed=allowed or (len(tail)==2 and tail[0]=='connect' and tail[1].startswith('127.0.0.1:'))
            if len(tail)>=3 and tail[0]=='-s' and tail[1].startswith('127.0.0.1:'):
                leaf=tail[2:]
                allowed=allowed or leaf in [ ['get-state'],['shell','am','get-current-user'],
                    ['shell','pm','list','packages','--user','0','com.aniplex.fategrandorder']]
                allowed=allowed or (reason=='frame_expired_at_consumer_readable' and len(leaf)==5 and
                    leaf[:4]==['exec-out','screencap','-p','-d'] and leaf[4].isdigit())
                if len(leaf)==4 and leaf[:3]==['exec-out','sh','-c']:
                    nonce=re.search('__AUTOMATA_([0-9a-f]{32})_',leaf[3])
                    allowed=allowed or bool(nonce and leaf[3]==binding_script(nonce[1]))
            if not allowed:raise ValueError('command_not_proven_readonly')
        import hashlib
        review=dict(authorization_ref=authorization_ref,classification='readonly_failure_retired_not_success',
            failure_reason=reason,
            raw_commands_sha256=hashlib.sha256(events_path.read_bytes()).hexdigest(),
            operation_count=0,device_reconnected=False,budget_refunded=False,failure_resolved=False)
        if inherited:review.update(inherited_battle_checkpoint=True,operation_count=len(operations),new_operation_count=0)
        with store.transaction() as db:
            state=store.state(db);state['readonly_failure_retirement']=review
            store.save(db,state);store.event(db,'readonly_failure_retired',review=review)
        # Original STOP API; old flags/phase are never reset for a new connection.
        service.stop_task(task_id)
        return dict(review,task_id=task_id,task_status=service.task_status(task_id))
