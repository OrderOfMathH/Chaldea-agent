"""01 native leaves over 06's existing journal/cursor. No device construction.

The shipped Bridge still rejects live observations. This module does not lift
that gate; a future bridge-owned validator and an existing owner are required.
No Battle.useSkill/touchCards/chooseAssist or scheduled-task RPC is called.
"""
from copy import deepcopy
import math

from step_preflight import check_step
from execution_pages import (build_card_snapshot, require_card_snapshot, planning_state,
                             current_cards, np_ready, skill_effect)

BIND = ('session_id', 'plan_sha256', 'quest_attempt_id', 'wave', 'turn',
        'party_generation', 'card_generation')
RELEASE = 'automata-native-1'


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def finite(x):
    return type(x) in (float, int) and math.isfinite(x)


def cards_and_np(obs, members=None):
    """Observed entities, never predicted slots/charge. Extra evidence for 01."""
    cards = obs.get('cards')
    require(isinstance(cards, list) and len(cards) == 5, 'five_cards_required')
    require(all(isinstance(c, dict) for c in cards), 'invalid_card')
    require(sorted(c.get('slot', -1) for c in cards) == [1, 2, 3, 4, 5], 'card_slots_not_unique')
    entities = [c.get('entity_id') for c in cards]
    require(all(isinstance(e, str) and e for e in entities) and len(set(entities)) == 5,
            'physical_card_entities_not_unique')
    for c in cards:
        require(c.get('owner') in obs.get('front', {}) and c.get('color') in ('Q', 'A', 'B')
                and type(c.get('selectable')) is bool, 'card_identity_or_availability_unknown')
    for member in (obs.get('front', {}) if members is None else members):
        require(finite(obs.get('np', {}).get(member)) and 0 <= obs['np'][member] <= 500,
                'observed_np_unknown')
    require(obs.get('card_evidence_frame') == obs.get('frame_id') and
            obs.get('np_evidence_frame') == obs.get('frame_id'), 'post_skill_cards_np_not_reobserved')


def route_for(action, profile):
    """Bound action routes; unknown confirmation waits for the post-tap page."""
    kind = action['kind']
    if kind in ('skill', 'sl_skill'):
        a = action['semantic']
        confirmation=None if profile is None else profile.get('skill_confirmation')
        require(confirmation is None or type(confirmation) is bool, 'skill_confirmation_unknown')
        option=a.get('editor_special_option')
        require(not option or option=='不付与即死', 'special_option_adapter_missing')
        require(a.get('target_ref') not in ('enemy1', 'enemy2', 'enemy3'), 'enemy_target_adapter_missing')
        route = ['master_menu'] if a['actor_ref'] == 'master' else []
        route += ['skill']
        if confirmation is None:
            route.append('skill_post_tap')
        elif confirmation:
            route.append('skill_confirm')
        if a.get('target_ref'):
            route.append('target')
        if option:route.append('special_option')
        if action.get('source_action_id')=='basic-skill-07' and a['actor_ref']=='master' and a['skill']==1:
            route+=['master_menu','master_menu_close']
        return route
    if kind == 'swap':
        return ['master_menu', 'swap_skill', 'swap_out', 'swap_in', 'swap_confirm']
    if kind == 'attack':
        require(len(action['semantic']) == 3 and len(action['slots']) == 3, 'three_card_order_required')
        return ['attack_open', 'card_1', 'card_2', 'card_3']
    if kind in ('inspect_cards','back_from_cards'):
        return [kind]
    raise ValueError('native_route_not_supported:' + kind)


def observed_skill_route(operation, scene):
    """Resolve only the next non-input node; callers still verify page/effect."""
    route=list(operation['native_route']);steps=operation.get('native_steps') or []
    if 'skill_post_tap' not in route:return route
    index=route.index('skill_post_tap')
    require(len(steps)==index and steps and steps[-1]['role']=='skill' and
        steps[-1]['status']=='returned','original_skill_return_required')
    suffix=route[index+1:]
    if scene=='skill_confirmation':return route[:index]+['skill_confirm']+suffix
    if (suffix and SCENES[suffix[0]]==scene) or (not suffix and scene=='battle_attack_marker'):
        return route[:index]+suffix
    raise ValueError('skill_post_tap_page_unknown')


def binding_for(op, role, frame):
    a = op['action']; s = a.get('semantic', {})
    if role in ('inspect_cards','back_from_cards'):
        return dict(purpose='card_gate')
    if role in ('master_menu', 'master_menu_close', 'swap_skill'):
        return dict(mystic_code=frame['mystic_code'], skill=3 if role == 'swap_skill' else None)
    if role in ('skill', 'skill_confirm'):
        return dict(actor=s['actor_ref'], skill=s['skill'], slot=s.get('observed_front_slot'))
    if role == 'target':
        return dict(member=s['target_ref'], slot=s.get('observed_target_slot'))
    if role == 'special_option':
        option=s.get('editor_special_option')
        proof=frame.get('special_options',{}).get(a['source_action_id'],{})
        require(proof.get('option')==option=='不付与即死' and proof.get('selectable') is True and
                proof.get('frame_id')==frame['frame_id'] and proof.get('evidence_id'), 'special_option_not_observed_available')
        return dict(actor=s['actor_ref'],skill=s['skill'],option=option)
    if role in ('swap_out', 'swap_in'):
        side = 'out' if role == 'swap_out' else 'in'
        return dict(member=s[side + '_ref'], slot=s['observed_' + side + '_slot'])
    if role == 'swap_confirm':
        require(frame.get('selected_members') == [s['out_ref'], s['in_ref']], 'swap_selection_mismatch')
        return dict(members=[s['out_ref'], s['in_ref']])
    if role == 'attack_open':
        return dict(group_id=a['group_id'])
    if role.startswith('card_'):
        index = int(role[-1])-1
        chosen = a['semantic'][index]; slot = a['slots'][index]
        if chosen['card_kind'] == 'np':
            require(frame.get('scene') == 'battle_cards', 'current_card_page_required')
            np_ready(frame, chosen['owner_ref'])
            np = frame.get('np_cards', {}).get(chosen['owner_ref'])
            require(isinstance(np, dict) and np.get('owner')==chosen['owner_ref'] and np.get('selectable') is True and
                    np.get('frame_id') == frame['frame_id'], 'np_not_observed_available')
            from execution_attack_continue import card_bindings
            previous = [x['entity_id'] for x in card_bindings(op)]
            require(np.get('entity_id') and np['entity_id'] not in previous and
                    frame.get('selected_entities') == previous and
                    np.get('slot') == slot == frame['front'].get(chosen['owner_ref']) and
                    frame['np'][chosen['owner_ref']] >= 100, 'np_identity_selection_or_charge_unverified')
            return dict(kind='np', owner=chosen['owner_ref'], entity_id=np['entity_id'], slot=np['slot'])
        current_cards(frame, op.get('card_snapshot'))
        card = next((c for c in frame['cards'] if c['slot'] == slot), {})
        require(card.get('owner') == chosen['owner_ref'] and card.get('color') == chosen['color']
                and card.get('selectable') is True, 'selected_card_identity_changed')
        require(not op.get('attack_entities') or op['attack_entities'].get(str(slot)) == card.get('entity_id'),
                'physical_card_changed_since_attack_preflight')
        from execution_attack_continue import card_bindings
        previous = [x['entity_id'] for x in card_bindings(op)]
        require(card['entity_id'] not in previous and frame.get('selected_entities') == previous,
                'card_reused_or_selection_unknown')
        return dict(kind='normal', owner=card['owner'], color=card['color'], slot=slot,
                    entity_id=card['entity_id'])
    raise ValueError('unsupported_role')


SCENES = dict(master_menu='battle_attack_marker', skill='battle_attack_marker',
              skill_confirm='skill_confirmation', target='target_selection',
              swap_skill='master_menu', swap_out='swap_selection', swap_in='swap_selection',
              swap_confirm='swap_selection', attack_open='battle_attack_marker',
              card_1='battle_cards', card_2='battle_cards', card_3='battle_cards')
SCENES.update(inspect_cards='battle_attack_marker',back_from_cards='battle_cards')
SCENES['special_option']='special_option_selection'
SCENES['master_menu_close']='master_menu'


def control_point(frame, role, binding):
    candidates = [c for c in frame.get('controls', []) if c.get('role') == role and c.get('binding') == binding]
    require(len(candidates) == 1, 'control_missing_or_ambiguous:' + role)
    c = candidates[0]
    require(c.get('frame_id') == frame['frame_id'] and c.get('evidence_id') and
            c.get('enabled') is True, 'control_unverified')
    rect = c.get('rect'); size = frame.get('resolution')
    require(isinstance(size, list) and len(size) == 2 and all(type(v) is int and v > 0 for v in size),
            'native_resolution_unknown')
    require(isinstance(rect, list) and len(rect) == 4 and all(finite(v) for v in rect), 'control_rect_invalid')
    l, t, r, b = rect
    require(0 <= l < r < size[0] and 0 <= t < b < size[1], 'control_outside_native_screen')
    return [(l+r)/2, (t+b)/2]


class OwnedBBCTransport:
    """Use the already owned BBC MuMu raw handle; never connect/lock/retry here.

    raw.touch(xy, duration=.05) / release are the same inspected native leaves
    as bbc_skill.BBCSingleSkillAdapter. Existing host supplies owner_check and
    cancel; no controller, lock file, coordinate table or thread is created.
    """
    def __init__(self, raw, owner_check, cancel, resolution, acceptance_id=None, synthetic=False):
        self.raw, self.owner_check, self.cancel = raw, owner_check, cancel
        self.resolution = list(resolution)
        self.live = not synthetic
        self.acceptance_id = acceptance_id

    def touch_once(self, point, frame, before_dispatch):
        require(self.owner_check() is True and not self.cancel.is_set(), 'owner_lost_or_stopped')
        require(frame['resolution'] == self.resolution, 'native_geometry_changed')
        if self.live:
            require(isinstance(self.acceptance_id, str) and self.acceptance_id, 'native_acceptance_missing')
        require(self.owner_check() is True and not self.cancel.is_set(), 'owner_lost_at_native_boundary')
        before_dispatch()  # last guard/timestamp, immediately before the native call
        try:
            value = self.raw.touch(point, duration=.05)
        finally:
            self.raw.release()  # release only, never a second touch-down
        return dict(kind='native_call_returned', value=repr(value)[:500], effect_confirmed=False)


class NativeStepRunner:
    """Worker extension of Bridge operations, not another battle state machine.

    advance performs at most ONE primitive. Next invocation needs a fresh
    acknowledgement of that primitive. Cursor remains owned by confirm_effect.
    """
    def __init__(self, bridge, transport, clock_domain='bridge-wall-v1'):
        self.bridge, self.transport, self.clock_domain = bridge, transport, clock_domain

    def prepare_v2_intent(self, runtime, operation_id):
        from execution_native_v2 import prepare_intent
        return prepare_intent(self, runtime, operation_id)

    def advance_v2(self, runtime, frame):
        from execution_native_v2 import advance
        return advance(self, runtime, frame)

    def record_v2_snapshot(self, runtime, frame):
        from execution_native_v2 import record_snapshot
        return record_snapshot(self, runtime, frame)

    def check_v2_effect(self, runtime, operation_id, frame):
        from execution_native_v2 import check_effect
        return check_effect(self, runtime, operation_id, frame)

    def record_card_snapshot(self, frame):
        """Local verified-producer entry, not an MCP/model input or new observer."""
        b=self.bridge
        with b.store.owner(), b.store.transaction() as db:
            s=b.store.state(db);b._check_plan(s);b._sync_stop(db,s)
            require(not s['pending_operation'] and s['phase'] not in ('stopped','paused','uncertain','succeeded'),
                    'card_snapshot_pending_or_terminal')
            require(frame.get('clock_domain') == self.clock_domain, 'card_snapshot_clock_domain_changed')
            if self.transport.live:
                validator=getattr(b,'validate_native_card_snapshot',None)
                require(callable(validator), 'bridge_live_card_snapshot_adapter_missing')
                verification_id=validator(deepcopy(s),deepcopy(frame))
                require(isinstance(verification_id,str) and verification_id, 'card_snapshot_not_verified')
            else:
                require(s['mode']=='offline_fake_only' and frame.get('source')=='synthetic_test_double',
                        'explicit_synthetic_card_snapshot_required')
                verification_id='SYNTHETIC:'+str(frame.get('frame_id'))
            try:
                snapshot=build_card_snapshot(frame,s,b.clock(),verification_id,
                    entity_source='06_verified' if self.transport.live else '01_local')
            except ValueError as exc:
                # A new unknown card page supersedes the old useful hand.
                # Commit invalidation before surfacing the error to the caller.
                s['card_snapshot']=None;s['state_version']+=1
                b.store.save(db,s);b.store.event(db,'card_snapshot_invalidated',reason=str(exc))
                rejected=str(exc)
            else:
                rejected=None
            if rejected is None:
                s['card_snapshot']=snapshot;s['state_version']+=1
                b.store.save(db,s);b.store.event(db,'card_snapshot_recorded',frame_id=snapshot['frame_id'],
                    snapshot_sha256=snapshot['sha256'],expires_at=snapshot['expires_at'])
        require(rejected is None, rejected)
        return deepcopy(snapshot)

    def refresh_retry_groups(self):
        """Rebind the ORIGINAL RetryCursor after a newly confirmed SL skill.

        Persist a revision so a crash between effect commit and this hook cannot
        dispatch the old group set. This is not a replacement retry scheduler.
        """
        b=self.bridge
        with b.store.transaction() as db:
            s=b.store.state(db);b._sync_stop(db,s)
            retry=s.get('retry')
            if (not retry or retry['phase']!='attack' or retry['sl_count']==s.get('retry_groups_revision',0)
                    or s['phase'] in ('stopped','paused','uncertain','succeeded')):
                return
            require(not s['pending_operation'], 'retry_groups_refresh_required_before_decision')
            try:
                candidate=planning_state(s,b.clock(),self.clock_domain)
            except ValueError:
                return  # effect can commit; group refresh awaits a NEW card page
            match=b._match(candidate)
            if match['status']=='unknown' or any(g['status']=='unknown' for g in match['groups']):
                s.update(phase='paused',reason='post_sl_groups_unknown')
            elif match['status']=='missing':
                s.update(phase='reentry_required',reason='post_sl_cards_missing')
            else:
                retry['groups']=[g['group_id'] for g in match['groups'] if g['status']=='available']
                retry['group_index']=0
            s['retry_groups_revision']=retry['sl_count'];s['state_version']+=1
            b.store.save(db,s);b.store.event(db,'post_sl_groups_reobserved',groups=retry['groups'],revision=retry['sl_count'])

    def preview_next_step(self):
        self.refresh_retry_groups()
        b=self.bridge
        with b.store.transaction() as db:
            s=b.store.state(db);b._check_plan(s);b._sync_stop(db,s)
            if s['phase'] in ('stopped','paused','uncertain','succeeded','reentry_required'):
                return b._preview(s)
            # Restore is separately guarded; a post-attack card page is not
            # available while the app is closed. Do not block that operation.
            if (s.get('retry') or {}).get('phase') == 'restore':
                return b._preview(s)
            try:
                return b._preview(planning_state(s,b.clock(),self.clock_domain))
            except ValueError as exc:
                result=b._preview(s);result.update(allowed_actions=[],blockers=[str(exc)])
                return result

    def _frame(self, s, op, f):
        if self.transport.live:
            # Real monotonic v2 must be reviewed BEFORE any legacy Unix-second
            # comparison. Never divide captured_ms or relabel it captured_at.
            validator=getattr(self.bridge,'validate_native_observation',None)
            require(callable(validator), 'bridge_live_observation_adapter_missing')
            require(validator(deepcopy(s),deepcopy(op),deepcopy(f)) is True, 'live_observation_unverified')
            raise ValueError('native_v2_runner_journal_adapter_pending')
        require(isinstance(f, dict) and f.get('schema_version') == RELEASE and
                f.get('clock_domain') == self.clock_domain, 'native_frame_clock_or_schema')
        require(f.get('resolution') == self.transport.resolution, 'native_geometry_changed')
        require(f.get('operation_id') == op['operation_id'] and all(f.get(k) == op['context'][k] for k in BIND),
                'native_frame_context_changed')
        require(f.get('state_version') == s['state_version'] and f.get('phase') == s['phase'] and
                f.get('battle_context') == dict(wave=s['wave'],turn=s['turn']), 'native_state_or_observed_turn_changed')
        require(isinstance(f.get('frame_id'), str) and f['frame_id'] and
                finite(f.get('captured_at')) and 0 <= self.bridge.clock()-f['captured_at'] <= 1.5,
                'native_frame_expired_or_future')
        require(f['captured_at'] >= op['created_at'], 'native_frame_predates_intent')
        require(f.get('source') == 'synthetic_test_double' and s.get('mode') == 'offline_fake_only',
                'test_transport_requires_explicit_synthetic_session')
        steps = op.get('native_steps', [])
        if steps:
            last = steps[-1]
            require(last['status'] == 'returned', 'uncertain_native_step_never_repeated')
            require(f['frame_id'] not in [x['frame_id'] for x in steps] and
                    f['captured_at'] > last['returned_at'], 'fresh_native_step_effect_required')
            ack = f.get('previous_step_effect', {})
            require(isinstance(ack,dict) and ack.get('step_id') == last['step_id'] and ack.get('confirmed') is True and
                    ack.get('frame_id') == f['frame_id'] and ack.get('evidence_id'), 'native_step_effect_unknown')

    def advance(self, frame):
        b = self.bridge
        with b.store.owner():
            self.refresh_retry_groups()
            with b.store.transaction() as db:
                s = b.store.state(db); b._check_plan(s); b._sync_stop(db, s)
                require(s['phase'] not in ('stopped', 'paused', 'uncertain', 'succeeded'), 'session_not_actionable')
                op = b.store.operation(db, operation_id=s['pending_operation'])
                require(op is not None and op['status'] in ('intent', 'dispatched'), 'no_dispatchable_intent')
                self._frame(s, op, frame)
                if not op.get('native_steps'):
                    require(b.clock() <= op['deadline'], 'decision_expired')
                    candidate = deepcopy(s); candidate['pending_operation'] = None
                    # Snapshot evidence keeps its own original frame. The
                    # transient planning view is never stored as observation.
                    candidate['observation']=deepcopy(frame)
                    candidate=planning_state(candidate,b.clock(),self.clock_domain)
                    expected, match = b._next(candidate)
                    require(expected == op['action'], 'pre_dispatch_action_changed')
                    if expected['kind'] in ('skill', 'sl_skill', 'swap'):
                        checked = check_step(s['handoff']['plan'], expected['semantic'], frame)
                        require(not checked['blockers'] and checked['action'] == expected['semantic'],
                                'fresh_step_preflight_failed:' + ','.join(checked['blockers']))
                    require(frame.get('field_evidence',{}).get('party_slots') == frame['frame_id'],
                            'current_identity_evidence_required')
                    if expected['kind'] in ('skill','sl_skill','swap') and expected['semantic'].get('actor_ref') != 'master':
                        require(frame.get('field_evidence',{}).get('skills') == frame['frame_id'],
                                'current_skill_evidence_required')
                    op['card_snapshot']=deepcopy(s['card_snapshot'])
                    op['pre_observation']=deepcopy(frame)
                    op['native_route'] = route_for(op['action'], frame.get('input_profile', {}))
                    op['native_steps'] = []
                    op['native_deadline'] = b.clock()+30
                    if s['retry'] is None and expected['kind'] in ('attack', 'sl_skill'):
                        s['retry'] = deepcopy(b._retry(s, match).__dict__)
                    if expected['kind'] == 'attack':
                        op['attack_entities'] = {str(c['slot']):c['entity_id'] for c in s['card_snapshot']['cards']}
                        s['restore_checkpoint'] = {k: deepcopy(s['observation'].get(k)) for k in
                            ('party_slots', 'hp', 'np', 'skill_available', 'cooldowns', 'enemy')}
                        op['recovery_observation'] = deepcopy(frame)
                require(b.clock() < op['native_deadline'], 'native_operation_deadline')
                if op['native_route'][len(op['native_steps'])]=='skill_post_tap':
                    op['native_route']=observed_skill_route(op,frame.get('scene'))
                    if len(op['native_steps'])==len(op['native_route']):
                        skill_effect(op['action'],op['pre_observation'],frame)
                        op['status']='returned';b.store.save_operation(db,op)
                        b.store.event(db,'native_skill_route_observed',operation_id=op['operation_id'],
                            frame_id=frame['frame_id'],route=op['native_route'])
                        return deepcopy(op)
                role = op['native_route'][len(op['native_steps'])]
                expected_scene = 'master_menu' if role == 'skill' and op['action']['semantic']['actor_ref'] == 'master' else SCENES[role]
                require(frame.get('scene') == expected_scene, 'unexpected_native_scene:' + role)
                if role == 'skill' and op['action']['semantic'].get('actor_ref') == 'master':
                    checked = check_step(s['handoff']['plan'], op['action']['semantic'], frame, master_skill=True)
                    require(not checked['blockers'] and checked['action'] == op['action']['semantic'],
                            'master_skill_preflight_failed:' + ','.join(checked['blockers']))
                    require(frame.get('field_evidence',{}).get('skills') == frame['frame_id'],
                            'current_skill_evidence_required')
                binding = binding_for(op, role, frame)
                point = control_point(frame, role, binding)
                if s.get('plan_consumer') == '01-general-1' and role == 'card_1':
                    # Optional, separately visible pre-attack recovery evidence.
                    # Never demand invisible NP on skill pages or invent it.
                    fields = ('party_slots','cards','skills','enemy','hp_np')
                    keys = ('party_slots','hp','np','skill_available','cooldowns','enemy')
                    if (all(frame.get('field_evidence',{}).get(k)==frame['frame_id'] for k in fields)
                            and all(isinstance(frame.get(k),dict) for k in keys)
                            and all(finite(frame['np'].get(m)) and finite(frame['hp'].get(m)) for m in frame['front'])):
                        s['restore_checkpoint'] = {k:deepcopy(frame[k]) for k in keys}
                step = dict(step_id=op['operation_id']+':'+str(len(op['native_steps'])), role=role,
                            frame_id=frame['frame_id'], binding=binding, point=point,
                            status='uncertain', intent_at=b.clock(), dispatched_at=None)
                op['native_steps'].append(step)
                op.update(status='dispatched', executor=RELEASE)
                s['state_version'] += 1
                b.store.save_operation(db, op); b.store.save(db, s)
                b.store.event(db, 'native_intent_durable', operation_id=op['operation_id'], step=step)
            try:
                def guard():
                    require(not b.store.stop_file.exists(), 'stop_at_native_boundary')
                    require(0 <= b.clock()-frame['captured_at'] <= 1.5 and b.clock() < op['native_deadline'],
                            'native_frame_expired_during_storage')
                    step['dispatched_at']=b.clock()
                    if op.get('dispatched_at') is None:op['dispatched_at']=step['dispatched_at']
                receipt = self.transport.touch_once(point, frame, guard)
                with b.store.transaction() as db:
                    current = b.store.state(db); b._sync_stop(db, current)
                    step.update(status='returned', returned_at=b.clock(), native_return=receipt)
                    complete = len(op['native_steps']) == len(op['native_route'])
                    op.update(status='returned' if complete else 'dispatched', native_return=receipt)
                    b.store.save_operation(db, op)
                    # Store.event has a legacy fixed device_dispatch=false. Preserve
                    # truth separately until 06 upgrades that metadata for live mode.
                    b.store.event(db, 'native_returned_effect_unverified', operation_id=op['operation_id'],
                                  step_id=step['step_id'], actual_device_input=self.transport.live)
                    current['game_actions' if self.transport.live else 'fake_dispatches'] += 1
                    b.store.save(db, current)
                return deepcopy(op)
            except Exception as exc:
                with b.store.transaction() as db:
                    current = b.store.state(db); b._sync_stop(db, current)
                    if step.get('dispatched_at') is not None:
                        current['game_actions' if self.transport.live else 'fake_dispatches'] += 1
                    b._uncertain(db, current, op, 'native_uncertain_no_resend:' + str(exc))
                return deepcopy(op)

    def confirm_effect(self, operation_id, effect, reconciliation=False):
        b = self.bridge
        with b.store.owner():
            op = b.get_operation(operation_id)
            require(op.get('native_steps') and len(op['native_steps']) == len(op['native_route']),
                    'native_route_not_completed')
            obs = effect.get('observation', {})
            last = op['native_steps'][-1]
            require(finite(obs.get('captured_at')) and obs['captured_at'] > last.get('returned_at',last['dispatched_at']),
                    'effect_predates_last_native_input')
            a = op['action']
            if a['kind'] in ('skill','sl_skill','swap'):
                skill_effect(a,op['pre_observation'],obs)
            result=b.confirm_effect(operation_id, effect, reconciliation=reconciliation)
            self.refresh_retry_groups()
            return result
