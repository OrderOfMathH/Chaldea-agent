"""Local, auditable text-to-plan recognition over the existing Atlas catalog.

Only explicit statements become actions. Unsupported/ambiguous text is reported
with its source line; it is never executed as Python or silently discarded.
"""
from copy import deepcopy
import hashlib
import json
import re
import uuid

from turn_plan import new_plan, resize_turns, make_group, validate, missing_fields, migrate
from visual_model import set_servant


EXAMPLE = '''标题：我的竞速剧本
总回合：1
从者1：久远寺有珠
从者2：娄希
从者3：伊吹童子(Berserker)
T1 Wave1
技能：久远寺有珠 1 → 无目标
配卡：久远寺有珠 QAB 或 BAA
出卡1：久远寺有珠 Q暴击 > 久远寺有珠 A暴击 > 久远寺有珠 B暴击
出卡2：久远寺有珠 B暴击 > 久远寺有珠 A暴击 > 久远寺有珠 A暴击
SL：娄希 2 → 无目标
Break：敌方1
'''


class InputIssue(ValueError):
    def __init__(self, text, candidates=None):
        super(InputIssue, self).__init__(text)
        self.candidates = candidates or []


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                     separators=(',', ':')).encode('utf-8')).hexdigest()


def clean(value):
    return re.sub(r'\s+', '', value).casefold()


def resolve_record(query, catalog):
    query = query.strip()
    ident = re.fullmatch(r'(?:#|ID\s*)?(\d+)', query, re.I)
    if ident:
        matches = [r for r in catalog.values() if r['svt_id'] == int(ident.group(1))]
    else:
        matches = [r for r in catalog.values() if clean(query) in {
            clean(x) for x in [r['name'], r.get('original_name', '')] + r.get('aliases', []) if x}]
    if len(matches) != 1:
        candidates = matches or [r for r in catalog.values() if any(clean(query) in clean(x)
            for x in [r['name'], r.get('original_name', '')] + r.get('aliases', []) if x)]
        raise InputIssue('从者“%s”%s；请选择完整名称或 #从者ID' %
                         (query, '有多个候选' if matches else '没有唯一精确匹配'),
                         [dict(svt_id=r['svt_id'], name=r['name'], class_name=r['class_name']) for r in candidates[:12]])
    return matches[0]


def resolve_member(query, plan, catalog, allow_master=False):
    query = query.strip()
    if allow_master and query in ('御主', 'master'):
        return 'master'
    explicit = re.fullmatch(r'(?:从者|成员|初始)([1-6])(?:号位)?', query)
    exact = [p for p in plan['party'] if p['party_member_id'] == query or
             (p['display_name'] and clean(p['display_name']) == clean(query))]
    if explicit:
        exact = [p for p in plan['party'] if p.get('initial_slot') == int(explicit.group(1))]
    if not exact:
        try:
            record = resolve_record(query, catalog)
        except InputIssue:
            raise InputIssue('“%s”未能唯一绑定阵容成员；同名从者请用成员ID或“从者1”' % query)
        exact = [p for p in plan['party'] if (p.get('data_ref') or {}).get('svt_id') == record['svt_id']]
    if len(exact) != 1:
        raise InputIssue('“%s”在阵容中的身份不唯一；请使用成员ID' % query,
                         [dict(party_member_id=p['party_member_id'], name=p['display_name']) for p in exact])
    if not exact[0]['display_name']:
        raise InputIssue('“%s”的从者身份待填写' % query)
    return exact[0]['party_member_id']


def parse_action(text, plan, catalog, sl=False):
    swap = re.fullmatch(r'换人\s*[:：]?\s*(.+?)\s*(?:↔|→|->|换成)\s*(.+)', text)
    if swap:
        if sl:
            raise InputIssue('SL 列表当前仅接收指定技能，换人请放入常规技能序列')
        return dict(action_id=uuid.uuid4().hex, kind='swap',
                    out_ref=resolve_member(swap.group(1), plan, catalog),
                    in_ref=resolve_member(swap.group(2), plan, catalog))
    match = re.fullmatch(r'(.+?)\s*(?:技能|S)?\s*([123])\s*(?:→|->|给|对)\s*(.+)', text, re.I)
    if not match:
        raise InputIssue('技能需要明确使用者、编号和目标，例如“从者1 技能2 → 从者2”；无目标写“→ 无目标”')
    actor = resolve_member(match.group(1), plan, catalog, allow_master=True)
    target_text = match.group(3).strip()
    enemy = re.fullmatch(r'(?:敌方|敌人|enemy)\s*([123])', target_text, re.I)
    target = (None if target_text in ('无目标', '无指定目标', '群体', '无') else
              'enemy'+enemy.group(1) if enemy else resolve_member(target_text, plan, catalog))
    return dict(action_id=uuid.uuid4().hex, kind='skill', actor_ref=actor,
                skill=int(match.group(2)), target_ref=target)


def parse_card(text, plan, catalog):
    match = re.fullmatch(r'(.+?)\s+(宝具|NP|[QAB])\s*(暴击|要求暴击|★|不要求|不限|\?)?', text, re.I)
    if not match:
        raise InputIssue('攻击位置写成“从者名 Q暴击 / A不要求 / 宝具”，用 > 分隔三个位置')
    who = resolve_member(match.group(1), plan, catalog)
    color, critical = match.group(2).upper(), match.group(3)
    if color in ('宝具', 'NP'):
        if critical not in (None, '不要求', '不限'):
            raise InputIssue('宝具不设置普通卡暴击要求')
        return dict(card_kind='np', owner_ref=who)
    return dict(card_kind='normal', owner_ref=who, color=color,
                require_critical=True if critical in ('暴击', '要求暴击', '★') else
                False if critical in ('不要求', '不限') else None)


def analyze(text, catalog, base=None, masters=()):
    if not isinstance(text, str) or len(text) > 200000 or not text.strip():
        raise ValueError('请提供非空剧本（最多 200,000 字符）')
    base_hash = digest(base) if base is not None else None
    from chaldea_share import analyze_share, looks_like_share
    if looks_like_share(text):
        return analyze_share(text, catalog, base, masters)
    if text.lstrip().startswith('{'):
        try:
            data = json.loads(text)
            if isinstance(data, dict) and 'schema_version' not in data and ('team' in data or 'actions' in data):
                return analyze_share(text, catalog, base, masters)
            plan = migrate(data)
            errors = []
        except (ValueError, KeyError, TypeError, RecursionError) as exc:
            plan, errors = None, [dict(line=1, text='', message='需要本项目已保存的 JSON 或 Chaldea BattleShareData：'+str(exc), candidates=[])]
        return dict(kind='saved_plan_json', source=text, source_sha256=hashlib.sha256(text.encode('utf-8')).hexdigest(),
                    base_sha256=base_hash, plan=plan, errors=errors, trace=[],
                    pending=missing_fields(plan) if plan else [], can_apply=not errors)
    lines = list(enumerate(text.splitlines(), 1))
    headers = [int(m.group(1)) for _, line in lines for m in
            [re.fullmatch(r'\s*T(\d+)(?:\s+Wave\s*\d+)?(?:\s+回合\s*\d+)?\s*[:：]?\s*', line, re.I)] if m]
    counts = [(n, re.fullmatch(r'\s*总回合(?:数)?\s*[:：]\s*(\d+)\s*', line)) for n, line in lines]
    explicit_counts = [int(m.group(1)) for _, m in counts if m]
    count = explicit_counts[-1] if explicit_counts else max(headers or [len(base['turns']) if base else 1])
    if count < 1 or count > 1000:
        raise ValueError('本输入器单次处理 1–1000 回合')
    plan = deepcopy(base) if base is not None else new_plan(count)
    old_count = len(plan['turns']) if base else 0
    resize_turns(plan, count)
    for i, turn in enumerate(plan['turns']):
        if base is None or i >= old_count:
            turn['regular_actions'] = turn['sl_actions'] = None
    errors, trace, touched = [], [], set()
    current = None
    for lineno, original in lines:
        line = original.strip()
        if not line:
            continue
        before = deepcopy(plan)
        before_touched = set(touched)
        try:
            if line.startswith('//'):
                trace.append(dict(line=lineno, type='comment', text=original)); continue
            m = re.fullmatch(r'T(\d+)(?:\s+Wave\s*(\d+))?(?:\s+回合\s*(\d+))?\s*[:：]?', line, re.I)
            if m:
                index = int(m.group(1))-1
                if not 0 <= index < count:
                    raise InputIssue('回合超出总回合数')
                current = index
                if m.group(2):
                    plan['turns'][index]['wave'] = int(m.group(2))
                if m.group(3):plan['turns'][index]['battle_turn']=int(m.group(3))
                validate(plan)
                trace.append(dict(line=lineno, type='turn', turn=index+1, text=original)); continue
            pair = re.fullmatch(r'([^:：]+)[:：]\s*(.*)', line)
            if not pair:
                raise InputIssue('未识别该行；请按示例使用“字段：内容”，原文已保留')
            key, value = pair.group(1).strip(), pair.group(2).strip()
            if not value:
                raise InputIssue('字段内容为空，请填写或明确写“无”')
            if key in ('标题', '剧本名'):
                plan['title'] = value
            elif key in ('总回合', '总回合数'):
                if len(set(explicit_counts)) != 1:
                    raise InputIssue('总回合数存在冲突')
            elif re.fullmatch(r'从者[1-6]', key):
                slot = int(key[-1]); member = next((p for p in plan['party'] if p.get('initial_slot') == slot), None)
                if member is None:
                    raise InputIssue('当前阵容没有此初始站位，请先在编排中设置')
                record = resolve_record(value, catalog)
                plan = set_servant(plan, member['party_member_id'], record, next(iter(record['faces']), '1'))
                # No ascension/support status is inferred from a text name.
                selected = next(p for p in plan['party'] if p['party_member_id'] == member['party_member_id'])
                selected['data_ref']['display_ascension'] = None
                selected['is_support'] = None
            else:
                if current is None:
                    raise InputIssue('该字段需要先写 T1 / T2 等回合标题')
                turn = plan['turns'][current]
                if key in ('技能', '常规技能', 'SL'):
                    field = 'sl_actions' if key == 'SL' else 'regular_actions'
                    chunks = re.split(r'[；;]', value)
                    if value in ('无', '无技能'):
                        actions = []
                    else:
                        actions = [parse_action(c.strip(), plan, catalog, field == 'sl_actions') for c in chunks]
                    if (current, field) not in touched:
                        turn[field] = []
                    turn[field].extend(actions)
                    touched.add((current, field))
                elif key in ('配卡', '指令卡要求'):
                    match = re.fullmatch(r'(.+?)\s+([QAB]+(?:\s*(?:或|/|,|，)\s*[QAB]+)*)', value, re.I)
                    if not match:
                        raise InputIssue('配卡写成“从者名 QAB 或 BAA”；AA 可作为独立两卡门槛')
                    owner = resolve_member(match.group(1), plan, catalog)
                    groups = [make_group(owner, c) for c in re.split(r'\s*(?:或|/|,|，)\s*', match.group(2).upper())]
                    if (current, 'groups') not in touched:
                        turn['groups'] = []
                    turn['groups'].extend(groups); touched.add((current, 'groups'))
                elif re.fullmatch(r'出卡\d+', key):
                    index = int(key[2:])-1
                    if not 0 <= index < len(turn['groups']):
                        raise InputIssue('请先配置对应配卡组；出卡1对应本回合第一优先级组')
                    cards = [parse_card(c.strip(), plan, catalog) for c in re.split(r'\s*(?:>|→|->)\s*', value)]
                    if len(cards) != 3:
                        raise InputIssue('完整攻击需要三个位置；两卡门槛只写在配卡字段')
                    turn['groups'][index]['attack_sequence'] = cards
                elif key in ('成功','失败','未知'):
                    mapping={'成功':('success',{'停止':'停止','下一回合':'下一回合'}),
                             '失败':('failure',{'沿用SL':'沿用原SL顺序','暂停核对':'暂停核对'}),
                             '未知':('unknown',{'暂停核对':'暂停核对'})}
                    field,values=mapping[key]
                    if value not in values:raise InputIssue('该结果分支未支持；未知只能暂停核对')
                    turn.setdefault('editor_rules',{})[field]=values[value]
                elif key.casefold() == 'break':
                    enemy = re.fullmatch(r'(?:敌方|敌人|enemy)\s*([123])', value, re.I)
                    if value in ('无', '不要求'):
                        turn['result_requirements'] = dict(require_break=False, break_target=None)
                    elif enemy:
                        turn['result_requirements'] = dict(require_break=True, break_target='enemy'+enemy.group(1))
                    else:
                        raise InputIssue('Break 写“敌方1/2/3”或“不要求”，不补猜敌方目标')
                else:
                    raise InputIssue('未支持字段“%s”；原文保留，未转成动作' % key)
            validate(plan)
            trace.append(dict(line=lineno, type=key, turn=current+1 if current is not None else None, text=original))
        except (ValueError, KeyError, TypeError, StopIteration) as exc:
            plan = before
            touched = before_touched
            errors.append(dict(line=lineno, text=original, message=str(exc), candidates=getattr(exc, 'candidates', []),
                               diagnostics=getattr(exc,'diagnostics',[])))
    if not headers:
        errors.append(dict(line=0, text='', message='至少提供一个 T1 等回合标题', candidates=[]))
    return dict(kind='text', source=text, source_sha256=hashlib.sha256(text.encode('utf-8')).hexdigest(),
                base_sha256=base_hash, plan=plan, errors=errors, trace=trace,
                pending=missing_fields(plan), can_apply=not errors)


def apply_review(result, current):
    if not result['can_apply'] or result['errors']:
        raise ValueError('请先处理未识别或歧义内容')
    if result['base_sha256'] is not None and digest(current) != result['base_sha256']:
        raise ValueError('编排已改变，请重新识别以核对最新内容')
    plan = deepcopy(result['plan'])
    plan['script_input'] = dict(source_text=result['source'], source_sha256=result['source_sha256'],
                              format=result['kind'], trace=result['trace'], review_status='applied_by_player',
                              requires_user_confirmation=True)
    validate(plan)
    return plan


def _confirmation_digest(plan):
    value=deepcopy(plan)
    (value.get('script_input') or {}).pop('confirmed_semantics_sha256',None)
    return digest(value)


def import_confirmation_valid(plan):
    meta=plan.get('script_input') or {}
    return bool(meta.get('confirmed_semantics_sha256') and
                meta['confirmed_semantics_sha256']==_confirmation_digest(plan))


def confirm_imported_draft(plan):
    """Explicit user-review action for 05 to call; analyze/apply never call it."""
    validate(plan)
    if not (plan.get('script_input') or {}).get('requires_user_confirmation'):
        raise ValueError('当前没有待确认的输入草稿')
    result=deepcopy(plan)
    result['script_input']['confirmed_semantics_sha256']=_confirmation_digest(result)
    return result


def report_text(result):
    lines = ['识别 %d 行；问题 %d 项；配置待确认 %d 项。' %
             (len(result['trace']), len(result['errors']), len(result['pending']))]
    for e in result['errors']:
        lines.append('第 %d 行：%s\n  原文：%s' % (e['line'], e['message'], e['text']))
        if e['candidates']:
            lines.append('  候选：'+json.dumps(e['candidates'], ensure_ascii=False))
    lines += ['', '待确认：'] + result['pending']
    lines += ['', '识别来源：'] + ['L%d %s' % (t['line'], t['text']) for t in result['trace']]
    return '\n'.join(lines)
