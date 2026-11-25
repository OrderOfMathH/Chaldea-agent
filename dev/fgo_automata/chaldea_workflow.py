"""Explicit player review of Chaldea simulator drafts; no simulator or device calls."""
from copy import deepcopy
import json

from turn_plan import make_group, validate


def adopt_attack(plan, turn_index, owner_ref, gate_colors, critical_policy):
    """Append the selected source attack as a group using player-supplied rules."""
    if type(turn_index) is not int or not 0 <= turn_index < len(plan['turns']):
        raise ValueError('请选择有效回合')
    if owner_ref not in [member['party_member_id'] for member in plan['party']]:
        raise ValueError('请明确选择配卡门槛所属从者')
    if not isinstance(gate_colors, str):
        raise ValueError('请明确填写配卡门槛；混合出卡及纯宝具也不自动推断')
    if critical_policy not in ('require_source', 'ignore', 'unknown'):
        raise ValueError('请选择源暴击要求、不要求或待确认')
    sequence = plan['turns'][turn_index].get('imported_attack_sequence')
    if not isinstance(sequence, list) or len(sequence) != 3:
        raise ValueError('需要尚未采用的完整三张源攻击；不足三张请在原编辑器补齐')
    group = make_group(owner_ref, gate_colors)
    for source_card in sequence:
        card = dict(owner_ref=source_card['owner_ref'], card_kind=source_card['card_kind'])
        if card['card_kind'] == 'normal':
            if source_card.get('color') not in ('Q', 'A', 'B'):
                raise ValueError('源普通卡色未知，请先核对')
            if critical_policy == 'require_source' and type(source_card.get('source_critical')) is not bool:
                raise ValueError('源暴击值缺失，不能采用为实际要求')
            card.update(color=source_card['color'], require_critical=(
                source_card.get('source_critical') if critical_policy == 'require_source' else
                False if critical_policy == 'ignore' else None))
        else:
            card['require_critical'] = False
        group['attack_sequence'].append(card)
    group['source_chaldea_attack'] = dict(
        source_index=plan['turns'][turn_index].get('source_attack_index'),
        sequence=deepcopy(sequence), critical_policy=critical_policy,
        reviewed_gate_owner=owner_ref, reviewed_gate_colors=group['gate_order'])
    result = deepcopy(plan)
    turn = result['turns'][turn_index]
    turn['groups'].append(group)
    del turn['imported_attack_sequence']
    validate(result)
    return result


def _shown(value):
    return '待确认' if value is None else str(value)


def source_summary(plan):
    """Human-readable simulator source, chosen mappings and remaining extensions."""
    imported = plan.get('chaldea_import')
    if not imported:
        return '当前未导入 Chaldea 分享。请在 Chaldea 计算后复制含 data 的分享链接或分享数据。'
    source = imported['source']
    quest = source.get('quest') or {}
    options = source.get('options') or {}
    lines = ['Chaldea 计算与 AI 剧本交接',
             '分享保留的是编队、动作和模拟选项；没有携带完整伤害 / NP 回收结果。',
             '关卡：%s / 阶段 %s / 区服 %s / 敌人版本 %s' % (
                 _shown(quest.get('id')), _shown(quest.get('phase')),
                 _shown(quest.get('region')), _shown(quest.get('enemyHash'))),
             '队伍配置（模拟设置，不是当前游戏观测）：']
    for member in plan['party']:
        raw = member.get('source_chaldea')
        if not raw:
            lines.append('%s：空位或身份待确认' % member['party_member_id'])
            continue
        config = member.get('chaldea_configuration') or {}
        name = member.get('display_name') or '本地未收录从者 #%s' % _shown(raw.get('svtId'))
        lines.append('%s %s：Lv.%s，NP%s，技能%s，助战类型%s' % (
            member['party_member_id'], name, _shown(config.get('servant_level', raw.get('lv'))),
            _shown(config.get('np_level', raw.get('tdLv'))),
            _shown(raw.get('skillLvs')), _shown(raw.get('supportType'))))
        for equip in config.get('craft_essence_slots', []):
            if equip['local_status'] == 'not_specified':
                text = '未提供'
            elif equip['local_status'] == 'empty':
                text = '空槽（源配置）'
            else:
                text = '%s #%s / Lv.%s / 满破%s' % (
                    equip.get('display_name') or '本地未收录', equip['id'],
                    '待确认（源值0）' if equip.get('level') == 0 else _shown(equip.get('level')),
                    {True: '是', False: '否', None: '待确认'}[equip.get('mlb')])
            lines.append('  礼装槽%d：%s' % (equip['slot'], text))
        lines.append('  追加技能%s；纹章ID%s；卡片强化%s；芙芙 ATK%s / HP%s；冠位%s' % (
            _shown(config.get('append_levels', raw.get('appendLvs'))),
            _shown(config.get('command_code_ids', raw.get('commandCodeIds'))),
            _shown(config.get('card_strengthens', raw.get('cardStrengthens'))),
            _shown(config.get('atk_fou', raw.get('atkFou'))),
            _shown(config.get('hp_fou', raw.get('hpFou'))),
            _shown(config.get('grand', raw.get('grandSvt')))))
    master = (source.get('team') or {}).get('mysticCode') or {}
    lines.append('御主礼装：#%s / Lv.%s（启用状态仍按本项目配置）' % (
        _shown(master.get('mysticCodeId')), _shown(master.get('level'))))
    lines.append('源动作（索引是当时站位；普通卡索引属于从者卡组，不是屏幕卡位）：')
    for index, action in enumerate(source.get('actions', [])):
        action_options = action.get('options') or {}
        if action.get('type') == 'skill':
            actor = '御主' if action.get('svt') is None else '当时前排%d' % (action['svt'] + 1)
            text = '%s 技能%d' % (actor, action['skill'] + 1)
            targets = []
            if 'playerTarget' in action_options:
                targets.append('友方%d' % (action_options['playerTarget'] + 1))
            if 'enemyTarget' in action_options:
                targets.append('敌方%d' % (action_options['enemyTarget'] + 1))
            text += '；源目标选项 %s（按实际技能核对）' % (' / '.join(targets) or '未提供')
        else:
            cards = []
            for card in action.get('attacks') or []:
                color = {1: 'A', 2: 'B', 3: 'Q', 'arts': 'A', 'buster': 'B', 'quick': 'Q'}.get(
                    card.get('cardType'), str(card.get('cardType', '?')))
                label = '宝具' if card.get('isTD') else '%s（源模拟暴击%s）' % (
                    color, {True: '是', False: '否', None: '未提供'}[card.get('critical')])
                cards.append('当时前排%d %s' % (card['svt'] + 1, label))
            text = '攻击：' + ' → '.join(cards)
        lines.append('  %d. %s；模拟随机 %s / 阈值 %s' % (
            index + 1, text, _shown(action_options.get('random')),
            _shown(action_options.get('threshold'))))
    for turn in plan['turns']:
        pending = '源攻击待采用' if 'imported_attack_sequence' in turn else '源攻击已采用或无候选'
        lines.append('T%d：%s；%d 个配卡组；Wave %s；SL %s' % (
            turn['turn'], pending, len(turn['groups']),
            '待确认' if turn.get('wave_confirmed') is False else turn['wave'],
            '待确认' if turn.get('sl_actions') is None else '%d 项' % len(turn['sl_actions'])))
        source_sequences = [turn.get('imported_attack_sequence', [])]
        source_sequences.extend((group.get('source_chaldea_attack') or {}).get('sequence', [])
                                for group in turn['groups'])
        for sequence in source_sequences:
            for card in sequence:
                if card.get('color_status') == 'source_atlas_conflict_or_unknown':
                    lines.append('  卡色需核对：%s 源色%s / Atlas默认%s；采用按钮使用源色，实战仍须识别当前卡色。' % (
                        card['owner_ref'], _shown(card.get('color')), _shown(card.get('atlas_default_color'))))
    lines.append('模拟选项：%s' % json.dumps(options, ensure_ascii=False, separators=(',', ':')))
    lines.extend([
        '额外规则：多组指令卡、组优先级、真实暴击要求、Break / 状态结果、SL 顺序和失败恢复须在本项目配置。',
        '模拟中的 critical / random / threshold 不代表实战已发生；手动采用源暴击值才会转成结果要求。',
        '换人后的身份只按显式换人推算；死亡、退场、补位和真实 Wave 须逐项核对。',
        '核对并保存当前草稿后可生成 AI 交接文件；现场识别、执行范围与恢复能力仍由原执行流程验证。'])
    return '\n'.join(lines)
