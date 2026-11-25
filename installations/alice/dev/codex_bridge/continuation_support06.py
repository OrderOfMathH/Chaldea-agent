"""One current Support observation for an already committed continuation.

Only a same-process original review-only owner supplies a frame. No capture,
device construction, model, initializer, pending resurrection or input grant.
"""
from copy import deepcopy
import hashlib,json
from pathlib import Path
from legacy import digest
from store import Store,encode
from continuation_successor06 import lineage,need

SCHEMA='automata-child-support-window06-1'
TABLE='child_support_windows06'

def is_b1_child(intent):
    return (intent.get('request_id')=='continue-b1-support-stage04-20261105-1' and
        hashlib.sha256(str(intent.get('parent_task_id')).encode()).hexdigest()=='620dd57af1e4bf7b7f2899d62f3ace99a049e115cc544af77f02c5138f22de02' and
        hashlib.sha256(str(intent.get('target_task_id')).encode()).hexdigest()=='602f845cdc9ca658d25219b120b0b45ea587dc721cecc7765426a98990b948c3' and
        hashlib.sha256(str(intent.get('reconciliation_request_id')).encode()).hexdigest()=='2dcbec985b8f1daf87adf1f56922c1f30b0ef025e9d7e995074d967021646669' and
        intent.get('status')=='continuation_created' and intent.get('task_created') is True)

def released_for_child(service,intent):
    """Caller holds the original session-host lock. Proves occupancy only."""
    from legacy import ROOT
    from task_runs import family_rows
    from execution_timing import CLOCK,valid_clock
    need(is_b1_child(intent),'B1_created_child_required')
    p=lineage(service,intent['parent_task_id'],intent['reconciliation_request_id'])
    need(p and p['intent']==intent and p['task'].get('status')=='paused' and
        p['task'].get('requires_reconciliation') is True,'B1_paused_child_required')
    h=json.loads((service.directory/'session-host/state.json').read_bytes())
    need(h.get('phase')=='stopped' and h.get('owner_released') is True and
        all(h.get(k) is False for k in ('owner_attached','lease_held','device_connected')) and
        not (ROOT/'dev/fgo_automata/probe.lock').exists(),'B1_host_busy')
    with service.registry.connect() as db:
        need(max(family_rows(db,p['task']['run_family']),key=lambda t:t['run_generation'])==p['task'],'B1_newer_generation')
        t=service._row(db,h['task_id'])
    # The last host journal entry must close the same handle, even when that
    # task belongs to another family and still has an unresolved skill effect.
    need((service.directory/'session-host/bridge.sqlite3').is_file(),'B1_host_journal_missing')
    with Store(service.directory/'session-host').connect() as db:
        tail=db.execute('SELECT body FROM events ORDER BY seq DESC LIMIT 1').fetchone()
        events=[json.loads(v[0]) for v in db.execute("SELECT body FROM events WHERE json_extract(body,'$.host_id')=? ORDER BY seq",(h['host_id'],))]
    need(tail and events and json.loads(tail[0])==events[-1] and [e['event'] for e in events].count('host_started')==1 and
        events[0]['event']=='host_started' and events[-1]['event']=='host_stopped' and
        all(e.get('pid')==h['pid'] for e in events),'B1_latest_release_missing')
    handles=[e for e in events if e['event']=='original_01_handle_retained']
    startup=t.get('startup') or {}; owner=startup.get('owner') or {}
    need(len(handles)==1 and handles[0]['task_id']==h['task_id']==t['task_id'] and
        handles[0]['binding']==h['owner_identity']==startup.get('task_binding') and
        startup.get('host_id')==h['host_id'] and startup.get('state')=='stopped' and
        startup.get('owner_released') is True and startup.get('device_connected') is False,'B1_release_task_changed')
    folder=service.path(t['task_id'])
    scope=(folder/'owner-scope.json').read_bytes();frozen=json.loads(scope)
    need(hashlib.sha256(scope).hexdigest()==startup['scope_sha256'] and
        all(frozen.get(k)==t[k] for k in ('task_id','binding','run_generation')),'B1_release_scope_changed')
    need((folder/'bridge.sqlite3').is_file(),'B1_release_task_journal_missing')
    with service._bridge(t['task_id']).store.connect() as db:
        s=json.loads(db.execute('SELECT body FROM state WHERE id=1').fetchone()[0])
        last=json.loads(db.execute('SELECT body FROM events ORDER BY seq DESC LIMIT 1').fetchone()[0])
    need(last.get('event')=='owner_launch_state' and last.get('task_id')==t['task_id'] and
        last.get('state')=='stopped' and last.get('owner_released') is True and last.get('device_connected') is False and
        s['task_id']==t['task_id'] and {k:s[k] for k in ('session_id','plan_sha256','quest_attempt_id')}==h['owner_identity'] and
        owner==s['owned_runtime']['owner'] and owner.get('lease_id'),'B1_release_state_changed')
    journal=[json.loads(v) for v in (folder/'owner01/events.jsonl').read_bytes().splitlines()]
    connected=[v for v in journal if v['event']=='connected']
    need(len(connected)==1 and connected[0]['owner']==owner and connected[0]['binding']==startup['device_binding'] and
        [v['event'] for v in journal].count('disconnected')==1 and journal[-1]['event']=='disconnected' and
        journal[-1].get('android_app_changed') is False and all(v['session_id']==owner['device_session_id'] and
        valid_clock(v['clock']) and all(v['clock'][k]==connected[0]['clock'][k] for k in CLOCK) for v in journal) and
        all(connected[0]['clock'][k]==owner[k] for k in ('host_id','boot_id','domain_id')) and
        connected[0]['clock']['now_ms']<=journal[-1]['clock']['now_ms'],'B1_device_release_unproven')

def rows(service):
    with service.registry.connect() as db:
        if not db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name=?",(TABLE,)).fetchone():return []
        return [json.loads(x[0]) for x in db.execute('SELECT body FROM '+TABLE+' ORDER BY rowid')]

def row(service,ident):
    matches=[x for x in rows(service) if x['request']['request_id']==ident]
    need(len(matches)==1,'observation_request_missing');return matches[0]

def save(service,value,expected,*,review_session=None):
    with service.registry.transaction() as db:
        old=db.execute('SELECT body FROM '+TABLE+' WHERE id=?',(value['request']['request_id'],)).fetchone()
        need(old and json.loads(old[0])==expected,'observation_CAS')
        if review_session is not None:
            # BEGIN IMMEDIATE and the CAS read can wait after the source check.
            claim=expected['claim']
            need(owner(review_session)=={k:claim[k] for k in ('owner','device_session_id','binding')},'observation_owner_changed')
            need(review_session.last_frame==expected['review']['frame'],'observation_review_frame_changed')
            at=review_clock(review_session,expected)
            if value['status']=='committed':
                value['commit']['at']=at
                value['commit']['sha256']=digest(value['commit'])
            else:
                value['consumption'].update(at=at,capture_to_consumed_ms=at['now_ms']-
                    expected['review']['frame']['capture_started']['now_ms'])
        db.execute('UPDATE '+TABLE+' SET body=? WHERE id=?',(encode(value),value['request']['request_id']))

def window_delta(service,proof,historical_budget,owner_duration,*,settled=None):
    from s0_prefix_projection import project,check_window
    if settled is None:settled={}
    from task_runs import s0_time_budget
    batches=service.family_budget(proof['task']['task_id'])['time_batches']
    from registration import registration_evidence
    time_evidence=registration_evidence(service,proof,batches)
    total=0;previous=None
    for value in rows(service):
        q=value['request']
        if q['child_task_id']!=proof['task']['task_id']:continue
        b=value['basis'];need(value['basis_sha256']==digest(b) and b['request_sha256']==digest(q),'observation_basis_changed')
        need(q['continuation_id']==proof['intent']['request_id'] and q['checkpoint_sha256']==digest(proof['receipt']) and
             q['creation_sha256']==digest(proof['state']['entry_continuation_receipt']),'observation_lineage_changed')
        delta=q['expires']['now_ms']-q['issued']['now_ms']
        need(type(delta)is int and 0<delta<=60000 and b['reserved_ms']==delta,'observation_reservation_changed')
        need(value['status'] in ('reserved','claimed','capture_pending','uncertain','reviewed','committed','consumed'),'observation_status')
        before=deepcopy(historical_budget);before['used']['timeout_ms']+=owner_duration+total
        before['remaining']['timeout_ms']-=owner_duration+total
        before=project(s0_time_budget,before,batches,visible=b['budget_before']['time_batches'],settled=settled,evidence=time_evidence)
        if len(before['time_batches'])>3:
            batch=before['time_batches'][-1]
            check_window(previous,value,batch,time_evidence['registrations'][batch['batch_id']])
        need(b['budget_before']==before and q['expected_budget_sha256']==digest(before) and
             b['previous_session_reserved_ms']==owner_duration+total,'observation_budget_chain_changed')
        if previous:need(previous.get('settlement') is not None,'overlapping_observation_windows')
        if value.get('settlement') is not None:settled[q['request_id']]=before['used']['timeout_ms']+delta
        total+=delta;previous=value
    return total

def verify_clock(q,now):
    from execution_timing import valid_clock,CLOCK
    need(all(valid_clock(c) and all(c[k]==now[k] for k in CLOCK) for c in (q['issued'],q['expires'],now)),'observation_clock')
    need(q['issued']['now_ms']<=now['now_ms']<q['expires']['now_ms'] and
         0<q['expires']['now_ms']-q['issued']['now_ms']<=60000,'observation_expired')

def proof_for(service,q):
    proof=lineage(service,q['parent_task_id'],q['historical_request_id'])
    need(proof and proof['intent']['request_id']==q['continuation_id'] and proof['task']['task_id']==q['child_task_id'] and
         digest(proof['receipt'])==q['checkpoint_sha256'] and digest(proof['state']['entry_continuation_receipt'])==q['creation_sha256'],
         'observation_provenance')
    need(q['binding']==proof['task']['binding'] and q['run_family']==proof['task']['run_family'],'observation_frozen_binding')
    return proof

def audit(service,q):
    p=proof_for(service,q)
    service._verified_entry_receipt(q['parent_task_id'],q['historical_request_id'],s0_history=is_b1_child(p['intent']))
    return p

def reserve(service,q,now):
    keys={'schema','request_id','parent_task_id','child_task_id','historical_request_id','continuation_id','checkpoint_sha256',
        'creation_sha256','binding','run_family','expected_budget_sha256','operator','authorization_ref','declaration',
        'issued','expires','max_frames','max_inputs','lifecycle_actions','device_config'}
    need(isinstance(q,dict) and set(q)==keys and q['schema']==SCHEMA,'observation_request_shape')
    need(isinstance(q['request_id'],str) and q['request_id'].isalnum() and len(q['request_id'])<=32,'observation_short_id')
    need(q['max_frames']==1 and type(q['max_frames'])is int and q['max_inputs']==q['lifecycle_actions']==0 and
         type(q['max_inputs'])is int and type(q['lifecycle_actions'])is int and
         all(isinstance(q[k],str) and q[k].strip() for k in ('operator','authorization_ref')),'observation_readonly_scope')
    d=q['declaration'];need(isinstance(d,dict) and set(d)=={'text','source_ref','current_scene','visual_verified'} and
        all(isinstance(d[k],str) and d[k].strip() for k in ('text','source_ref')) and d['current_scene'] is None and
        d['visual_verified'] is False,'observation_user_declaration_only')
    with Store(service.directory/'session-host').owner():
        old=[x for x in rows(service) if x['request']['request_id']==q['request_id']]
        if old:
            need(old[0]['request']==q,'observation_request_conflict');audit(service,q);return old[0]
        p=audit(service,q);verify_clock(q,now)
        if is_b1_child(p['intent']):released_for_child(service,p['intent'])
        else:service._require_released_entry_owner(q['child_task_id'])
        need(p['task']['status']=='paused' and p['task'].get('requires_reconciliation') is True,'observation_requires_paused_child')
        need(not any(x['request']['child_task_id']==q['child_task_id'] and not x.get('settlement') for x in rows(service)),
             'observation_previous_window_unsettled')
        config=q['device_config'];old_binding=p['receipt']['evidence']['device_binding']
        need(isinstance(config,dict) and set(config)=={'install','instance','command_timeout_seconds','binding_query','capture_encoding'} and
            isinstance(config['install'],str) and config['install'].strip() and config['instance']==old_binding['instance'] and
            config['command_timeout_seconds']==5 and config['binding_query'] in ('bundled_v1','bundled_host_vm_v1') and
            config['capture_encoding']=='mumu_native_rgba_v1','observation_device_config')
        budget=service.family_budget(q['child_task_id']);duration=q['expires']['now_ms']-q['issued']['now_ms']
        need(type(duration)is int,'observation_duration_integer_ms')
        need(digest(budget)==q['expected_budget_sha256'] and duration<=budget['remaining']['timeout_ms'],'observation_budget_CAS')
        if len(budget['time_batches'])>3:
            # A time grant cannot redirect the original owner's executable directory.
            original_config=json.loads((service.path(q['child_task_id'])/'owner-scope.json').read_bytes())['device_config']
            need(Path(config['install']).resolve()==Path(original_config['install']).resolve(),'observation_install_changed')
            from registration import registration_evidence
            from s0_prefix_projection import check_window
            batch=budget['time_batches'][-1]
            evidence=registration_evidence(service,p,budget['time_batches'])
            history=[w for w in rows(service) if w['request']['child_task_id']==q['child_task_id']]
            check_window(history[-1] if history else None,dict(request=q),batch,evidence['registrations'][batch['batch_id']])
        basis=dict(request_sha256=digest(q),reserved_ms=duration,budget_before=budget,
            previous_session_reserved_ms=p['task']['session_reserved_ms'])
        value=dict(schema=SCHEMA,request=deepcopy(q),basis=basis,basis_sha256=digest(basis),status='reserved',claim=None,
            review=None,commit=None,consumption=None,settlement=None,input_granted=False,automatic_retry=False)
        with service.registry.transaction() as db:
            t=service._row(db,q['child_task_id']);need(t==p['task'],'observation_task_CAS')
            t['session_reserved_ms']+=duration;service._save(db,t)
            db.execute('CREATE TABLE IF NOT EXISTS '+TABLE+'(id TEXT PRIMARY KEY,body TEXT NOT NULL)')
            db.execute('INSERT INTO '+TABLE+' VALUES(?,?)',(q['request_id'],encode(value)))
        return value

def owner(session):
    session._check()
    need(session.lease.held() is True and session.phase=='connected' and session.runtime_holder is None,'observation_review_only_owner')
    return dict(owner=deepcopy(session.lease.owner),device_session_id=session.session_id,binding=deepcopy(session.binding))

def claim_locked(service,ident,session):
    """01 holds original session-host lock until disconnect/settlement."""
    with session.mutex:
        old=row(service,ident);q=old['request'];p=audit(service,q);verify_clock(q,session.clock())
        need(old['status']=='reserved' and old['settlement'] is None,'observation_claim_once_no_recapture')
        binding=owner(session)
        from execution_entry_reconcile import current_support_reference
        historical=service.entry_reconciliation_request(q['parent_task_id'],q['historical_request_id'])
        parent=service._bridge(q['parent_task_id'])
        with parent.store.connect() as db:prior=parent.store.state(db)['local_execution_receipt']['frame']
        expected=current_support_reference(session,prior,historical)
        # First capture establishes resolution from pixels; current_frame checks
        # it against expected geometry before any review/commit can succeed.
        need(session.binding['serial']==prior['binding']['serial'] and
             session.binding['foreground_package']==session.binding['package'],'observation_resolution_or_instance_changed')
        value=deepcopy(old);value.update(status='claimed',claim=dict(binding,started=session.clock(),expected=expected))
        save(service,value,old);return value

def context(p,q):
    s=p['state'];return dict(task_binding={k:s[k] for k in ('session_id','plan_sha256','quest_attempt_id')},
        runtime_event=dict(event_id='child-support:'+q['request_id'],kind='entry_navigation',scene='support_list',entities={},action_refs=[],
            turn_id=None,layout_id='alice-t1-jp-16x9-v1',party_generation=s['party_generation'],identity_generation=s['party_generation'],
            card_generation=s['card_generation']))

def check_frame(session,value,frame):
    from execution_entry_reconcile import current_frame
    q=value['request'];claim=value['claim'];need(owner(session)=={k:claim[k] for k in ('owner','device_session_id','binding')},'observation_owner_changed')
    verify_clock(q,session.clock())
    need(frame.get('owner')==claim['owner'] and frame.get('device_session_id')==claim['device_session_id'] and
         value['capture_intent']['started']['now_ms']<=frame['capture_started']['now_ms'],'observation_frame_before_capture_intent')
    checked,live=current_frame(session,frame,claim['expected'])
    return checked,live

def begin_capture_locked(service,ident,session):
    with session.mutex:
        old=row(service,ident);p=audit(service,old['request']);verify_clock(old['request'],session.clock())
        need(old['status']=='claimed' and not old.get('capture_intent') and old['settlement'] is None,'observation_capture_once_inspect_only')
        need(owner(session)=={k:old['claim'][k] for k in ('owner','device_session_id','binding')},'observation_owner_changed')
        value=deepcopy(old);value.update(status='capture_pending',capture_intent=dict(owner(session),started=session.clock(),
            context=context(p,old['request']),automatic_retry=False))
        save(service,value,old);return deepcopy(value['capture_intent'])

def review_locked(service,ident,session,frame,*,fixture_reader=None):
    """Original pixel reader/source/freshness; a request never accepts a boolean."""
    with session.mutex:
        # Full historical audit ran BEFORE capture in begin_capture_locked and
        # runs AFTER pixels below. Do not spend the fresh pixel TTL on family IO.
        old=row(service,ident);q=old['request'];p=proof_for(service,q)
        need(old['status']=='capture_pending' and old.get('capture_intent') and old['settlement'] is None,'observation_review_once_inspect_only')
        value=deepcopy(old);value['status']='uncertain';save(service,value,old)
        # Any exception from this point leaves durable uncertainty; never recapture.
        checked,live=check_frame(session,value,frame)
        need(all(frame.get(k)==v for k,v in context(p,q).items()),'observation_frame_context')
        need(Path(frame['original_path']).resolve().is_relative_to(service.path(q['child_task_id']).resolve()),'observation_frame_path')
        prior_frames=p['receipt']['evidence']['frames']
        need(all(frame['frame_id']!=f['frame_id'] and frame['sha256']!=f['sha256'] for f in prior_frames),'observation_old_frame_replay')
        for previous in rows(service):
            if previous.get('review'):
                f=previous['review']['frame']
                need(f['frame_id']!=frame['frame_id'] and f['sha256']!=frame['sha256'],'observation_frame_replayed')
        if live:
            need(fixture_reader is None,'observation_fixture_forbidden')
            from execution_player_restore import load_reader,pixel_report
            reader,pins=load_reader();report=pixel_report(reader,frame,p['state']['handoff']['plan'],p['entry'])
        else:
            need(frame['source']=='synthetic_test_double' and callable(fixture_reader),'observation_explicit_fixture_required')
            pins={'fixture':'not-independent-visual-evidence'};report=fixture_reader(frame)
        checked,_=check_frame(session,value,frame)
        need(report.get('scene')=='support_list' and report.get('source_png_sha256')==frame['sha256'],'observation_Support_unknown')
        for field in ('scene','restore_anchor'):
            e=report.get('evidence',{}).get(field,{})
            need(e.get('current_png_sha256')==frame['sha256'] and isinstance(e.get('roi'),list) and len(e['roi'])==4,
                'observation_anchor_missing:'+field)
        audit(service,q);need(owner(session)=={k:value['claim'][k] for k in ('owner','device_session_id','binding')},'observation_owner_changed')
        verify_clock(q,session.clock())
        result=dict(request_sha256=digest(q),frame=deepcopy(frame),checked=checked,reader_pins=pins,report=report,
            evidence_kind='supervised_current_pixels' if live else 'synthetic_test_double',input_granted=False)
        result['sha256']=digest(result);later=deepcopy(value);later.update(status='reviewed',review=result)
        save(service,later,value);return later

def review_clock(session,value):
    review=value['review'];start=review['frame']['capture_started']
    at=session.clock();verify_clock(value['request'],at)
    lower=(value.get('commit') or {}).get('at',review['checked'])
    from execution_timing import CLOCK
    need(all(at[k]==start[k]==lower[k] for k in CLOCK) and
        lower['now_ms']<=at['now_ms']<=start['now_ms']+1500,'observation_frame_expired_at_consumer')
    return at

def verified_review(session,value):
    """Verify the original reviewed pixels and their age at this consumer."""
    q=value['request'];review=value['review'];claim=value['claim']
    need(review and review['sha256']==digest({k:v for k,v in review.items() if k!='sha256'}),'observation_review_changed')
    need(owner(session)=={k:claim[k] for k in ('owner','device_session_id','binding')},'observation_owner_changed')
    f=review['frame'];checked=review['checked']
    from execution_timing import CLOCK,valid_clock
    need(session.last_frame==f and valid_clock(checked) and all(checked[k]==f['capture_started'][k]==q['issued'][k] for k in CLOCK) and
         value['capture_intent']['started']['now_ms']<=f['capture_started']['now_ms']<=checked['now_ms'] and
         0<=checked['now_ms']-f['capture_started']['now_ms']<=1500,'observation_saved_visual_time_invalid')
    need(hashlib.sha256(Path(f['original_path']).read_bytes()).hexdigest()==f['sha256'],'observation_verified_bytes_changed')
    provenance=f.get('capture_provenance') or {}
    for path_key,sha_key in (('raw_original_path','raw_sha256'),('transport_original_path','transport_sha256')):
        if provenance.get(path_key):need(hashlib.sha256(Path(provenance[path_key]).read_bytes()).hexdigest()==provenance[sha_key],
            'observation_verified_source_changed')
    review_clock(session,value)

def commit_locked(service,ident,session):
    with session.mutex:
        old=row(service,ident);q=old['request'];p=audit(service,q)
        need(old['settlement'] is None,'observation_settled')
        if old['status']=='committed':verified_review(session,old);return old
        need(old['status']=='reviewed','observation_commit_requires_review')
        review=old['review'];need(review['sha256']==digest({k:v for k,v in review.items() if k!='sha256'}),'observation_review_changed')
        verified_review(session,old)
        # Reuse original checkpoint invalidation/generation builder; never mutate B1.
        from execution_player_restore import target_checkpoint
        historical=service.entry_reconciliation_request(q['parent_task_id'],q['historical_request_id'])
        adapter=dict(review,request=historical,player_restore_declaration=q['declaration'])
        target=target_checkpoint(p['entry'],adapter)
        commit=dict(schema='automata-child-support-checkpoint06-1',request_sha256=digest(q),review_sha256=review['sha256'],
            historical_checkpoint_sha256=q['checkpoint_sha256'],entry_state=target,device_binding=deepcopy(session.binding),
            owner=deepcopy(session.lease.owner),device_session_id=session.session_id,frame_id=review['frame']['frame_id'],input_granted=False)
        later=deepcopy(old);later.update(status='committed',commit=commit)
        save(service,later,old,review_session=session);return later

def inspect(service,ident):
    value=row(service,ident);audit(service,value['request'])
    return dict(value,requires_reconciliation=True,retry_allowed=False,current_scene='support_list' if value['commit'] else None,
        current_scene_is_historical=True,input_granted=False)

def consume_locked(service,ident,session):
    """A one-time checkpoint for attach, NOT permission to run or borrow."""
    with session.mutex:
        old=row(service,ident);audit(service,old['request'])
        need(old['status']=='committed' and old['consumption'] is None and old['settlement'] is None,'observation_consume_once')
        verified_review(session,old)
        need(old['commit']['sha256']==digest({k:v for k,v in old['commit'].items() if k!='sha256'}),'observation_commit_changed')
        later=deepcopy(old);later.update(status='consumed',consumption=dict(owner(session),automatic_retry=False))
        save(service,later,old,review_session=session)
        return deepcopy(later['commit'])

def settle_locked(service,ident,claim_session_id,outcome,now):
    need(outcome in ('committed','failed','stopped'),'observation_settlement_outcome')
    old=row(service,ident)
    need((old['claim'] and old['claim']['device_session_id']==claim_session_id) or
         (old['status']=='reserved' and old['claim'] is None and claim_session_id is None and outcome!='committed'),
         'observation_settlement_owner')
    if old['settlement']:return old
    from execution_timing import valid_clock,CLOCK
    start=old['claim']['started'] if old['claim'] else old['request']['issued']
    need(valid_clock(now) and all(now[k]==start[k] for k in CLOCK) and now['now_ms']>=start['now_ms'],'observation_settlement_clock')
    need(outcome!='committed' or old['commit'] is not None,'observation_no_commit')
    later=deepcopy(old);later['settlement']=dict(outcome=outcome,ended=now,charged_ms=old['basis']['reserved_ms'],refunded_ms=0)
    save(service,later,old);return later
