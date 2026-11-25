"""01 boundary schemas and OFFLINE correlation review, not a device adapter.

Reuses existing bbc_wire.review_reply when raw BBC whole-task replies exist.
Transport return can never prove a skill, card, Break, restore or close effect.
No function dispatches, leases a device, or mutates bridge progress.
"""
from observation_contract import object_schema as obj, TEXT,SHA,UINT,STAMP,BINDING,validate_shape
from legacy import digest
from bbc_wire import review_reply

OWNER=obj(dict(owner_id=TEXT,device_session_id=TEXT,lease_id=TEXT,lease_generation=UINT,
               host_id=SHA,boot_id=SHA,domain_id=SHA))
REF=obj(dict(frame_id=TEXT,frame_sha256=SHA,captured_ms=STAMP))
REQUEST=obj(dict(schema_version={'const':'automata-adapter-request-1'},reference_only={'const':True},
    operation_id=TEXT,action_id=TEXT,idempotency_key=TEXT,binding=BINDING,owner=OWNER,pre_frame=REF,
    action={'type':'object'},deadline_ms=STAMP))
RECEIPT=obj(dict(schema_version={'const':'automata-adapter-receipt-1'},operation_id=TEXT,action_id=TEXT,
    idempotency_key=TEXT,request_sha256=SHA,owner=OWNER,
    status={'enum':['scheduled','dispatched','returned','rejected','unknown']},
    dispatched_ms={'type':['number','null'],'minimum':0},returned_ms=STAMP,
    transport_request_id={'type':['string','null']},native_request_id_echoed={'type':'boolean'},
    native_command={'type':['string','null']},native_return={},effect_confirmed={'const':False}))
EFFECT=obj(dict(schema_version={'const':'automata-adapter-effect-1'},operation_id=TEXT,action_id=TEXT,
    request_sha256=SHA,owner=OWNER,post_binding=BINDING,post_frame=REF,post_observation_sha256=SHA,
    field_evidence_ids={'type':'array','minItems':1,'uniqueItems':True,'items':TEXT},
    outcome={'enum':['observed','unknown','conflict']},source={'const':'observed_frame'},
    local_verifier_id=TEXT,checkpoint_sha256={'type':['string','null'],'pattern':'^[0-9a-f]{64}$'}))


def review_exchange(request,receipt,effect,allowed_action,owner,now_ms):
    """Validate correlation only. Semantic/visual acceptance remains 01/03 work.

    allowed_action and owner must come from the local core, never the model or
    the response. No accepted visual data is returned by this function.
    """
    validate_shape(request,REQUEST);validate_shape(receipt,RECEIPT)
    if effect is not None:validate_shape(effect,EFFECT)
    errors=[];raw_review=None
    if request['action']!=allowed_action:errors.append('action_not_in_local_allowed_set')
    if request['owner']!=owner:errors.append('device_owner_or_lease_mismatch')
    if not request['pre_frame']['captured_ms']<=now_ms<=request['deadline_ms']:
        errors.append('deadline_expired_or_future_pre_frame')
    sha=digest(request)
    for label,item in [('receipt',receipt),('effect',effect)]:
        if item is None:continue
        for k in ('operation_id','action_id'):
            if item[k]!=request[k]:errors.append(label+'_correlation:'+k)
        if item['request_sha256']!=sha:errors.append(label+'_request_hash_mismatch')
        if item['owner']!=owner:errors.append(label+'_owner_or_lease_mismatch')
    if receipt['idempotency_key']!=request['idempotency_key']:errors.append('receipt_idempotency_mismatch')
    dispatched=receipt['dispatched_ms'];returned=receipt['returned_ms']
    if dispatched is None or not request['pre_frame']['captured_ms']<=dispatched<=returned<=now_ms:
        errors.append('receipt_dispatch_time_unproven')
    if receipt['status'] not in ('returned','dispatched'):errors.append('receipt_not_sufficient')
    if receipt['native_request_id_echoed'] and not receipt['transport_request_id']:
        errors.append('native_request_id_claim_without_id')
    if receipt['native_command'] is not None:
        raw_review=review_reply(receipt['native_command'],receipt['native_return'])
        if raw_review['status'] in ('unknown','rejected','failed','cancelled'):errors.append('native_reply_not_successful')
    if effect is None:errors.append('effect_missing_reconcile_no_resend')
    else:
        if effect['outcome']!='observed':errors.append('effect_unknown_or_conflicting')
        post=effect['post_frame'];pre=request['pre_frame']
        if post['frame_id']==pre['frame_id'] or dispatched is None or not dispatched<post['captured_ms']<=now_ms:
            errors.append('effect_not_new_after_dispatch')
        before=request['binding'];after=effect['post_binding']
        for k in ('session_id','plan_sha256','quest_attempt_id','wave','turn'):
            if before[k]!=after[k]:errors.append('effect_binding_mismatch:'+k)
        if after['state_version']<=before['state_version']:errors.append('effect_state_version_not_advanced')
        increment=1 if request['action'].get('kind') in ('swap','restore') else 0
        for k in ('identity_generation','card_generation'):
            if after[k]!=before[k]+increment:errors.append('effect_generation_mismatch:'+k)
        if request['action'].get('kind')=='restore' and effect['checkpoint_sha256'] is None:
            errors.append('restore_checkpoint_missing')
    return dict(schema_version='automata-adapter-review-1',correlation_valid=not errors,blockers=errors,
                native_review=raw_review,semantic_effect_verified=False,effect_confirmed=False,
                device_dispatch=False,recovery_policy='reconcile_before_any_new_dispatch; never_blind_resend',
                remaining=['01 exclusive device lease and persistent journal','03 independently verified post-frame',
                           '01 per-action effect and restore checkpoint verification'])
