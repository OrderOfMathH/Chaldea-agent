"""One observed control per existing ReentrySession ticket; no navigation engine."""
from copy import deepcopy
from execution_native import require, control_point
from support_policy import match_support


SCENES = dict(back_from_cards='battle_cards', open_battle_menu='battle_command',
              choose_retreat='battle_menu', confirm_retreat='retreat_confirmation',
              open_same_quest='quest_list', refresh_support='support_list',
              select_support='support_list', enter_quest='team_confirmation')
SCENES.update(support_details='support_list',support_return='support_details',support_scroll='support_list')
SCENES['support_skill_panel']='support_list'
SCENES.update(team_change_formation='team_confirmation',team_open_master_equipment='team_confirmation')
SCENES['team_return_master_equipment']='team_master_equipment_details'
SCENES.update(team_swap_slots='team_formation_configuration',team_confirm_formation='team_formation_configuration')
SCENES['dismiss_login_bonus']='login_bonus_popup'
SCENES['dismiss_support_expired']='support_selection_expired'
SCENES['title_touch']='title_screen'
SCENES['confirm_support_refresh']='support_refresh_confirmation'
SCENES.update(settlement_next='battle_result',decline_friend_request='battle_result',repeat_quest='battle_result')
SCENES['home_list_scroll']='home'
SCENES['home_open_main_interlude']='home'
SCENES['home_open_crown']='home'
SCENES['main_interlude_list_scroll']='main_interlude_list'
SCENES.update(ap_refill_scroll='ap_refill',select_apple='ap_refill',confirm_apple='ap_refill_confirm')


def formation_slots(frame, after=False):
    """Current pixels must independently report every slot of this trial party."""
    rows=frame.get('team_slots')
    if rows is None:
        report=frame.get('formation_report') or {}
        require(report.get('frame_sha256')==frame.get('owned_frame',{}).get('sha256'),'formation_report_pixels_unbound')
        rows=[dict(slot=r.get('slot'),svt_id=r.get('atlas_id'),is_support=r.get('support')) for r in report.get('slots',[])]
    ids=[605200,505500,1001800,205400,106500,1102200] if after else [505500,605200,1001800,205400,106500,1102200]
    require(isinstance(rows,list) and len(rows)==6 and all(isinstance(r,dict) for r in rows),
        'current_six_formation_slots_required')
    require([r.get('slot') for r in rows]==list(range(1,7)) and [r.get('svt_id') for r in rows]==ids and
        [r['slot'] for r in rows if r.get('is_support') is True]==[4],
        'formation_identity_or_slot_mismatch')
    return rows


def formation_binding(frame, kind, party_generation, quest_attempt_id):
    from execution_pages import digest
    rows=formation_slots(frame,after=kind=='team_confirm_formation')
    result=dict(party_generation=party_generation,quest_attempt_id=quest_attempt_id,formation_digest=digest(rows))
    if kind=='team_swap_slots':result.update(from_slot=1,to_slot=2,from_svt_id=rows[0]['svt_id'],to_svt_id=rows[1]['svt_id'])
    return result


class ReentryNativeAdapter:
    capabilities = tuple(SCENES)

    def __init__(self, session, transport, get_frame, clock_ms, stopped, validate_live=None, before_leaf=None):
        self.session, self.transport, self.get_frame = session, transport, get_frame
        self.clock_ms, self.stopped, self.validate_live = clock_ms, stopped, validate_live
        self.evidence_kind = ('supervised_owned_adapter' if getattr(transport,'session',None) else 'accepted_device_adapter') if transport.live else 'test_double'
        self.acceptance_id = getattr(transport,'acceptance_id',None)
        self.before_leaf=before_leaf

    def dispatch(self, ticket):
        # ReentrySession already persisted the intent and owns its one cursor.
        f = deepcopy(self.get_frame())
        s = self.session.state; policy = s['contract']['support_snapshot']
        require(not self.stopped() and not (self.session.directory/'STOP').exists(), 'reentry_stopped')
        require(ticket['action_id'] == s['pending']['action_id'] and
                ticket['policy_sha256'] == policy['sha256'], 'reentry_ticket_or_policy_changed')
        require(all(f.get(k) == v for k, v in ticket['context'].items()) and
                f.get('quest_identity') == ticket['quest_identity'] and f.get('region') == 'JP' and
                f.get('plan_sha256') == s['contract']['plan_sha256'], 'reentry_frame_binding_changed')
        require(self.session._fresh(f.get('captured_ms'), self.clock_ms()) and
                f['captured_ms'] >= ticket['captured_ms'], 'reentry_frame_expired')
        if self.transport.live:
            require(callable(self.validate_live) and self.validate_live(f, ticket) is True,
                    'reentry_live_observation_not_accepted')
        else:
            require(f.get('native_evidence_kind') == 'synthetic_test_double', 'reentry_fixture_required')
        kind = ticket['kind']; target = ticket['target']
        require(f.get('scene') == SCENES[kind], 'reentry_scene_changed')
        binding = dict(quest_identity=ticket['quest_identity'])
        from apple_refill01 import LEAVES as APPLE_LEAVES,binding as apple_binding
        if kind in APPLE_LEAVES:binding=apple_binding(self.session,ticket,f)
        from settlement_navigation01 import LEAVES as RESULT_LEAVES,binding as result_binding
        if kind in RESULT_LEAVES:binding=result_binding(self.session,ticket,f)
        if kind=='confirm_support_refresh':
            opened=s.get('refresh_opened',{}).get('action',{})
            require(s['phase']=='support_refresh_confirmation' and opened.get('kind')=='refresh_support' and
                opened.get('dispatch_state')=='awaiting_effect' and opened.get('action_id')==target.get('refresh_action_id') and
                opened.get('target',{}).get('list_generation')==target.get('list_generation'),
                'support_refresh_original_open_changed')
            binding.update(refresh_action_id=opened['action_id'],list_generation=target['list_generation'])
        if kind=='title_touch':
            closed=s.get('support_expiry_closed',{}).get('action',{})
            require(s['phase']=='title' and closed.get('kind')=='dismiss_support_expired' and
                closed.get('dispatch_state')=='awaiting_effect' and closed.get('action_id')==target.get('closed_action_id'),
                'title_original_close_required')
            binding['closed_action_id']=closed['action_id']
        if kind=='dismiss_support_expired':
            rejected=s.get('rejected_entry',{}).get('action',{})
            require(s['phase']=='support_expired' and rejected.get('kind')=='enter_quest' and
                rejected.get('dispatch_state')=='awaiting_effect' and rejected.get('action_id')==target.get('rejected_action_id'),
                'support_expiry_original_rejected_entry_required')
            binding['rejected_action_id']=rejected['action_id']
        if kind in ('home_list_scroll','home_open_main_interlude','main_interlude_list_scroll','home_open_crown'):
            from home_navigation01 import verified_page_checkpoint
            require(verified_page_checkpoint(s,SCENES[kind]) and f.get('list_generation')==target.get('list_generation') and
                target.get('party_generation')==f['identity_generation'] and target.get('quest_attempt_id')==f['quest_attempt_id'],
                'home_navigation_binding_changed')
            binding=deepcopy(target)
        if kind=='dismiss_login_bonus':
            from notice_contract01 import KINDS,verified_interruption
            notice=s.get('current_notice_kind','cumulative_login_bonus')
            require(s['phase']=='entry_interrupted' and verified_interruption(s) and
                notice in KINDS and f.get('popup_kind')==target.get('popup_kind')==notice and
                target.get('party_generation')==f['identity_generation'] and target.get('quest_attempt_id')==f['quest_attempt_id'],
                'login_notice_binding_changed')
            binding=deepcopy(target)
        if kind in ('team_change_formation','team_open_master_equipment','team_return_master_equipment'):
            require(target.get('party_generation')==f.get('identity_generation') and
                target.get('quest_attempt_id')==f.get('quest_attempt_id'),'team_preparation_generation_changed')
            binding.update(party_generation=target['party_generation'],quest_attempt_id=target['quest_attempt_id'])
            if kind=='team_return_master_equipment':
                require(f.get('mystic_code')==target.get('mystic_code') and
                    f.get('field_evidence',{}).get('mystic_code')==f['frame_id'],
                    'master_detail_identity_changed_or_unknown')
        if kind in ('team_swap_slots','team_confirm_formation'):
            expected=formation_binding(f,kind,f['identity_generation'],f['quest_attempt_id'])
            require(target==expected,'formation_ticket_target_changed')
            binding.update(party_generation=expected['party_generation'],quest_attempt_id=expected['quest_attempt_id'])
        if kind == 'confirm_retreat':
            require(f.get('dialog_kind') == 'active_quest_retreat', 'not_active_retreat_dialog')
        if kind in ('select_support', 'refresh_support','support_details','support_scroll','support_return','support_skill_panel'):
            require(f.get('list_generation') == target['list_generation'], 'support_list_changed_before_click')
            binding['list_generation'] = target['list_generation']
        if kind=='support_skill_panel':
            require(f.get('support_panel')==target['from_panel']=='append' and target['to_panel']=='owned',
                'support_panel_prestate_changed')
            binding.update(from_panel=target['from_panel'],to_panel=target['to_panel'])
        if kind=='support_details':
            rows=[r for r in f.get('support_rows',[]) if r.get('row_id')==target['row_id'] and r.get('candidate_id')==target['candidate_id']]
            require(len(rows)==1,'support_detail_candidate_changed')
            binding.update(row_id=target['row_id'],candidate_id=target['candidate_id'])
        if kind=='support_return':
            require(f.get('support_detail',{}).get('candidate_id')==target['candidate_id'],'support_detail_candidate_changed')
            binding['candidate_id']=target['candidate_id']
        if kind == 'select_support':
            from repeat_entry01 import is_repeat_select,repeat_source
            if is_repeat_select(ticket):
                require(target['repeat_action_id']==repeat_source(s)['action']['action_id'] and
                    f.get('normal_entry_permission',{}).get('authorization_id'),'repeat_selection_permission_or_origin_changed')
            rows = [r for r in f.get('support_rows', []) if r.get('row_id') == target['row_id']]
            require(len(rows) == 1 and match_support(policy, rows[0])['status'] == 'match', 'same_support_row_no_longer_matches')
            # A row coordinate/index alone does not identify a candidate after refresh.
            chosen = s['last_support']; current = rows[0]
            require(chosen.get('candidate_id') and current.get('candidate_id') == chosen['candidate_id'],
                    'support_candidate_identity_unknown_or_changed')
            require(current.get('values') == chosen.get('values'), 'support_candidate_fields_changed')
            binding.update(row_id=target['row_id'], candidate_id=chosen['candidate_id'])
        if kind == 'enter_quest':
            selected = f.get('selected_support', {})
            if s.get('confirmed_current_team'):
                from current_team_entry01 import matches
                require(matches(s,f) and self.session._party_matches(f.get('party')),'current_declared_team_changed')
            else:
                require(s['last_support'] and s['last_support'].get('candidate_id') and
                        selected.get('candidate_id') == s['last_support']['candidate_id'] and
                        match_support(policy, selected)['status'] == 'match' and
                        self.session._party_matches(f.get('party')), 'borrowed_support_or_team_not_verified')
            binding['candidate_id'] = selected['candidate_id']
        if kind=='support_scroll':
            require(f.get('support_scroll_available') is True,'support_scroll_not_observed')
        point = control_point(f, kind, binding)
        if kind in ('home_list_scroll','main_interlude_list_scroll'):
            from home_navigation01 import gesture_point
            point=gesture_point(f,binding,kind)
        def guard():
            require(not self.stopped() and not (self.session.directory/'STOP').exists() and
                    self.session._fresh(f.get('captured_ms'), self.clock_ms()), 'reentry_stop_or_expiry_at_native_boundary')
            if self.before_leaf:self.before_leaf(ticket,f,point)
        if kind=='support_details':
            control=next(c for c in f['controls'] if c.get('role')==kind and c.get('binding')==binding)
            gesture=control.get('gesture',{})
            require(callable(getattr(self.transport,'long_press_once',None)) and gesture.get('kind')=='long_press' and
                gesture.get('start')==point and gesture.get('end')==point and
                type(gesture.get('duration_ms')) is int and 500<=gesture['duration_ms']<=1000,
                'observed_bounded_long_press_required_no_tap_fallback')
            return self.transport.long_press_once(point,gesture['duration_ms'],f,guard)
        if kind in ('support_scroll','team_swap_slots','home_list_scroll','main_interlude_list_scroll','ap_refill_scroll'):
            control=next(c for c in f['controls'] if c.get('role')==kind and c.get('binding')==binding)
            gesture=control.get('gesture',{})
            require(callable(getattr(self.transport,'swipe_once',None)) and
                    gesture.get('start')==point and gesture.get('end') and gesture.get('duration_ms'),
                    'observed_scroll_gesture_required')
            if kind=='team_swap_slots':
                require(gesture.get('kind')=='drag' and type(gesture['duration_ms']) is int and
                    500<=gesture['duration_ms']<=1000 and gesture['end']!=point,
                    'formation_observed_portrait_drag_required')
            if kind in ('home_list_scroll','main_interlude_list_scroll'):
                require(gesture_point(f,binding,kind)==point,'home_gesture_changed_before_dispatch')
            return self.transport.swipe_once(point,gesture['end'],gesture['duration_ms'],f,guard)
        receipt=self.transport.touch_once(point, f, guard)
        if kind=='team_return_master_equipment':
            receipt=dict(receipt,returned_ms=self.clock_ms(),
                clock_domain={k:f['clock'][k] for k in ('host_id','boot_id','domain_id','source','unit')})
        return receipt
