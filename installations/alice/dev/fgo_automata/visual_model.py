"""Presentation metadata and semantic preview over the existing automata-plan-1."""
import json
from copy import deepcopy
from pathlib import Path
from turn_plan import new_plan, make_group, validate, missing_fields


def read_catalog(root):
    folder = Path(root) / 'catalog'
    path = folder / 'atlas-local.json'
    data = json.loads((path if path.exists() else folder / 'sample.json').read_text(encoding='utf-8'))
    return {r['svt_id']: r for r in data['records']}


def read_master_catalog(root):
    path = Path(root) / 'catalog' / 'atlas-local.json'
    return json.loads(path.read_text(encoding='utf-8')).get('mystic_codes', []) if path.exists() else []


def set_servant(plan, member_id, record, ascension='1', support=False):
    if str(ascension) not in record['faces']:
        raise ValueError('该展示灵基没有已核实的图片映射')
    candidate = deepcopy(plan)
    member = next(p for p in candidate['party'] if p['party_member_id'] == member_id)
    old_ref=member.get('data_ref') or {}
    changed=(old_ref.get('svt_id'),old_ref.get('region')) != (record['svt_id'], record['region'])
    if changed:
        member.pop('skill_config', None)
        if old_ref:
            member['loadout_review_required']=True
        if old_ref.get('region') and old_ref['region']!=record['region'] and member.get('craft_essence'):
            member['craft_essence_review_required']=True
    member.update(display_name=record['name'], is_support=support,
                  data_ref=dict(provider='atlasacademy', region=record['region'], svt_id=record['svt_id'],
                                collection_no=record['collection_no'], display_ascension=str(ascension),
                                combat_ascension=None if changed else old_ref.get('combat_ascension'), skill_ids=[s['skill_id'] for s in record['skills']],
                                skill_selection_status='candidates_only_unconfirmed',
                                np_ids=[n['np_id'] for n in record['noble_phantasms']],
                                revision_sha256=record['source_sha256']),
                  recognition_ref=None)
    validate(candidate)
    return candidate


def video_sample(catalog):
    plan = new_plan(1)
    plan['title'] = '视频阵容 · T1 配置草稿'
    for i, (sid, asc) in enumerate([(605200,'4'),(505500,'4'),(1001800,'3'),(205400,'3'),(106500,'4'),(1102200,'4')], 1):
        plan = set_servant(plan, 'member%d' % i, catalog[sid], asc)
        plan['party'][i-1]['is_support'] = None
    plan['mystic_code'] = dict(id=None, display_name='', enabled=None)
    plan['review_notes'] = ['阵容名称/展示头像来自 chaldea.mkv 00:01；提亚马特为弓阶 205400，助战标记与实战灵基/强化需校对。',
                            'T1 技能尚未逐项转录：请点击技能录入，不把空列表视为原视频无技能。',
                            'QAB 来自视频 00:29；BAA 来自已确认的 02 规则，其逐卡暴击仍待确认。',
                            '视频中的模拟换人与退场不直接转成实战自动动作；没有移植伤害计算。']
    turn = plan['turns'][0]
    for colors in ('QAB','BAA'):
        group = make_group('member2', colors)
        group['attack_sequence'] = [dict(owner_ref='member2',card_kind='normal',color=c,
                                         require_critical=True if colors=='QAB' else None) for c in colors]
        turn['groups'].append(group)
    turn['sl_actions'] = None
    return plan


def execution_preview(plan, catalog=None):
    """Resolve identities step by step; never emit BBC code or assume observed positions."""
    validate(plan)
    names={p['party_member_id']:p['display_name'] or p['party_member_id'] for p in plan['party']}
    slots={p['party_member_id']:p.get('initial_slot') for p in plan['party']}
    lines=['配置执行预览（没有连接游戏）', '执行位置：尚未开始；失败原因：无运行记录。']
    from party_loadout import support_summary
    lines.append('助战条件：'+support_summary(plan,catalog))
    for member in plan['party']:
        ce=member.get('craft_essence') or {}
        lines.append('%s · 概念礼装：%s / 等级%s / 满破%s / 账号拥有未核对' %
            (names[member['party_member_id']],ce.get('display_name') or '待确认',ce.get('level'),ce.get('mlb')))
    master=plan.get('mystic_code') or {}
    lines.append('御主礼装：%s / 等级%s / 启用%s；BBC映射未验证。' %
                 (master.get('display_name') or '待确认',master.get('level') or '?',master.get('enabled')))
    for turn in plan['turns']:
        wave = '待确认' if turn.get('wave_confirmed') is False else str(turn['wave'])
        lines.append('\nT%d / Wave %s：先读取五张普通卡，按组优先级检查；未知暂停，缺卡撤退重开。' % (turn['turn'],wave))
        for i, group in enumerate(turn['groups'],1):
            lines.append('门槛 %d：%s / %s' % (i,names[group['owner_ref']],group['gate_order']))
        for i, action in enumerate(turn['regular_actions'] or [],1):
            if action['kind']=='swap':
                out,inc=action['out_ref'],action['in_ref']
                a,b=slots.get(out),slots.get(inc)
                if a not in (1,2,3) or b not in (4,5,6):
                    lines.append('阻塞：换人站位无效或未知'); break
                lines.append('%d. 换人 %s[%d] ↔ %s[%d]，实际成功后才更新观测映射' % (i,names[out],a,names[inc],b))
                slots[out],slots[inc]=b,a
            else:
                actor=action['actor_ref']; target=action.get('target_ref')
                label='御主' if actor=='master' else '%s[推算位置 %s]' % (names[actor],slots.get(actor))
                unknown_target = ('source_target_status' in action and not target and
                                  not action['source_target_status'].startswith('资料显示无需'))
                lines.append('%d. %s 技能 %d → %s' % (i,label,action['skill'],
                    '目标待确认' if unknown_target else names.get(target,target or '无指定目标')))
                if 'source_target_status' in action:
                    lines.append('   导入目标：'+action['source_target_status']+'；源选中目标：'+
                        str(action['source_targets'].get('player_ref'))+' / '+str(action['source_targets'].get('enemy_ref')))
                member=next((m for m in plan['party'] if m['party_member_id']==actor),None)
                if member and member.get('data_ref'):
                    record=(catalog or {}).get(member['data_ref']['svt_id'])
                    if record:
                        from loadout import skill_summary
                        lines.append('   '+skill_summary(member,record,action['skill'])+'（非现场剩余冷却）')
                    else:
                        choice=member.get('skill_config',{}).get(str(action['skill']),{})
                        lines.append('   技能资料ID %s / Lv%s（缺少版本或等级时待校对）'%(choice.get('skill_id'),choice.get('level')))
                if actor!='master' and slots.get(actor) not in (1,2,3): lines.append('阻塞：技能使用者不在推算前排')
        if 'imported_attack_sequence' in turn:
            lines.append('Chaldea源攻击候选（未生成玩家配卡组；card不是屏幕卡位）：')
            for i, card in enumerate(turn['imported_attack_sequence'], 1):
                label = '宝具' if card['card_kind'] == 'np' else (card.get('color') or '卡色待核')
                lines.append('  %d. %s %s；源card=%s；模拟critical=%s；%s' %
                    (i, names[card['owner_ref']], label, card.get('source_card_index'), card.get('source_critical'),
                     '宝具不设置暴击要求' if card['card_kind'] == 'np' else '实际暴击要求待确认'))
                if card.get('color_status') == 'source_atlas_conflict_or_unknown':
                    lines.append('     卡色冲突或未知：源%s / Atlas默认%s，不能据默认五卡补猜。' %
                                 (card.get('color'), card.get('atlas_default_color')))
            lines.append('  源攻击敌方目标：%s；换人以外的身份变化待核。' %
                         (turn.get('source_attack_targets', {}).get('enemy_ref') or '待确认'))
        for i,g in enumerate(turn['groups'],1):
            cards=['%s %s%s' % (names[c['owner_ref']], '宝具' if c['card_kind']=='np' else c['color'],
                    '★要求实际暴击' if c.get('require_critical') else '') for c in g['attack_sequence']]
            lines.append('攻击组 %d：%s；实体卡位需新截图匹配，不能复用同一张卡。' % (i,' → '.join(cards) or '待配置'))
        result = turn['result_requirements']
        if result['require_break'] is True:
            method = 'Break图标或血条变化' if result.get('break_detection') == 'icon_or_bar' else '血条变化'
            lines.append('伤害过线：%s 必须Break；检查%s。确认未Break按原SL顺序重试，未知暂停。' %
                         (result.get('break_target') or '目标待确认', method))
        lines.append('逐卡实际暴击失败需按截止窗口处理；Break等待含Extra的整套攻击结束。失败先试完可用组，再使用下一项玩家指定SL技能。')
        lines.append('SL 技能：%s' % ('待确认' if turn['sl_actions'] is None else str(len(turn['sl_actions']))+' 项；已用技能不重放'))
    lines.append('\n待校对：\n'+'\n'.join(plan.get('review_notes',[])+missing_fields(plan)))
    lines.append('\n执行阻塞：通用技能/目标/换人/宝具/选卡尚未验收；重启应用不等于同回合恢复。')
    return '\n'.join(lines)
