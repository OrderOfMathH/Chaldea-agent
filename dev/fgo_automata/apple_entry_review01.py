"""AP interruption/selection review helpers for the original entry API.

No input, cost reservation, parent mutation or inferred AP increase. A returned
confirmation needs positive recovery evidence from apple_refill01; hidden AP stays unknown.
"""
from copy import deepcopy
from execution_native import require

REVIEW_KINDS=('apple_interruption','apple_selected','apple_confirmed')
OUTCOMES={kind+'_verified':kind for kind in REVIEW_KINDS}


def review_contract(action,kind):
    require(kind in REVIEW_KINDS and action and action.get('dispatch_state')=='awaiting_effect',
        'apple_review_original_returned_ticket_required')
    if kind=='apple_interruption':
        require(action.get('kind') in ('repeat_quest','open_same_quest') and
            action.get('after_scene')=='support_list' and action.get('next_phase')=='support',
            'apple_interruption_original_entry_required')
        phase='ap_refill'
    elif kind=='apple_confirmed':
        target=action.get('target') or {}
        require(action.get('kind')=='confirm_apple' and action.get('after_scene')=='ap_refill_effect' and
            action.get('next_phase')=='ap_refill_effect' and target.get('item_id')==104 and
            type(target.get('quantity')) is int and target['quantity']==1 and target.get('selection_action_id'),
            'apple_confirmation_original_blue_one_required')
        phase='support'
    else:
        target=action.get('target') or {}
        require(action.get('kind')=='select_apple' and action.get('after_scene')=='ap_refill_confirm' and
            action.get('next_phase')=='ap_refill_confirm' and target.get('item_id')==104 and
            type(target.get('quantity')) is int and target['quantity']==1 and
            type(target.get('ap_before')) is int and target['ap_before']>=0 and
            type(target.get('inventory_before')) is int and target['inventory_before']>0,
            'apple_selection_original_blue_one_required')
        phase='ap_refill_confirm'
    return kind+'_verified',phase,'owned_verified_'+kind


def load_reader(kind='apple_interruption'):
    if kind=='apple_confirmed':
        from execution_player_restore import load_reader as support_reader
        return support_reader()
    import hashlib
    from apple_pixels03 import ApplePixels03,ASSETS
    reader=ApplePixels03()
    return reader,dict(module='apple_pixels03',assets_sha256=hashlib.sha256((ASSETS/'manifest.json').read_bytes()).hexdigest())


def pixel_report(reader,frame,kind,plan,entry):
    if kind=='apple_confirmed':
        from apple_refill01 import support_return_report
        return support_return_report(reader,frame,plan,entry)
    raw=reader.read(frame['original_path'],frame_id=frame['frame_id'],context={})
    values=raw['values'];proof={}
    for key in ('scene','apple_confirmation'):
        item=raw['evidence'].get(key) or {}
        proof[key]=dict(item,current_png_sha256=item.get('frame_sha256'),roi=item.get('roi_original_xyxy'))
    return dict(source_png_sha256=raw['frame_sha256'],scene=values.get('scene'),
        apple_confirmation=deepcopy(values.get('apple_confirmation')),apple_report=raw,evidence=proof)


def fields(kind):
    if kind=='apple_confirmed':return ('scene','ap_recovery_closed')
    return ('scene',) if kind=='apple_interruption' else ('scene','apple_confirmation')


def blockers(action,kind,entry,report):
    review_contract(action,kind)
    if kind=='apple_interruption':
        if action['kind']=='repeat_quest':
            require(entry.get('previous_settlement'),'apple_repeat_original_settlement_required')
        return [] if report.get('scene')=='ap_refill' else ['current_AP_list_required']
    p=entry.get('apple_refill_policy') or {}
    require(p.get('item_id')==104 and type(p.get('max_count')) is int and 0<p['max_count']<=3,
        'original_blue_apple_policy_required')
    if kind=='apple_confirmed':
        from apple_refill01 import confirmation_effect
        _,waiting=confirmation_effect(entry,action,confirmation_frame(report))
        return [waiting] if waiting else []
    selected=report.get('apple_confirmation') or {}
    return [] if (report.get('scene')=='ap_refill_confirm' and selected.get('item_id')==104 and
        type(selected.get('quantity')) is int and selected['quantity']==1 and selected.get('enabled') is True
        ) else ['one_current_blue_apple_confirmation_required']


def confirmation_frame(report):
    fid=report.get('frame_id')
    return dict(frame_id=fid,scene=report.get('scene'),ap_recovery_closed=report.get('ap_recovery_closed'),
        field_evidence={key:fid for key in ('scene','ap_recovery_closed')
            if report.get(key) is not None and report.get('evidence',{}).get(key,{}).get('roi')})


def checkpoint(entry,review,kind):
    action=review['action'];report=review['report']
    require(not blockers(action,kind,entry,report),'apple_review_current_page_required')
    target=deepcopy(entry);target['pending']=None
    target['phase']=review_contract(action,kind)[1]
    if kind=='apple_interruption':
        target['apple_interrupted_entry']=deepcopy(action)
    elif kind=='apple_confirmed':
        from apple_refill01 import confirmation_effect,apply_confirmation
        frame=confirmation_frame(report)
        require(frame['frame_id']==review['frame']['frame_id'],'apple_confirmation_review_frame_changed')
        effect,waiting=confirmation_effect(entry,action,frame)
        require(waiting is None,'apple_confirmation_current_result_required')
        apply_confirmation(target,action,frame,effect)
    else:
        target['apple_selected']=dict(action=deepcopy(action),confirmation_frame_id=review['frame']['frame_id'])
    target.setdefault('apple_page_reviews',{})[review['review_id']]=dict(action=deepcopy(action),
        review_sha256=review['sha256'],frame_id=review['frame']['frame_id'],scene=report['scene'],
        kind=kind,apple_consumption_verified=False,entry_effect_verified=kind=='apple_confirmed',
        page_transition_completed=kind=='apple_confirmed',current_AP_increase_verified=False)
    return target
