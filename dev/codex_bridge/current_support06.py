"""Manual Support declaration after an audited committed swap; no device grant.

Historical audit, current scene review and future execution authorization remain
three distinct records. Only 01 may produce the current review/commit.
"""
from copy import deepcopy
import json
from legacy import digest
from store import Store, encode
from committed_entry06 import validate as validate_history

VERSION='current-support06-20261104-1'
CONTRACT='committed_swap_player_support_restore_v1'
SCHEMA='automata-current-support-request06-1'
DECLARATION='automata-player-support-declaration06-1'


def declarations(db):
    return [(n,json.loads(body)) for n,body in db.execute('SELECT seq,body FROM events ORDER BY seq')
            if json.loads(body).get('event')=='player_scene_restoration_declared']


def reject_old_scene(bridge):
    with bridge.store.connect() as db:
        if any(row.get('declaration',{}).get('schema')==DECLARATION for _,row in declarations(db)):
            raise ValueError('current_support_declaration_invalidates_old_scene_route')


def declare(service,parent_task_id,declaration_id,text,source_ref):
    if not all(isinstance(v,str) and v.strip() for v in (declaration_id,text,source_ref)):
        raise ValueError('explicit_player_declaration_required')
    value=dict(schema=DECLARATION,declaration_id=declaration_id,source='current_user_reply',
        source_ref=source_ref,text=text,scene_declaration='support_list',visual_verified=False,
        old_navigation_effect_inferred=False,old_team_confirmation_inferred=False,
        message_time=None,current_scene=None,execution_authorized=False)
    with Store(service.directory/'session-host').owner():
        service._require_released_entry_owner(parent_task_id)
        b=service._bridge(parent_task_id)
        with b.store.owner(),b.store.transaction() as db:
            s=b.store.state(db);b._check_plan(s)
            if not b.store.stop_file.exists() or s['phase']!='stopped':
                raise ValueError('player_declaration_stopped_parent_required')
            for n,row in declarations(db):
                if row.get('declaration',{}).get('declaration_id')==declaration_id:
                    if row.get('task_id')!=parent_task_id or row['declaration']!=value:
                        raise ValueError('player_declaration_id_conflict')
                    return dict(event_seq=n,event=row,sha256=digest(row))
            b.store.event(db,'player_scene_restoration_declared',task_id=parent_task_id,declaration=value)
            n,row=declarations(db)[-1]
            return dict(event_seq=n,event=row,sha256=digest(row))


def declaration_snapshot(bridge,parent,seq,sha256):
    with bridge.store.connect() as db:
        rows=declarations(db)
        if not rows:raise ValueError('current_support_declaration_missing')
        n,row=rows[-1];d=row.get('declaration',{})
        if (n!=seq or digest(row)!=sha256 or row.get('task_id')!=parent or
                d.get('schema')!=DECLARATION or d.get('source')!='current_user_reply' or
                d.get('scene_declaration')!='support_list' or d.get('visual_verified') is not False or
                d.get('old_navigation_effect_inferred') is not False or d.get('old_team_confirmation_inferred') is not False):
            raise ValueError('current_support_declaration_CAS_changed')
        for event_seq,body in db.execute('SELECT seq,body FROM events WHERE seq>?',(n,)):
            if json.loads(body).get('event') in ('owned_entry_leaf_dispatching','native_v2_dispatched','t1_lifecycle_intent'):
                raise ValueError('current_support_command_after_declaration')
        return dict(event_seq=n,event=deepcopy(row),sha256=sha256)


def snapshot(service,parent,historical_request_id,seq,declaration_sha256,*,review_request_id=None,s0_history=False):
    from execution_entry_live import compare_registered,validate_registered
    t,s,entry=service._entry_snapshot(parent)
    historical=service.entry_reconciliation_request(parent,historical_request_id)
    proof=validate_history(service,historical,t,s,entry,current_support_request_id=review_request_id,s0_history=s0_history)
    receipt=s.get('entry_effect_reconciliations',{}).get(historical_request_id)
    review=s.get('entry_selection_reviews',{}).get(historical_request_id,{})
    commit=s.get('entry_selection_commits',{}).get(historical_request_id,{})
    if s0_history:compare_registered(proof,review,commit,receipt)
    else:validate_registered(service._bridge(parent),s,entry,review,commit,receipt)
    historical_fields={k:historical[k] for k in ('request_id','action_id','pending_sha256','task_binding','original_pending')}
    historical_fields.update(schema='automata-entry-effect-reconciliation01-1',outcome='team_preparation_verified')
    if review.get('request')!=historical or any(receipt.get(k)!=v for k,v in historical_fields.items()):
        raise ValueError('current_support_historical_request_changed')
    if (s['cursor']!=0 or s['used_actions']!=[] or entry.get('initial_entry') is not True or
            any(entry.get(k)!=0 for k in ('entry_count','retreat_count','reentry_count'))):
        raise ValueError('current_support_initial_entry_only')
    d=declaration_snapshot(service._bridge(parent),parent,seq,declaration_sha256)
    fields=dict(schema=SCHEMA,version=VERSION,registration_kind=CONTRACT,review_kind='player_support_restore',
        parent_task_id=parent,historical_request_id=historical_request_id,
        historical_request_sha256=digest(historical),historical_registered_receipt_sha256=digest(receipt),
        historical_audit_sha256=digest(proof),historical_action=deepcopy(proof['action']),
        entry_sha256=proof['entry_sha256'],effect_receipt_sha256=proof['effect_receipt_sha256'],
        action_id=proof['action']['action_id'],original_pending=None,pending_sha256=digest(None),
        declaration=d,declaration_event_seq=seq,declaration_sha256=declaration_sha256,
        **{k:deepcopy(historical[k]) for k in ('task_binding','cursor','used_actions','retry','progress_sha256',
            'family_budget_sha256','run_family','binding','stop_mtime_ns')},
        current_scene=None,execution_authorized=False,STOP_preserved=True,device_dispatch=False)
    return fields,t,s,entry


def validate(service,request,*,s0_history=False):
    expected,t,s,entry=snapshot(service,request['parent_task_id'],request['historical_request_id'],
        request['declaration_event_seq'],request['declaration_sha256'],review_request_id=request['request_id'],s0_history=s0_history)
    if any(request.get(k)!=v for k,v in expected.items()):
        raise ValueError('current_support_request_snapshot_changed')
    return t,s,entry


def request(service,parent_task_id,request_id,historical_request_id,declaration_event_seq,
            declaration_sha256,expected_entry_sha256,expected_effect_receipt_sha256,operator,authorization_ref):
    if not all(isinstance(v,str) and v.strip() for v in (request_id,historical_request_id,operator,authorization_ref)):
        raise ValueError('current_support_explicit_reference_required')
    if type(declaration_event_seq)is not int or declaration_event_seq<1:
        raise ValueError('current_support_declaration_sequence_required')
    with Store(service.directory/'session-host').owner():
        service._require_released_entry_owner(parent_task_id)
        b=service._bridge(parent_task_id)
        with b.store.owner():
            fields,t,s,entry=snapshot(service,parent_task_id,historical_request_id,declaration_event_seq,declaration_sha256,review_request_id=request_id)
            if fields['entry_sha256']!=expected_entry_sha256 or fields['effect_receipt_sha256']!=expected_effect_receipt_sha256:
                raise ValueError('current_support_CAS_changed')
            value=dict(fields,request_id=request_id,operator=operator,authorization_ref=authorization_ref,
                status='awaiting_current_01_support_review')
            with service.registry.transaction() as db:
                service._require_released_entry_owner(parent_task_id)
                validate(service,value)
                old=db.execute('SELECT body FROM entry_reconciliation_requests WHERE id=?',(request_id,)).fetchone()
                if old and json.loads(old[0])!=value:raise ValueError('current_support_request_id_conflict')
                if not old:
                    exists=db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='entry_continuations'").fetchone()
                    if exists and db.execute('SELECT id FROM entry_continuations WHERE parent=?',(parent_task_id,)).fetchone():
                        raise ValueError('current_support_existing_continuation_requires_reconciliation')
                    db.execute('INSERT INTO entry_reconciliation_requests VALUES(?,?)',(request_id,encode(value)))
            # Repair a lost event write on retry; never create another declaration.
            with b.store.transaction() as db:
                matches=[json.loads(x[0]) for x in db.execute('SELECT body FROM events')
                    if json.loads(x[0]).get('event')=='entry_effect_reconciliation_requested' and
                    json.loads(x[0]).get('request',{}).get('request_id')==request_id]
                if matches and (len(matches)!=1 or matches[0]['request']!=value):
                    raise ValueError('current_support_request_event_conflict')
                if not matches:b.store.event(db,'entry_effect_reconciliation_requested',task_id=parent_task_id,request=value)
            return value


def verify_receipt(service,request,state,entry,receipt,*,s0_history=False):
    validate(service,request,s0_history=s0_history)
    import execution_player_restore as consumer
    if getattr(consumer,'COMMITTED_SUPPORT_CONTRACT',None)!=CONTRACT:
        raise ValueError('01_current_support_consumer_not_integrated')
    review=state.get('entry_selection_reviews',{}).get(request['request_id'],{})
    commit=state.get('entry_selection_commits',{}).get(request['request_id'],{})
    if (review.get('request')!=request or review.get('action')!=request['historical_action'] or
            review.get('sha256')!=digest({k:v for k,v in review.items() if k!='sha256'}) or
            review.get('player_restore_declaration')!=request['declaration'] or
            review.get('original_entry')!=entry or review.get('entry_sha256')!=request['entry_sha256'] or
            review.get('status')!=consumer.STATUS or commit.get('contract')!='parent_immutable_checkpoint_v2' or
            commit.get('status')!='committed' or commit.get('review_sha256')!=review['sha256'] or
            commit.get('before_sha256')!=request['entry_sha256'] or
            commit.get('after_state')!=consumer.target_checkpoint(entry,review) or
            commit.get('after_digest')!=digest(commit.get('after_state')) or
            receipt.get('verified_checkpoint',{}).get('entry_state')!=commit.get('after_state') or
            receipt.get('evidence',{}).get('review_sha256')!=review['sha256']):
        raise ValueError('current_support_original_review_commit_changed')
    consumer.validate_committed_frame(state,request,review['frame'])
    frame=review['frame'];evidence=receipt['evidence']
    expected=dict(device_binding=frame['binding'],owner=review['owner'],verifier=review['reader_pins'],
        evidence_kind=review['evidence_kind'],selection_frame=review['selection_frame'],
        player_declaration=request['declaration'],old_action_effect_verified=False,
        frames=[dict(original_path=frame['original_path'],sha256=frame['sha256'],frame_id=frame['frame_id'],
            capture_started=frame['capture_started'],consumer_readable=review['consumer_readable'],verified_at=review['checked'])])
    if any(evidence.get(k)!=v for k,v in expected.items()):
        raise ValueError('current_support_receipt_current_evidence_changed')
