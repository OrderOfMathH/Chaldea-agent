"""Finite observed free-notice transitions, not a popup click loop.

Kinds describe separately delivered 03 readers. A name here never enables
input: the original owner must load that kind's sealed pixel reader first.
"""
KINDS=('cumulative_login_bonus','consecutive_login_bonus','dramalogue_login_bonus','grand_campaign_login_bonus','waxing_moon_login_bonus','winter_countdown_login_bonus','winter_special_login_bonus','friend_points_notice')
NEXT=dict(zip(KINDS[:4],KINDS[1:5]))
NEXT['winter_countdown_login_bonus']='winter_special_login_bonus'
NEXT['winter_special_login_bonus']='friend_points_notice'
PURPOSES={kind:'one_'+kind.removesuffix('_bonus')+'_notification_dismiss_zero_resources' for kind in KINDS}


def next_kind(kind,entry=None):
    if (kind=='consecutive_login_bonus' and entry and verified_interruption(entry) and
            entry['interrupted_pending']['kind']=='repeat_quest'):
        return 'winter_countdown_login_bonus'
    if kind not in NEXT:raise ValueError('specific_notice_successor_unsupported')
    return NEXT[kind]


def interruption_kind(action):
    if action.get('dispatch_state')!='awaiting_effect':raise ValueError('login_interruption_requires_returned_action')
    if action.get('kind')=='team_confirm_formation':return 'cumulative_login_bonus'
    if (action.get('kind')=='repeat_quest' and action.get('after_scene')=='support_list' and
            action.get('next_phase')=='support' and action.get('target',{}).get('page')=='continue'):
        return 'consecutive_login_bonus'
    raise ValueError('login_interruption_action_unsupported')


def verified_interruption(entry):
    try:kind=interruption_kind(entry.get('interrupted_pending') or {})
    except ValueError:return False
    proof=entry.get('interruption') or {}
    return (proof.get('kind')==kind and bool(proof.get('review_sha256')) and
        proof.get('formation_effect_verified') is False and proof.get('input_retry_allowed') is False)


def home_notice_pair(entry,action):
    original=(entry.get('interrupted_pending') or {}).get('kind')
    return ((original=='team_confirm_formation' and action.get('target',{}).get('popup_kind')=='waxing_moon_login_bonus') or
        (original=='repeat_quest' and verified_interruption(entry) and
         action.get('target',{}).get('popup_kind') in ('consecutive_login_bonus','winter_countdown_login_bonus','winter_special_login_bonus','friend_points_notice')))


def verified_transition(entry):
    kind=entry.get('current_notice_kind','cumulative_login_bonus')
    if kind==KINDS[0]:return True
    if kind=='consecutive_login_bonus' and verified_interruption(entry) and entry['interrupted_pending']['kind']=='repeat_quest':return True
    transition=entry.get('last_notice_transition') or {}
    action=transition.get('action') or {}
    try:successor=next_kind(transition.get('from_kind'),entry)
    except ValueError:return False
    return (kind in KINDS and successor==kind==transition.get('to_kind') and
            action.get('kind')=='dismiss_login_bonus' and action.get('dispatch_state')=='awaiting_effect' and
            action.get('target',{}).get('popup_kind')==transition.get('from_kind') and
            bool(transition.get('review_sha256')) and transition.get('team_confirm_verified') is False)
