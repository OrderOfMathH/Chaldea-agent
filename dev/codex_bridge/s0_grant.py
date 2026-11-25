"""Match the one-frame request to the original local operator grant."""
from copy import deepcopy
import re

from registration import same


def validate_grant(source,authorization_ref,expected_file_sha256,device_binding,budget,budget_fields):
    if source is None:
        raise ValueError('s0_verified_operator_source_required')
    if not isinstance(device_binding,dict) or set(device_binding)!={'instance','created_timestamp'}:
        raise ValueError('s0_device_binding_required')
    index=device_binding['instance']
    stamp=device_binding['created_timestamp']
    if (not isinstance(index,str) or not re.fullmatch('0|[1-9][0-9]*',index)
            or type(stamp) is not int or stamp<=0):
        raise ValueError('s0_device_binding_required')
    if (not isinstance(budget,dict) or set(budget)!=budget_fields or
            any(type(v) is not int for v in budget.values()) or not 0<budget['timeout_ms']<=60000 or
            any(v!=0 for k,v in budget.items() if k!='timeout_ms')):
        raise ValueError('s0_zero_action_budget_required')
    expected=dict(schema='automata-independent-s0-grant-1',authorization_ref=authorization_ref,
                  file_sha256=expected_file_sha256,device_binding=device_binding,budget=budget,
                  max_frames=1,max_frame_age_ms=1500)
    grant=source.verified_grant(authorization_ref)
    if isinstance(grant,dict) and 'inspect_effect_review' in grant:
        from alice_owner_install import FILE_SHA
        ref=grant['inspect_effect_review']
        if ('s1_effect_review' in grant or expected_file_sha256!=FILE_SHA or index!='1' or
                not isinstance(ref,dict) or set(ref)!={'parent_task_id','review_id','operation_id','operation_sha256'} or
                not isinstance(ref['review_id'],str) or not ref['review_id'].strip() or
                any(not isinstance(ref[k],str) or not re.fullmatch('[0-9a-f]{32}',ref[k])
                    for k in ('parent_task_id','operation_id')) or
                not isinstance(ref['operation_sha256'],str) or not re.fullmatch('[0-9a-f]{64}',ref['operation_sha256'])):
            raise ValueError('inspect_post_one_frame_scope_changed')
        expected['inspect_effect_review']=deepcopy(ref)
    if isinstance(grant,dict) and 's1_effect_review' in grant:
        review=grant['s1_effect_review']
        if (not isinstance(review,dict) or set(review)!={'request_id','operation_id'} or
            not isinstance(review['request_id'],str) or not 0<len(review['request_id'].strip())<=128 or
            not isinstance(review['operation_id'],str) or not re.fullmatch('[0-9a-f]{64}',review['operation_id']) or
            budget['timeout_ms']>30000 or device_binding['instance']!='1'):
            raise ValueError('s1_effect_one_frame_scope_changed')
        expected['s1_effect_review']=deepcopy(review)
    if not same(grant,expected):
        raise ValueError('s0_operator_grant_missing_or_changed')
    return deepcopy(grant)
