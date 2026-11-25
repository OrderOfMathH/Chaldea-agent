"""Local opaque identities from verified data. No inference from slot/row alone.

Cards persist only within a confirmed deal epoch. Support persistence requires
an independently accepted continuity tracker, not row position or CE/NP values.
This module never accepts producer-provided entity_id/candidate_id as identity.
"""
from copy import deepcopy
import uuid
from legacy import digest


def bind_entities(envelope,review,previous=None):
    old=deepcopy(previous or {});book={};errors=[];cards=None;support=None;np_cards=None
    scope={k:envelope['binding'][k] for k in ('session_id','plan_sha256','quest_attempt_id','wave','turn','identity_generation','card_generation')}
    scope.update({k:envelope['lifecycle'][k] for k in ('collector_id','capture_session_id','generation','device_session_id')})
    scope['boot_id']=envelope['clock']['boot_id']
    scope_id=digest(scope)
    def accepted(name):
        return review.get('fresh') and review.get('field_review',{}).get(name,{}).get('status')=='verified'
    values=review.get('verified_fields',{})
    if accepted('cards'):
        source=values['cards'];fingerprint=[{k:c[k] for k in ('slot','owner','color')} for c in source]
        complete=(len(source)==5 and {c['slot'] for c in source}=={1,2,3,4,5} and
                  all(c['owner'] and c['color'] in ('Q','A','B') and type(c['selectable']) is bool for c in source))
        prior=old.get('cards',{})
        if not complete:errors.append('card_identity_or_selectability_unknown')
        elif prior.get('scope_id')==scope_id and prior.get('fingerprint')!=fingerprint:
            errors.append('deal_changed_without_generation_bump')
        else:
            ids=prior['ids'] if prior.get('scope_id')==scope_id else {str(c['slot']):'card-'+uuid.uuid4().hex for c in source}
            cards=[dict(c,entity_id=ids[str(c['slot'])]) for c in source]
            book['cards']=dict(scope_id=scope_id,scope=scope,fingerprint=fingerprint,ids=ids,
                               last_frame_id=envelope['frame']['frame_id'])
    else:errors.append('cards_not_independently_verified')
    if accepted('np_cards') and accepted('party_slots'):
        source=values['np_cards'];party=values['party_slots']
        fingerprint={m:{k:c.get(k) for k in ('slot','owner')} for m,c in source.items()}
        complete=bool(source) and all(c.get('owner')==m and c.get('slot')==party.get(m) in (1,2,3)
            and type(c.get('selectable')) is bool and c.get('frame_id')==envelope['frame']['frame_id'] for m,c in source.items())
        prior=old.get('np_cards',{})
        if not complete:errors.append('np_identity_or_selectability_unknown')
        elif prior.get('scope_id')==scope_id and prior.get('fingerprint')!=fingerprint:
            errors.append('np_changed_without_generation_bump')
        else:
            ids=prior['ids'] if prior.get('scope_id')==scope_id else {m:'np-'+uuid.uuid4().hex for m in source}
            np_cards={m:dict(c,entity_id=ids[m]) for m,c in source.items()}
            book['np_cards']=dict(scope_id=scope_id,scope=scope,fingerprint=fingerprint,ids=ids,last_frame_id=envelope['frame']['frame_id'])
    if accepted('support_list') and accepted('support_tracks'):
        listing=values['support_list'];tracks=values['support_tracks'];index={t['row_id']:t for t in tracks['rows']}
        keys=[t['track_key'] for t in tracks['rows']]
        if (tracks['list_generation']!=listing['list_generation'] or len(index)!=len(tracks['rows']) or
            len(keys)!=len(set(keys)) or set(index)!={row['row_id'] for row in listing['rows']}):
            errors.append('support_tracking_not_one_to_one')
        else:
            support_scope=digest(dict(scope,list_generation=listing['list_generation']))
            prior=old.get('support',{});known=prior.get('tracks',{}) if prior.get('scope_id')==support_scope else {}
            result=[];saved={}
            for row in listing['rows']:
                track=index[row['row_id']];key=track['track_key'];last=known.get(key)
                fingerprint=digest(dict(appearance_sha256=track['appearance_sha256'],values=row['values']))
                if last and last['fingerprint']!=fingerprint:
                    errors.append('support_track_content_changed:'+key);continue
                ident=last['candidate_id'] if last else 'support-'+uuid.uuid4().hex
                saved[key]=dict(candidate_id=ident,fingerprint=fingerprint)
                result.append(dict(row,candidate_id=ident))
            if len(result)==len(listing['rows']):
                support=dict(list_generation=listing['list_generation'],rows=result)
                book['support']=dict(scope_id=support_scope,tracks=saved,last_frame_id=envelope['frame']['frame_id'])
    else:errors.append('support_continuity_not_independently_verified')
    # Unknown or changed input invalidates affected bindings; old IDs are not carried silently.
    return dict(book=book,cards=cards,np_cards=np_cards,support_list=support,blockers=errors,device_dispatch=False)
