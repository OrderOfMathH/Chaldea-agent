"""Calculator -> Automata handoff, with fresh-observation preflight.

No Atlas IDs are translated into BBC codes. This module prepares semantic
requests only; the real general battle adapter has not passed acceptance.
"""
from copy import deepcopy
from itertools import permutations
import json
import os
import re
import tempfile
import time
import uuid
from pathlib import Path

from turn_plan import validate, missing_fields, preview_turn, review_plan
from script_input import digest


def build_request(plan, scope=None):
    validate(plan)
    from quest_reentry import contract as reentry_contract
    bound_scope=deepcopy(scope)
    if bound_scope is not None and not isinstance(bound_scope,dict):raise ValueError('本次交接范围必须为对象')
    if bound_scope is not None:bound_scope.setdefault('plan_sha256',digest(plan))
    semantic_review=review_plan(plan,allowed_scope=bound_scope)
    request=dict(schema_version='automata-handoff-1', request_id=uuid.uuid4().hex,
                plan_sha256=digest(plan), plan=deepcopy(plan),
                configuration_pending=missing_fields(plan),
                status='pending_runtime_validation', device_dispatch=False,
                adapter_status='general_battle_adapter_not_accepted',
                plan_review=semantic_review,requested_scope=bound_scope,
                quest_reentry=reentry_contract(plan),
                required_capabilities=['fresh_party_and_card_observation', 'skill_effect_ack',
                    'np_and_unique_card_dispatch', 'stop_and_journal'])
    turns=plan['turns'];recovery=plan.get('recovery') or {}
    if any(t['result_requirements'].get('require_break') or any(c.get('require_critical') for g in t['groups'] for c in g['attack_sequence']) for t in turns):
        request['required_capabilities'].append('critical_and_break_monitor')
    if recovery.get('failed_attempt')=='retry_groups_then_next_sl_skill':
        request['required_capabilities'].append('same_turn_restore')
    if 'retreat_and_restart_quest' in recovery.values():
        request['required_capabilities'].append('quest_retreat_and_reentry')
    if any(t['result_requirements'].get('require_settlement') for t in turns):
        request['required_capabilities'].append('battle_settlement_observation')
    if 'status_rules' in plan:
        from status_rules import extension_contract
        request['status_rules_contract']=extension_contract(plan)
        request['required_capabilities']+=['status_event_checks_v1','status_recovery_domains_v1']
        if (plan['status_rules'] or {}).get('schema_version') in ('automata-status-rules-2','automata-status-rules-3'):
            request['required_capabilities']+=['party_retirement_results_v2']
        if (plan['status_rules'] or {}).get('schema_version')=='automata-status-rules-3':
            request['required_capabilities']+=['enemy_action_results_v3','visual_appearance_checks_v3']
    if 'enemy_targets' in plan:
        from enemy_targets import extension_contract
        request['enemy_targets_contract']=extension_contract(plan)
        request['required_capabilities']+=['enemy_identity_and_scoped_targets_v1']
    return request


def offline_review(request, index=0):
    """Expose reusable source-derived contracts without granting dispatch."""
    from execution_contract import build_contract
    return build_contract(request, index)


def read_request(path):
    request = json.loads(Path(path).read_text(encoding='utf-8-sig'))
    if request.get('schema_version') != 'automata-handoff-1' or digest(request['plan']) != request.get('plan_sha256'):
        raise ValueError('执行请求版本或剧本哈希不匹配')
    validate(request['plan'])
    return request


def write_request(request, folder):
    if request.get('schema_version') != 'automata-handoff-1' or digest(request['plan']) != request.get('plan_sha256'):
        raise ValueError('请求版本或剧本快照不匹配')
    validate(request['plan'])
    folder = Path(folder); folder.mkdir(parents=True, exist_ok=True)
    # The target name is locally generated, never supplied by script text.
    path = folder / (uuid.uuid4().hex+'.json')
    descriptor, staging = tempfile.mkstemp(prefix='pending-', suffix='.tmp', dir=str(folder))
    try:
        with os.fdopen(descriptor, 'w', encoding='utf-8') as stream:
            json.dump(request, stream, ensure_ascii=False, indent=2)
            stream.flush(); os.fsync(stream.fileno())
        os.replace(staging, str(path))
    finally:
        if os.path.exists(staging):
            os.unlink(staging)
    return path


def preflight(request, observation, index=0, now=None, max_age=5):
    """Map only current evidence to one turn, never click or advance a retry."""
    if request.get('schema_version') != 'automata-handoff-1' or digest(request['plan']) != request.get('plan_sha256'):
        raise ValueError('请求内容发生变化，请重新交接')
    plan = request['plan']; validate(plan)
    if type(index) is not int or not 0 <= index < len(plan['turns']):
        raise ValueError('回合索引越界')
    result = dict(status='pause', device_dispatch=False, request_id=request['request_id'],
                  turn=index+1, blockers=[], match=None, steps=[])
    blockers = result['blockers']
    from plan_semantics import unsupported
    result['diagnostics']=unsupported(plan,index)
    scope=request.get('requested_scope')
    if scope is not None:
        checked=review_plan(plan,allowed_scope=scope)
        errors=[d for d in checked['diagnostics'] if d['layer']=='scope']
        result['diagnostics'].extend(errors)
        if errors:blockers.extend(d['message'] for d in errors)
        elif not scope['first_turn']<=index+1<=scope['last_turn']:
            blockers.append('当前回合不在本次交接范围内')
    declared=plan.get('execution_scope') or {}
    if declared and (type(declared.get('first_turn')) is not int or type(declared.get('last_turn')) is not int or
                     not declared['first_turn']<=index+1<=declared['last_turn']):
        blockers.append('当前回合不在计划绑定范围内')
    # Recompute; never trust a caller-supplied empty pending list.
    blockers.extend(p for p in missing_fields(plan) if not re.match(r'T\d+：', p) or p.startswith('T%d：' % (index+1)))
    if not isinstance(observation, dict):
        blockers.append('等待当前回合实时观测'); return result
    if observation.get('source') not in ('verified_adapter', 'manual_annotation'):
        blockers.append('观测来源尚未核对')
    stamp = observation.get('captured_at_unix')
    now = time.time() if now is None else now
    if type(stamp) not in (int, float) or not 0 <= now - stamp <= max_age:
        blockers.append('观测时间缺失、过期或在未来')
    if observation.get('plan_sha256') != request['plan_sha256']:
        blockers.append('观测没有绑定这份剧本版本')
    turn = plan['turns'][index]
    if (observation.get('wave'), observation.get('turn')) != (turn['wave'], turn.get('battle_turn',turn['turn'])):
        blockers.append('实时 Wave/回合与剧本不一致')
    if observation.get('scene') != 'battle_attack_marker':
        blockers.append('当前不是已核对的技能页')
    front = observation.get('front')
    ids = {m['party_member_id'] for m in plan['party']}
    if (not isinstance(front, dict) or not 1<=len(front)<=3 or any(k not in ids for k in front) or
            any(type(v) is not int or not 1<=v<=3 for v in front.values()) or
            len(set(front.values()))!=len(front)):
        blockers.append('需要已确认前排身份与不同的实际站位')
    if blockers:
        return result
    try:
        match = preview_turn(plan, observation, index)
    except (ValueError, KeyError, TypeError) as exc:
        blockers.append('五卡观测无效：'+str(exc)); return result
    result['match'] = match
    if match['status'] == 'missing':
        from quest_reentry import contract as reentry_contract
        result['quest_reentry'] = reentry_contract(plan)
        result['status'] = 'retreat_required_not_dispatched'; return result
    if match['status'] != 'available':
        blockers.append('配卡要求未配置或仍有未知'); return result
    group = next(g for g in turn['groups'] if g['group_id'] == match['selected'])
    seq = group['attack_sequence']
    normal = [c for c in seq if c['card_kind'] == 'normal']
    slots = next(([c['slot'] for c in chosen] for chosen in permutations(observation['cards'], len(normal))
                  if all(c.get('owner') == s['owner_ref'] and c.get('color') == s['color']
                         for c, s in zip(chosen, normal))), None)
    if slots is None:
        blockers.append('完整攻击序列需要的实体卡未全部确认；配卡门槛不能代替完整出卡'); return result
    for card in seq:
        if card['owner_ref'] not in front:
            blockers.append('出卡身份不在当前前排：'+card['owner_ref'])
        if card['card_kind'] == 'np' and observation.get('np_available', {}).get(card['owner_ref']) is not True:
            blockers.append('宝具可用性未确认：'+card['owner_ref'])
    # The adapter must execute/acknowledge each semantic step. No BBC numeric
    # skill encoding or fresh position after a swap is invented here.
    for action in turn['regular_actions']:
        step = deepcopy(action)
        if action['kind'] == 'swap':
            blockers.append('换人后的身份/卡位需要单独观测核验')
        else:
            actor, target = action['actor_ref'], action.get('target_ref')
            if actor == 'master':
                blockers.append('御主礼装到 BBC 的映射尚未验收')
            elif actor not in front:
                blockers.append('技能使用者不在已确认前排：'+actor)
            else:
                step['observed_front_slot'] = front[actor]
            if target in ids:
                if target not in front:
                    blockers.append('技能目标不在已确认前排：'+target)
                else:
                    step['observed_target_slot'] = front[target]
            if target in ('enemy1', 'enemy2', 'enemy3') and observation.get('enemy_targets', {}).get(target) is not True:
                blockers.append('敌方技能目标未确认：'+target)
        step['requires_effect_ack'] = True
        result['steps'].append(step)
    if blockers:
        result['steps'] = []; return result
    assigned = iter(slots)
    attack = []
    for card in seq:
        attack.append(dict(card, observed_card_slot=next(assigned)) if card['card_kind'] == 'normal'
                      else dict(card, observed_np_slot=front[card['owner_ref']]))
    result.update(status='ready_for_adapter_validation', selected_group_id=group['group_id'],
                  attack=attack, sl_actions=deepcopy(turn['sl_actions']),
                  result_requirements=deepcopy(turn['result_requirements']),
                  reobserve_after_regular_actions=bool(result['steps']),
                  adapter_status='general_battle_adapter_not_accepted')
    return result
