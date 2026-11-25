"""Offline BattleShareData -> reviewable automata-plan-1 draft.

Data contract references and licensing: docs/MAAFGO_MASH_EXTRACTION_2026-10-19.md.
No upstream code, network client, controller, scoring policy or simulator is loaded.
"""
import base64
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import re
from urllib.parse import unquote, urlsplit
import uuid
import zlib

from turn_plan import new_plan, new_turn, missing_fields, validate
from visual_model import set_servant
from loadout import choose_skill, choose_master

MAX_TEXT = 200000
MAX_JSON = 1000000
MAX_ACTIONS = 2000
SWAP_CODES = (20, 210, 440)
COLORS = {1: 'A', 2: 'B', 3: 'Q', '1': 'A', '2': 'B', '3': 'Q',
          'arts': 'A', 'buster': 'B', 'quick': 'Q'}


def _hash(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
        separators=(',', ':')).encode('utf-8')).hexdigest()


def _integer(value, low, high, path):
    if type(value) is not int or not low <= value <= high:
        raise ValueError('%s 必须为 %d..%d 整数（源索引从0开始）' % (path, low, high))
    return value


def _object(value, path):
    if not isinstance(value, dict):
        raise ValueError(path + ' 必须为对象')
    return value


def _keys(value, supported, path):
    unknown = sorted(set(value) - set(supported))
    if unknown:
        raise ValueError('%s 含未支持字段 %s；原文保留，不能跳过' % (path, ', '.join(unknown)))


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('重复 JSON 字段：' + key)
        result[key] = value
    return result


def looks_like_share(text):
    value = text.strip()
    return value.startswith(('G', 'H4s', 'http://', 'https://', 'chaldea://')) or value.isdigit()


def decode_share(text):
    """Bounded gzip; one member only. URL values retain legacy literal + signs."""
    if not isinstance(text, str) or not text.strip() or len(text) > MAX_TEXT:
        raise ValueError('分享输入须为非空文本，最多200,000字符')
    value = text.strip()
    if value.startswith(('http://', 'https://', 'chaldea://')):
        url = urlsplit(value)
        if url.scheme != 'chaldea' and (url.hostname not in ('chaldea.center', 'www.chaldea.center')
                                       or url.username or url.password or url.port):
            raise ValueError('只接受 Chaldea 内含 data 的分享URL；不会访问网络')
        pairs = [p.partition('=') for p in url.query.split('&') if p]
        data = [unquote(v) for k, sep, v in pairs if unquote(k) == 'data' and sep]
        if len(data) != 1 or not data[0]:
            raise ValueError('离线导入需要唯一非空 data；只有分享ID/队伍ID的链接需先导出分享数据')
        value = data[0]
    elif not value.startswith('{'):
        value = unquote(value)
    if not value.startswith('{'):
        if not value.startswith(('G', 'H4s')):
            raise ValueError('离线导入需要 BattleShareData JSON、G/H4s编码或含data的分享URL；不联网查询ID')
        encoded = value[1:] if value.startswith('G') else value
        if not re.fullmatch(r'[A-Za-z0-9_+/=-]+', encoded):
            raise ValueError('分享编码含无效字符')
        try:
            packed = base64.b64decode(encoded + '=' * (-len(encoded) % 4), altchars=b'-_', validate=True)
            decoder = zlib.decompressobj(16 + zlib.MAX_WBITS)
            raw = decoder.decompress(packed, MAX_JSON + 1)
            if len(raw) > MAX_JSON or decoder.unconsumed_tail:
                raise ValueError('分享解压超过1,000,000字节上限')
            if not decoder.eof or decoder.unused_data:
                raise ValueError('分享gzip不完整或含额外压缩成员/尾部数据')
            value = raw.decode('utf-8')
        except (zlib.error, UnicodeError) as exc:
            raise ValueError('分享编码损坏：' + str(exc))
    if len(value.encode('utf-8')) > MAX_JSON:
        raise ValueError('分享JSON超过大小上限')
    def reject_constant(value):
        raise ValueError('JSON不允许非有限数值：' + value)
    try:
        data = json.loads(value, object_pairs_hook=_pairs, parse_constant=reject_constant)
    except RecursionError:
        raise ValueError('分享嵌套过深')
    stack = [(data, 0)]
    while stack:
        item, depth = stack.pop()
        if depth > 40:
            raise ValueError('分享嵌套超过40层')
        if isinstance(item, dict):
            stack.extend((v, depth + 1) for v in item.values())
        elif isinstance(item, list):
            stack.extend((v, depth + 1) for v in item)
        elif isinstance(item, float) and (item != item or abs(item) == float('inf')):
            raise ValueError('分享包含非有限数值')
    return _object(data, '分享')


def _source_loadout(plan, index, item, equipment):
    """Keep simulator settings distinct from observed account/loadout facts."""
    member = plan['party'][index]
    config = {}
    for source_key, key, minimum, maximum in (
            ('lv', 'servant_level', 1, 120), ('tdLv', 'np_level', 1, 5),
            ('atkFou', 'atk_fou', 0, 2000), ('hpFou', 'hp_fou', 0, 2000)):
        value = item.get(source_key)
        if value is not None:
            _integer(value, minimum, maximum, source_key)
        config[key] = value
    for source_key, key, maximum in (
            ('appendLvs', 'append_levels', 10),
            ('cardStrengthens', 'card_strengthens', 500),
            ('commandCodeIds', 'command_code_ids', 999999999)):
        values = item.get(source_key)
        if values is not None:
            if not isinstance(values, list) or len(values) > 5:
                raise ValueError(source_key + ' 须为至多5项列表')
            for value in values:
                if value is not None:
                    _integer(value, 0, maximum, source_key)
        config[key] = deepcopy(values)
    grand = item.get('grandSvt')
    if grand is not None and type(grand) is not bool:
        raise ValueError('grandSvt 须为bool')
    config['grand'] = grand
    config['craft_essence_slots'] = []
    for slot in range(1, 4):
        source_equip = item.get('equip%d' % slot)
        # ceId/ceLv remain part of this upstream serializer, alongside equip1.
        if slot == 1 and source_equip is None and 'ceId' in item:
            source_equip = dict(id=item['ceId'], lv=item.get('ceLv'),
                                limitBreak=item.get('ceLimitBreak'))
        if source_equip is None:
            config['craft_essence_slots'].append(dict(slot=slot, source=None, local_status='not_specified'))
            continue
        _object(source_equip, 'equip%d' % slot)
        eid, level, mlb = source_equip.get('id'), source_equip.get('lv'), source_equip.get('limitBreak')
        if eid is not None:
            _integer(eid, 1, 999999999, 'equip%d.id' % slot)
        if level is not None:
            _integer(level, 0, 100, 'equip%d.lv' % slot)
        if mlb is not None and type(mlb) is not bool:
            raise ValueError('equip%d.limitBreak 须为bool' % slot)
        record = equipment.get(eid)
        entry = dict(slot=slot, id=eid, level=level, mlb=mlb, source=deepcopy(source_equip),
                     display_name=record['name'] if record else None,
                     local_status='found' if record else 'empty' if eid is None else 'missing')
        config['craft_essence_slots'].append(entry)
        if slot == 1 and record:
            from party_loadout import set_equipment
            plan = set_equipment(plan, member['party_member_id'], record, level or None, mlb)
    plan['party'][index]['chaldea_configuration'] = config
    return plan


def _formation(source, catalog, masters, equipment):
    team = _object(source.get('team'), 'team')
    plan = new_plan(1)
    title = team.get('name')
    if title is not None and not isinstance(title, str):
        raise ValueError('team.name 必须为文本')
    plan['title'] = title or 'Chaldea 分享草稿'
    if 'svts' in team:
        if 'onFieldSvts' in team or 'backupSvts' in team:
            raise ValueError('编队同时包含svts与分排字段，需确认采用哪一份')
        slots = team['svts']
        if not isinstance(slots, list) or len(slots) > 6:
            raise ValueError('team.svts 须为至多6人的列表')
        slots = slots + [None] * (6 - len(slots))
    else:
        slots = []
        for key in ('onFieldSvts', 'backupSvts'):
            group = team.get(key, [])
            if not isinstance(group, list) or len(group) > 3:
                raise ValueError('team.%s 须为至多3人的列表' % key)
            slots.extend(group + [None] * (3 - len(group)))
    for index, item in enumerate(slots):
        member_id = 'member%d' % (index + 1)
        member = plan['party'][index]
        member.update(is_support=None, source_chaldea=deepcopy(item))
        if item is None:
            continue
        _object(item, 'team[%d]' % index)
        sid = item.get('svtId')
        if sid is not None:
            _integer(sid, 1, 999999999, 'svtId')
        plan = _source_loadout(plan, index, item, equipment)
        record = catalog.get(sid)
        if not record:
            continue
        # limitCount is simulation ascension, not an observed costume/face selection.
        plan = set_servant(plan, member_id, record, next(iter(record['faces']), '1'))
        member = plan['party'][index]
        member['data_ref']['display_ascension'] = None
        member['source_chaldea'] = deepcopy(item)
        member['is_support'] = {'none': False, 'friend': True, 'npc': True}.get(item.get('supportType'))
        for key in ('skillIds', 'skillLvs'):
            if key in item and (not isinstance(item[key], list) or len(item[key]) > 3):
                raise ValueError('%s 须为至多3项列表，特殊技能槽暂不支持' % key)
        for number in range(1, 4):
            ids, levels = item.get('skillIds', []), item.get('skillLvs', [])
            skill_id = ids[number-1] if number <= len(ids) else None
            level = levels[number-1] if number <= len(levels) else None
            if skill_id is not None:
                _integer(skill_id, 1, 999999999, 'skillIds')
            if level is not None:
                _integer(level, 1, 10, 'skillLvs')
            plan = choose_skill(plan, member_id, record, number, skill_id, level)
    master = _object(team.get('mysticCode', {}), 'mysticCode')
    mid, level = master.get('mysticCodeId'), master.get('level')
    if mid is not None:
        _integer(mid, 1, 999999999, 'mysticCodeId')
    if level is not None:
        _integer(level, 0, 10, 'mysticCode.level')
    # Upstream zero means no level, not level 10.
    level = level or None
    record = next((r for r in masters if r['id'] == mid), None)
    if record:
        plan = choose_master(plan, record, True, level)
        plan['mystic_code']['enabled'] = None
    else:
        plan['mystic_code'] = dict(id=mid, level=level, enabled=None, display_name='')
    plan['mystic_code']['source_chaldea'] = deepcopy(master)
    return plan, slots


def _options(action, mapping, path):
    options = _object(action.get('options', {}), path + '.options')
    _keys(options, ('playerTarget', 'enemyTarget', 'random', 'threshold'), path + '.options')
    targets = dict(player_ref=None, enemy_ref=None, source=deepcopy(options))
    if 'playerTarget' in options:
        target = _integer(options['playerTarget'], 0, 2, path + '.playerTarget')
        targets['player_ref'] = mapping[target]
    if 'enemyTarget' in options:
        target = _integer(options['enemyTarget'], 0, 2, path + '.enemyTarget')
        targets['enemy_ref'] = 'enemy%d' % (target + 1)
    return targets


def _target(variant, targets):
    if not variant or not variant.get('functions'):
        return None, '技能版本/目标语义待确认'
    types = set(f.get('funcTargetType') for f in variant['functions'])
    known = {'self', 'ptAll', 'ptOther', 'enemyAll', 'ptOne', 'enemy'}
    if not types <= known or ('ptOne' in types and 'enemy' in types):
        return None, '复合或特殊技能目标待人工确认'
    if 'ptOne' in types:
        return targets['player_ref'], '源友方目标候选' if targets['player_ref'] else '源友方目标缺失'
    if 'enemy' in types:
        return targets['enemy_ref'], '源敌方目标候选' if targets['enemy_ref'] else '源敌方目标缺失'
    return None, '资料显示无需选人；仍须核对实际技能'


def convert_share(source, catalog, masters=(), equipment=None):
    """Return a draft plus an ordered trace; unsupported actions fail as a whole."""
    if 'dataVer' in source and (type(source['dataVer']) is not int or source['dataVer'] != 2):
        raise ValueError('不支持的分享dataVer；保留源数据，不能猜测迁移')
    if equipment is None:
        from party_loadout import equipment_catalog
        equipment = {row['id']: row for row in equipment_catalog(Path(__file__).parent)['craft_essences']}
    quest = source.get('quest')
    if quest is not None:
        _object(quest, 'quest')
        region = quest.get('region')
        if region is not None:
            if not isinstance(region, str) or region.upper() not in ('JP', 'NA', 'CN', 'TW', 'KR'):
                raise ValueError('quest.region 区服无效')
            region = region.upper()
            for records, label in ((catalog.values(), '从者'), (masters, '御主礼装'),
                                   (equipment.values(), '礼装')):
                regions = {record.get('region') for record in records}
                if regions and regions != {region}:
                    raise ValueError('未载入 %s 区服%s资料；当前资料为 %s，不能套用同ID数据' %
                                     (region, label, ', '.join(sorted(str(value) for value in regions))))
    plan, initial = _formation(source, catalog, masters, equipment)
    actions = source.get('actions', [])
    if not isinstance(actions, list) or len(actions) > MAX_ACTIONS:
        raise ValueError('actions须为列表，最多2,000项')
    raw_delegate = source.get('delegate', {})
    delegate = _object({} if raw_delegate is None else raw_delegate, 'delegate')
    for key, value in delegate.items():
        if key != 'replaceMemberIndexes' and value != []:
            raise ValueError('delegate.%s 未适配；特殊选择不能静默丢弃' % key)
    swaps = delegate.get('replaceMemberIndexes', [])
    if not isinstance(swaps, list):
        raise ValueError('replaceMemberIndexes须为列表')
    for pair in swaps:
        if not isinstance(pair, list) or len(pair) != 2:
            raise ValueError('换人须为[前排0..2, 后排0..2]')
        for value in pair:
            _integer(value, 0, 2, 'replaceMemberIndexes')
    mapping = ['member%d' % i for i in range(1, 7)]
    mid = plan['mystic_code']['id']
    plan['turns'] = []
    trace, swap_index = [], 0
    turn = new_turn(1)
    def close_turn():
        turn.update(wave_confirmed=False, sl_actions=None)
        plan['turns'].append(deepcopy(turn))
    def member_at(index, path):
        _integer(index, 0, 2, path)
        ident = mapping[index]
        if not initial[int(ident[6:])-1] or not initial[int(ident[6:])-1].get('svtId'):
            raise ValueError(path + ' 指向身份未知/空位，不能猜测使用者')
        return ident
    for index, raw in enumerate(actions):
        path = 'actions[%d]' % index
        _object(raw, path)
        kind = raw.get('type')
        if kind not in ('skill', 'attack'):
            raise ValueError(path + ' 未支持动作 ' + repr(kind) + '；不会跳过')
        _keys(raw, ('type', 'svt', 'skill', 'options') if kind == 'skill' else
              ('type', 'attacks', 'options'), path)
        targets = _options(raw, mapping, path)
        if kind == 'skill':
            skill = _integer(raw.get('skill'), 0, 2, path + '.skill') + 1
            actor = 'master' if raw.get('svt') is None else member_at(raw['svt'], path + '.svt')
            action = dict(action_id=uuid.uuid4().hex, kind='skill', actor_ref=actor,
                          skill=skill, target_ref=None, source_index=index, source_targets=targets)
            if actor == 'master' and skill == 3 and mid in SWAP_CODES:
                if swap_index >= len(swaps):
                    raise ValueError(path + ' 换人缺少delegate配对，后续身份不可推算')
                front, back = swaps[swap_index]
                out = member_at(front, path + '.swap.front')
                inc = mapping[back+3]
                if not initial[int(inc[6:])-1] or not initial[int(inc[6:])-1].get('svtId'):
                    raise ValueError(path + ' 换入成员身份未知/空位')
                action = dict(action_id=action['action_id'], kind='swap', out_ref=out, in_ref=inc,
                    source_index=index, source_targets=targets, source_swap_pair=deepcopy(swaps[swap_index]),
                    source_master_skill=3)
                mapping[front], mapping[back+3] = inc, out
                swap_index += 1
                description = '换人 %s → %s；随后身份按显式交换推算' % (out, inc)
            else:
                if actor == 'master':
                    master = next((m for m in masters if m['id'] == mid), {})
                    if not master and skill == 3:
                        raise ValueError(path + ' 御主礼装未知，无法排除换人动作')
                    variant = next((s for s in master.get('skills', []) if s.get('display_order') == skill), None)
                else:
                    member = next(p for p in plan['party'] if p['party_member_id'] == actor)
                    record = catalog.get((member.get('data_ref') or {}).get('svt_id'), {})
                    sid = member.get('skill_config', {}).get(str(skill), {}).get('skill_id')
                    variant = next((s for s in record.get('skills', []) if s['skill_id'] == sid and s['number'] == skill), None)
                if variant and any(f.get('funcType') == 'replaceMember' for f in variant.get('functions', [])):
                    raise ValueError(path + ' 非已适配御主换人动作，特殊换人需单独映射')
                action['target_ref'], action['source_target_status'] = _target(variant, targets)
                description = '%s 技能%d → %s（%s）' % (actor, skill,
                    action['target_ref'] or '无选人/待核', action['source_target_status'])
            turn['regular_actions'].append(action)
        else:
            attacks = raw.get('attacks')
            if not isinstance(attacks, list) or len(attacks) > 3:
                raise ValueError(path + '.attacks须为0..3个手动选择项；特殊/Extra动作待适配')
            sequence, used = [], set()
            for position, card in enumerate(attacks):
                location = path + '.attacks[%d]' % position
                _object(card, location)
                _keys(card, ('svt', 'card', 'isTD', 'critical', 'cardType'), location)
                owner = member_at(card.get('svt'), location + '.svt')
                if type(card.get('isTD')) is not bool:
                    raise ValueError(location + '.isTD须明确为bool')
                if 'critical' in card and type(card['critical']) is not bool:
                    raise ValueError(location + '.critical须为bool')
                candidate = dict(owner_ref=owner, card_kind='np' if card['isTD'] else 'normal',
                    source_index=index, source_attack_index=position, source_critical=card.get('critical'),
                    require_critical=None, source_card_index=card.get('card'), source_card_type=card.get('cardType'))
                token = (owner, 'np') if card['isTD'] else (owner, card.get('card'))
                if not card['isTD']:
                    own_index = _integer(card.get('card'), 0, 4, location + '.card')
                    ctype = card.get('cardType')
                    if ctype is not None and type(ctype) not in (int, str):
                        raise ValueError(location + '.cardType无效')
                    color = COLORS.get(ctype)
                    member = next(p for p in plan['party'] if p['party_member_id'] == owner)
                    record = catalog.get((member.get('data_ref') or {}).get('svt_id'), {})
                    default_cards = record.get('cards', [])
                    atlas_color = default_cards[own_index] if own_index < len(default_cards) else None
                    candidate.update(color=color, atlas_default_color=atlas_color,
                        color_status='source_matches_atlas' if color and color == atlas_color else
                                     'source_atlas_conflict_or_unknown')
                if token in used:
                    raise ValueError(location + ' 重复使用同一源卡/宝具')
                used.add(token)
                sequence.append(candidate)
            turn['imported_attack_sequence'] = sequence
            turn['source_attack_targets'] = targets
            turn['source_attack_index'] = index
            description = '源攻击顺序：' + ' → '.join('%s %s' % (c['owner_ref'],
                '宝具' if c['card_kind'] == 'np' else c.get('color') or '?') for c in sequence)
            close_turn()
            turn = new_turn(len(plan['turns']) + 1)
        trace.append(dict(line=index+1, source_index=index, type=kind, text=description))
    if swap_index != len(swaps):
        raise ValueError('存在未消费的换人delegate；未知换人不能忽略')
    if turn['regular_actions'] or not plan['turns']:
        if not actions:
            turn['regular_actions'] = None
        close_turn()
    plan['chaldea_import'] = dict(schema_version='chaldea-offline-draft-1',
        kind='action_draft' if actions else 'formation_only', review_required=True,
        source=deepcopy(source), source_sha256=_hash(source), planned_final_slots=mapping,
        identity_basis='initial_slots_and_explicit_swaps_only', device_dispatch=False)
    plan['review_notes'] = [
        'Chaldea离线动作草稿：应用会替换当前草稿；原分享和源动作索引完整保留。',
        '只按开局与显式换人推算身份；死亡/退场/特殊选择/变色及真实Wave与回合必须逐项核对。',
        '源普通卡顺序仅为候选：不推断配卡门槛、备选组、实际暴击要求或SL；critical仅是模拟值。',
        '源limitCount、助战/礼装/等级是来源字段，不是实战灵基、账号状态或动作成功证据。']
    validate(plan)
    return plan, trace


def analyze_share(text, catalog, base=None, masters=(), equipment=None):
    plan, trace, errors = None, [], []
    try:
        source = decode_share(text)
        plan, trace = convert_share(source, catalog, masters, equipment)
    except (ValueError, KeyError, TypeError, RecursionError) as exc:
        errors = [dict(line=1, text='原始分享保留在输入区；不应用部分转换', message=str(exc), candidates=[])]
    return dict(kind='chaldea_share', source=text,
        source_sha256=hashlib.sha256(text.encode('utf-8')).hexdigest(),
        base_sha256=_hash(base) if base is not None else None, plan=plan,
        errors=errors, trace=trace, pending=missing_fields(plan) if plan else [], can_apply=not errors)
