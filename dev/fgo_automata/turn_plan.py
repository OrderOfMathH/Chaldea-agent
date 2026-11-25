"""Editable N-turn plans. Pure data, Python 3.6 compatible, no device dispatch."""
from collections import Counter
from copy import deepcopy
import json
import os
from pathlib import Path
import tempfile
import uuid

from card_rules import match_groups, RetryCursor

VERSION = 'automata-plan-1'


def new_turn(number):
    return dict(turn_id=uuid.uuid4().hex, turn=number, wave=1,
                regular_actions=[], groups=[], sl_actions=[],
                result_requirements={'require_break': None, 'break_target': None})


def new_plan(count=3):
    plan = dict(schema_version=VERSION, plan_id=uuid.uuid4().hex, revision=1,
                executable=False, title='新剧本', party=[
                    dict(party_member_id='member%d' % i, display_name='', initial_slot=i)
                    for i in range(1, 7)], turns=[], inactive_turns=[],
                recovery=dict(missing_cards='retreat_and_restart_quest',
                              unknown_observation='pause_for_review',
                              failed_attempt='retry_groups_then_next_sl_skill',
                              exhausted='retreat_and_restart_quest'))
    resize_turns(plan, count)
    return plan


def resize_turns(plan, count):
    if type(count) is not int or count < 1:
        raise ValueError('回合数必须是正整数')
    active = plan['turns']
    inactive = plan.setdefault('inactive_turns', [])
    if count < len(active):
        inactive[:0] = active[count:]
        del active[count:]
    while len(active) < count:
        active.append(inactive.pop(0) if inactive else new_turn(len(active) + 1))


def make_group(owner, colors):
    colors = colors.strip().upper()
    if not colors or len(colors) > 5 or any(c not in 'QAB' for c in colors):
        raise ValueError('配卡要求填写 1–5 张 Q/A/B，例如 QAB、BAA、AA')
    return dict(group_id=uuid.uuid4().hex, owner_ref=owner,
                required_counts=dict(Counter(colors)), gate_order=colors,
                attack_sequence=[])


def migrate(data):
    if not isinstance(data,dict):
        from plan_semantics import structure,PlanValidationError
        raise PlanValidationError(structure(data))
    plan = deepcopy(data)
    if plan.get('schema_version') == VERSION:
        validate(plan)
        return plan
    if plan.get('schema_version') != 'design-draft-0.1':
        raise ValueError('不支持的剧本版本')
    plan['schema_version'] = VERSION
    plan['executable'] = False
    plan.setdefault('title', plan['plan_id'])
    plan.setdefault('inactive_turns', [])
    for turn in plan['turns']:
        turn['turn_id'] = uuid.uuid4().hex
        result = turn.get('result_requirements') or {}
        result.setdefault('require_break', None)
        result.setdefault('break_target', None)
        turn['result_requirements'] = result
        # None remains unknown; it must not become a confirmed empty action list.
        for group in turn['groups']:
            old = group.pop('attack_order', None)
            group['gate_order'] = (''.join(c['color'] for c in old) if old else
                                   ''.join(k * v for k, v in group['required_counts'].items()))
            group['attack_sequence'] = [dict(c, owner_ref=group['owner_ref']) for c in old] if old else []
    validate(plan)
    return plan


def migrate_with_report(data):
    """Explicit migration entry; old v1 files receive no added defaults."""
    source=data.get('schema_version') if isinstance(data,dict) else None
    plan=migrate(data)
    return dict(plan=plan,source_version=source,target_version=VERSION,
                changed=plan!=data,unknown_fields_preserved=True,
                semantic_review_version=1,requires_user_confirmation=source!=VERSION)


def _validate_legacy(plan):
    from party_loadout import validate_loadout
    if 'quest_reentry' in plan:
        from quest_reentry import settings
        settings(plan)
    if plan.get('schema_version') != VERSION or plan.get('executable') is not False:
        raise ValueError('配置版本或执行标记无效；本版仅配置与预览')
    if not isinstance(plan.get('plan_id'), str) or not plan['plan_id']:
        raise ValueError('缺少剧本 ID')
    party = plan['party']
    validate_loadout(plan)
    ids = [p['party_member_id'] for p in party]
    if not 1 <= len(ids) <= 6 or any(not isinstance(x, str) or not x for x in ids) or len(set(ids)) != len(ids):
        raise ValueError('阵容身份 ID 必须唯一，共 1–6 人')
    slots = []
    for p in party:
        if not isinstance(p.get('display_name'), str):
            raise ValueError('从者名称须为文本')
        slot = p.get('initial_slot')
        if slot is not None:
            if type(slot) is not int or not 1 <= slot <= 6 or slot in slots:
                raise ValueError('初始站位必须为不同的 1–6 或未知')
            slots.append(slot)
        config=p.get('skill_config', {})
        if not isinstance(config,dict) or any(k not in ('1','2','3') for k in config):
            raise ValueError('技能配置必须按1/2/3号位保存')
        for choice in config.values():
            if not isinstance(choice,dict):raise ValueError('技能版本配置无效')
            sid,level=choice.get('skill_id'),choice.get('level')
            if sid is not None and (type(sid) is not int or sid<1):raise ValueError('技能资料ID无效')
            if level is not None and (type(level) is not int or not 1<=level<=10):raise ValueError('技能等级须为1–10或待确认')
            if not isinstance(choice.get('source_sha256'),str) or not choice['source_sha256']:raise ValueError('技能选择缺少来源版本')
    master=plan.get('mystic_code')
    if master is not None:
        if not isinstance(master,dict):raise ValueError('御主礼装配置无效')
        level=master.get('level')
        if level is not None and (type(level) is not int or not 1<=level<=10):raise ValueError('礼装等级须为1–10或待确认')
        if master.get('enabled') is not None and type(master['enabled']) is not bool:raise ValueError('礼装启用状态无效')
    if not isinstance(plan['turns'], list) or not plan['turns']:
        raise ValueError('至少配置一个回合')
    turn_ids = set()
    all_turns = plan['turns'] + plan.get('inactive_turns', [])
    for index, turn in enumerate(all_turns, 1):
        if type(turn['turn']) is not int or turn['turn'] != index:
            raise ValueError('回合序号必须连续，不能把 Wave 当回合数')
        if type(turn.get('wave')) is not int or turn['wave'] < 1:
            raise ValueError('Wave 必须是正整数')
        tid = turn['turn_id']
        if not isinstance(tid, str) or not tid or tid in turn_ids:
            raise ValueError('回合 ID 无效或重复')
        turn_ids.add(tid)
        for key in ('regular_actions', 'sl_actions'):
            actions = turn.get(key)
            if actions is None:
                continue
            if not isinstance(actions, list):
                raise ValueError('技能序列必须为列表或待确认')
            action_ids = set()
            for action in actions:
                aid = action['action_id']
                if not aid or aid in action_ids:
                    raise ValueError('动作 ID 重复')
                action_ids.add(aid)
                kind = action['kind']
                if kind == 'swap':
                    if key == 'sl_actions':
                        raise ValueError('SL 列表逐项配置技能；换人请用御主技能并确认执行适配')
                    if action['out_ref'] not in ids or action['in_ref'] not in ids or action['out_ref'] == action['in_ref']:
                        raise ValueError('换人需两个不同的阵容身份')
                elif kind == 'skill':
                    if action['actor_ref'] not in ids + ['master'] or type(action['skill']) is not int or not 1 <= action['skill'] <= 3:
                        raise ValueError('技能使用者或编号无效')
                    if action.get('target_ref') not in ids + [None, 'enemy1', 'enemy2', 'enemy3']:
                        raise ValueError('技能目标无效')
                else:
                    # Unknown nonempty kinds remain reviewable drafts. Every
                    # execution boundary rejects them via shared support checks.
                    if not isinstance(kind,str) or not kind:raise ValueError('未知动作类型')
        gids = set()
        for group in turn['groups']:
            gid = group['group_id']
            if not gid or gid in gids or group['owner_ref'] not in ids:
                raise ValueError('配卡组 ID 或主手无效')
            gids.add(gid)
            counts = group['required_counts']
            gate = group.get('gate_order', '')
            if not isinstance(gate, str) or not gate or len(gate) > 5 or any(c not in 'QAB' for c in gate):
                raise ValueError('无效配卡要求')
            if any(type(v) is not int or v < 1 for v in counts.values()) or dict(Counter(gate)) != counts:
                raise ValueError('配卡数量与要求不一致')
            seq = group['attack_sequence']
            if not isinstance(seq, list) or len(seq) > 3:
                raise ValueError('攻击顺序最多三个位置')
            for card in seq:
                if card.get('owner_ref') not in ids or card.get('card_kind') not in ('normal', 'np'):
                    raise ValueError('出卡身份或类型无效')
                if card['card_kind'] == 'normal':
                    if card.get('color') not in ('Q', 'A', 'B'):
                        raise ValueError('普通卡色无效')
                    if card.get('require_critical') is not None and type(card['require_critical']) is not bool:
                        raise ValueError('暴击要求须为勾选值或待确认')
                elif card.get('require_critical') not in (None, False):
                    raise ValueError('宝具不设置普通卡暴击要求')
            np_owners = [c['owner_ref'] for c in seq if c['card_kind'] == 'np']
            if len(np_owners) != len(set(np_owners)):
                raise ValueError('同一从者的宝具不能在同组中重复选择')
        result = turn['result_requirements']
        if result.get('require_break') is not None and type(result['require_break']) is not bool:
            raise ValueError('Break 要求无效')
        if result.get('break_target') not in (None, 'enemy1', 'enemy2', 'enemy3'):
            raise ValueError('Break 目标无效')
        if result.get('break_detection', 'bar_count') not in ('bar_count', 'icon_or_bar'):
            raise ValueError('Break 检查方式无效')
    return plan


def validate(plan):
    from plan_semantics import structure,PlanValidationError,diagnostic
    errors=structure(plan)
    if errors:raise PlanValidationError(errors)
    try:return _validate_legacy(plan)
    except (ValueError,KeyError,TypeError) as exc:
        raise PlanValidationError([diagnostic(plan,'plan','legacy_validation',str(exc),'structure')])


def review_plan(plan, capabilities=None, observation=None, allowed_scope=None):
    from plan_semantics import review
    return review(plan,capabilities,observation,allowed_scope)


def missing_fields(plan,include_support=True):
    validate(plan)
    issues = []
    imported_review=plan.get('script_input') or {}
    if imported_review.get('requires_user_confirmation'):
        from script_input import import_confirmation_valid
        if not import_confirmation_valid(plan):issues.append('文字/分享导入仅为待审草稿；请逐项核对后明确确认当前版本')
    if isinstance(plan.get('scenario_review'),dict) and plan['scenario_review'].get('status')!='confirmed':
        issues.append('玩家配置已确认；现场执行及停止范围仍待适配验收' if
                      plan['scenario_review'].get('user_configuration_confirmed') is True else
                      '样本逐项核对尚未完成：技能现场可用性、目标和回合间实际阵容核验需按核验报告处理')
    if 'support_conditions' in plan or any(m.get('loadout_review_required') or m.get('craft_essence_review_required') for m in plan['party']):
        from party_loadout import loadout_issues
        issues.extend(loadout_issues(plan))
    imported = plan.get('chaldea_import')
    if imported:
        from script_input import import_confirmation_valid
        if not import_confirmation_valid(plan):
            issues.append('Chaldea 分享映射待逐项核验：当前仅%s，请在补充卡组及扩展条件后确认当前版本' %
                          ('编队导入' if imported.get('kind') == 'formation_only' else '动作草稿导入'))
    for member in plan['party']:
        if not member['display_name'].strip() or member.get('initial_slot') is None:
            issues.append('阵容 %s：名称或初始站位待确认' % member['party_member_id'])
        for number, choice in member.get('skill_config', {}).items():
            if choice.get('skill_id') is None or choice.get('level') is None:
                issues.append('阵容 %s：技能%s版本或等级待确认' % (member['party_member_id'],number))
    for turn in plan['turns']:
        prefix = 'T%d：' % turn['turn']
        if turn.get('wave_confirmed') is False:
            issues.append(prefix + '分享未提供真实Wave；存储占位1未确认')
        if 'imported_attack_sequence' in turn:
            issues.append(prefix + '源攻击候选需核对普通卡序、宝具、配卡门槛和实际暴击要求；未自动应用')
        for key, label in [('regular_actions', '常规技能'), ('sl_actions', 'SL 技能')]:
            if turn.get(key) is None:
                issues.append(prefix + label + '待确认（无技能也需明确保存空列表）')
            for action in turn.get(key) or []:
                source_target = action.get('source_target_status', '')
                if (imported and action.get('kind') == 'skill' and action.get('target_ref') is None and
                        source_target and not source_target.startswith('资料显示无需')):
                    issues.append(prefix + label + ' %s 技能%s：分享技能目标待确认，请编辑该动作' %
                                  (action['actor_ref'], action['skill']))
        if not turn['groups']:
            issues.append(prefix + '尚无配卡组')
        for i, group in enumerate(turn['groups'], 1):
            seq = group['attack_sequence']
            if len(seq) != 3:
                issues.append(prefix + '组%d 的完整三位置攻击顺序待配置' % i)
            elif any(c['card_kind'] == 'normal' and c.get('require_critical') is None for c in seq):
                issues.append(prefix + '组%d 的暴击勾选待确认' % i)
        result = turn['result_requirements']
        new_break=any(s.get('purpose')=='break_check' and s.get('turn_id')==turn['turn_id'] for s in ((plan.get('enemy_targets') or {}).get('selections') or []))
        if result['require_break'] is None or (result['require_break'] and result['break_target'] is None and not new_break):
            issues.append(prefix + 'Break 要求或目标待确认')
    if include_support:
        if 'enemy_targets' in plan:
            from enemy_targets import diagnostics
            issues.extend(item['path']+'：'+item['message'] for item in diagnostics(plan,'configuration'))
        if 'status_rules' in plan:
            from status_rules import diagnostics
            for item in diagnostics(plan,'configuration'):
                prefix='T%d：'%(item['turn_index']+1) if item['turn_index'] is not None else ''
                issues.append(prefix+item['path']+'：'+item['message'])
        from plan_semantics import unsupported
        for item in unsupported(plan):
            prefix='T%d：'%(item['turn_index']+1) if item['turn_index'] is not None else ''
            issues.append(prefix+item['path']+'：'+item['message'])
    return issues


def save_plan(plan, path):
    validate(plan)
    path = Path(path)
    frozen=Path(__file__).parent/'plans/alice-max-t1-test-1.0.json'
    if path.resolve()==frozen.resolve() or path.exists() and frozen.exists() and os.path.samefile(str(path),str(frozen)):
        raise ValueError('冻结有珠T1基准只读；请另存测试副本，不覆盖原件')
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name + '.', suffix='.tmp', dir=str(path.parent))
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            json.dump(plan, stream, ensure_ascii=False, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp, str(path))
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def load_plan(path):
    return migrate(json.loads(Path(path).read_text(encoding='utf-8-sig')))


def save_reviewed_plan(plan,path,allowed_scope=None):
    """Small shared validate/save/reload/review adapter, not a plan compiler.

    Keeps caller IDs/revision; changed same-ID saves must advance revision.
    Invalid structures never overwrite the existing destination. No devices,
    tasks, import confirmations or capability flags are created here.
    """
    import hashlib
    from script_input import digest
    from execution_handoff import build_request,offline_review,preflight
    from execution_plan import plan_preflight
    validate(plan)
    path=Path(path)
    if path.exists():
        old=load_plan(path)
        if old['plan_id']!=plan['plan_id']:raise ValueError('另存目标已有其他plan_id；请选新文件')
        if old!=plan and plan.get('revision',1)<=old.get('revision',1):raise ValueError('编辑后请明确增加revision，不覆盖同一版本')
    save_plan(plan,path)
    saved=load_plan(path)
    if saved!=plan:raise ValueError('保存后重载语义发生变化')
    review=review_plan(saved,allowed_scope=allowed_scope)
    request=build_request(saved,allowed_scope)
    return dict(plan_path=str(path.resolve()),plan_id=saved['plan_id'],revision=saved.get('revision'),
        file_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),semantic_sha256=digest(saved),
        roundtrip_equal=True,plan_review=review,execution_preflight=plan_preflight(saved,allowed_scope),
        observation_preflight=preflight(request,None),handoff=request,
        action_tables=[offline_review(request,i)['ordered_steps'] for i in range(len(saved['turns']))],
        device_dispatch=False)


def preview_turn(plan, observation, index):
    validate(plan)
    if type(index) is not int or not 0 <= index < len(plan['turns']):
        raise ValueError('回合索引越界')
    turn = plan['turns'][index]
    if observation.get('source') not in ('manual_annotation', 'verified_adapter'):
        raise ValueError('缺少观测来源')
    if (observation.get('wave'), observation.get('turn')) != (turn['wave'], turn.get('battle_turn',turn['turn'])):
        raise ValueError('观测与所选回合不一致')
    groups = [dict(group_id=g['group_id'], owner_ref=g['owner_ref'],
                   required_counts=g['required_counts'], attack_order=None) for g in turn['groups']]
    if not groups:
        return dict(status='unconfigured', selected=None, groups=[])
    return match_groups(observation['cards'], groups)


def retry_for_turn(plan, index, match):
    """A separate in-memory cursor per turn; it never operates BBC."""
    validate(plan)
    if type(index) is not int or not 0 <= index < len(plan['turns']):
        raise ValueError('回合索引越界')
    if match['status'] != 'available' or any(g['status'] == 'unknown' for g in match['groups']):
        raise ValueError('仅已确认的可用组可创建重试预览')
    turn = plan['turns'][index]
    if [g['group_id'] for g in match['groups']] != [g['group_id'] for g in turn['groups']]:
        raise ValueError('配卡结果不属于该回合的有序组')
    if turn['sl_actions'] is None:
        raise ValueError('SL 技能待确认')
    from plan_semantics import unsupported
    if unsupported(plan,index):raise ValueError('该回合存在未支持动作/条件，不能创建可执行SL重试')
    return RetryCursor([g['group_id'] for g in match['groups'] if g['status'] == 'available'],
                       [s['action_id'] for s in turn['sl_actions']])
