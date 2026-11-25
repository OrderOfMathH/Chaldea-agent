"""Offline action contracts and passive battle-flow validation.

Battle flow is adapted from Mash@9813cd7 runner/state.rs (MIT; copyright
2026 ZaiZheTingDun). License: third_party/Mash-LICENSE.txt.
MaaFgo Executor/formation session are behavioral references, not imported.
This module has no dispatch function and cannot acknowledge game effects.
"""
from copy import deepcopy

from script_input import digest
from turn_plan import validate, missing_fields, review_plan


class BattleFlow:
    """Passive trace checker, not an executable battle controller.

    Compared with Mash: timeout is terminal uncertainty, not permission to tap
    again. A Battle screen alone cannot bypass the post-attack HUD gate.
    """
    TRANSITIONS = {
        ('pre_battle', 'battle_actionable'): 'battle_ready',
        ('battle_ready', 'attack_submitted'): 'awaiting_attack_screen',
        ('awaiting_attack_screen', 'attack_screen'): 'attack_screen',
        ('attack_screen', 'attack_screen'): 'attack_screen',
        ('attack_screen', 'cards_submitted'): 'awaiting_attack_resolution',
        ('awaiting_attack_resolution', 'post_attack_hud_pending'): 'awaiting_post_attack_hud',
        ('awaiting_post_attack_hud', 'post_attack_hud_pending'): 'awaiting_post_attack_hud',
        ('awaiting_post_attack_hud', 'post_attack_hud_resolved'): 'battle_ready',
    }

    def __init__(self):
        self.state = 'pre_battle'

    def transition(self, event):
        before = self.state
        target = self.TRANSITIONS.get((before, event))
        if event == 'stop':
            target = 'stopped'
        elif event == 'timeout' and before not in ('stopped', 'uncertain'):
            target = 'uncertain'
        if target is not None:
            self.state = target
        return dict(previous=before, event=event, state=self.state,
                    accepted=target is not None, device_dispatch=False)


def build_contract(request, index=0):
    """Keep exact player semantics and expose missing runtime evidence.

    Predicted slots are for first-turn preview only. Swaps change the predicted
    identity map, never the observed map. Every action needs new effect evidence.
    """
    if (request.get('schema_version') != 'automata-handoff-1' or
            digest(request['plan']) != request.get('plan_sha256')):
        raise ValueError('交接快照或哈希不匹配')
    from quest_reentry import contract as reentry_contract
    plan = request['plan']
    validate(plan)
    if type(index) is not int or not 0 <= index < len(plan['turns']):
        raise ValueError('回合索引越界')
    turn = plan['turns'][index]
    slots = {p['party_member_id']: p.get('initial_slot') if index == 0 else None
             for p in plan['party']}
    pending = missing_fields(plan)
    steps = []
    generation = 0
    for position, action in enumerate(turn['regular_actions'] or []):
        step = dict(position=position+1, action=deepcopy(action),
                    identity_generation=generation, source_index=action.get('source_index'),
                    dispatch_supported=False,
                    before=['fresh_frame', 'same_request_and_attempt', 'confirmed_party',
                            'single_device_owner', 'stop_not_requested'],
                    after=['fresh_frame', 'explicit_effect_evidence'],
                    receipt_is_effect_ack=False)
        if action['kind'] == 'swap':
            out, inc = action['out_ref'], action['in_ref']
            front, back = slots.get(out), slots.get(inc)
            step.update(predicted_out_slot=front, predicted_in_slot=back,
                        phases=['master_menu', 'order_change_skill', 'wait_swap_dialog',
                                'select_out_identity', 'select_in_identity', 'confirm_once',
                                'observe_new_party_and_cards'])
            step['before'].append('verified_order_change_mystic_code')
            if front in (1, 2, 3) and back in (4, 5, 6):
                slots[out], slots[inc] = back, front
            else:
                slots = {key: None for key in slots}
                step['before'].append('swap_positions_unresolved')
            generation += 1
            step['after'].extend(['invalidate_old_identity_and_card_frames',
                                  'verify_out_and_in_identities'])
            step['next_identity_generation'] = generation
        else:
            if action['kind']!='skill':
                step.update(dispatch_supported=False,phases=['unsupported_draft_do_not_dispatch'])
                steps.append(step);continue
            actor, target = action['actor_ref'], action.get('target_ref')
            step.update(predicted_actor_slot=slots.get(actor), target_ref=target,
                        predicted_target_slot=slots.get(target),
                        skill_number_1_based=action['skill'],
                        maa_skill_index_0_based=action['skill']-1,
                        phases=(['master_menu'] if actor == 'master' else []) +
                               ['skill', 'resolve_target_or_special_dialog', 'observe_effect'])
            step['before'].extend(['confirmed_skill_version_and_availability',
                                   'confirmed_target_semantics'])
            if target in ('enemy1', 'enemy2', 'enemy3'):
                step['before'].append('confirmed_enemy_target')
            if action.get('source_target_status'):
                step['source_target_status'] = action['source_target_status']
        steps.append(step)
    groups = []
    for group in turn['groups']:
        groups.append(dict(group_id=group['group_id'], gate_order=group['gate_order'],
            required_counts=deepcopy(group['required_counts']),
            attack_sequence=deepcopy(group['attack_sequence']),
            before=['reobserve_after_regular_actions', 'exact_three_player_choices',
                    'unique_physical_normal_cards', 'confirmed_np_availability',
                    'all_critical_requirements_explicit'],
            submission='third_card_may_start_attack_no_extra_attack_click',
            unavailable_np='pause_do_not_substitute', missing_cards='use_existing_player_rules'))
    result=dict(schema_version='automata-offline-contract-1',
        request_id=request['request_id'], plan_sha256=request['plan_sha256'], turn_index=index,
        device_dispatch=False, status='offline_review_only',
        initial_gate='player_card_requirements_before_regular_skills',
        predicted_slots_are_observations=False, ordered_steps=steps,
        predicted_final_slots=slots, attack_groups=groups,
        imported_attack_candidates=deepcopy(turn.get('imported_attack_sequence')),
        sl_actions=deepcopy(turn.get('sl_actions')),
        result_requirements=deepcopy(turn['result_requirements']),
        plan_review=review_plan(plan,allowed_scope=request.get('requested_scope')),
        pending=pending,
        # Archived compatibility metadata, not a runtime dependency. The 21
        # commands were audited in research/reuse_20261020 (bbc_wire.COMMANDS).
        bridge=dict(command_count=21, reference_only=True, runtime_required=False,
                    per_skill_rpc=False, request_id_on_wire=False,
                    pause_resume_implemented=False, stop_receipt_is_game_close=False),
        quest_reentry=reentry_contract(plan),
        acceptance_pending=['independent_device_dispatch', 'actual_per_card_critical',
                            'confirmed_noncritical', 'immediate_close', 'same_turn_restore'])
    if 'status_rules' in plan:
        from status_rules import extension_contract
        result['status_rules_contract']=extension_contract(plan)
    if 'enemy_targets' in plan:
        from enemy_targets import extension_contract
        result['enemy_targets_contract']=extension_contract(plan)
    return result


def contract_text(contract):
    lines = ['离线执行核对（不会操作游戏）',
             '顺序：先核对玩家配卡，再逐项技能/换人；技能后重新观测出卡。',
             '预计站位只用于预览；每步回执与实际效果分开。']
    for step in contract['ordered_steps']:
        action = step['action']
        if action['kind'] == 'swap':
            label = '换人 %s → %s；旧身份/卡位失效，等待新观测' % (action['out_ref'], action['in_ref'])
        elif action['kind']=='skill':
            status = step.get('source_target_status', '')
            target = action.get('target_ref') or (
                '目标待确认' if status and '无需选人' not in status else '无指定目标')
            label = '%s 技能%d → %s' % (action['actor_ref'], action['skill'], target)
            if step.get('source_target_status'):
                label += ' [%s]' % step['source_target_status']
        else:label='未支持草稿动作 '+str(action['kind'])
        lines.append('%d. %s' % (step['position'], label))
    if not contract['ordered_steps']:
        lines.append('常规动作：空列表或待补，以原配置为准。')
    lines.append('玩家攻击组 %d 个；不补卡、不替换宝具、不生成SL。' % len(contract['attack_groups']))
    reentry=contract.get('quest_reentry')
    if reentry:
        config=reentry['settings']
        lines.append('缺卡重进：%s；同一关卡=%s；重进次数=%s，助战刷新次数=%s。'%(
            '已加入计划' if config['enabled'] else '未启用',config['quest_identity'] or '待确认',
            '不限' if config['max_reentries'] is None else config['max_reentries'],
            '不限' if config['max_support_refreshes'] is None else config['max_support_refreshes']))
        lines.append('起始助战快照：%s；不放宽条件，未知暂停。'%reentry['support_snapshot']['sha256'])
        lines.append('主动撤退/助战筛选/进本适配尚未验收；待确认：'+'；'.join(reentry['blockers']))
    lines.append('BBC 桥接只有整任务命令；逐技能RPC和通用执行仍未接通。')
    return '\n'.join(lines)
