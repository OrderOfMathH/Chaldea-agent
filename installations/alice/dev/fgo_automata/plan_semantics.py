"""Shared, location-bearing review of automata-plan-1. No UI or device owner.

The plan stays byte/semantically unchanged. Editor extensions are projected into
review contracts, never promoted into executable instructions by normalization.
"""
from collections import Counter
from copy import deepcopy


class PlanValidationError(ValueError):
    def __init__(self, diagnostics):
        self.diagnostics=diagnostics
        super(PlanValidationError,self).__init__('; '.join(
            '%s: %s'%(d['path'],d['message']) for d in diagnostics))


def diagnostic(plan, path, code, message, layer='configuration', index=None,
               action_index=None, group_index=None, control=None):
    import re
    turn=(plan.get('turns') or [])[index] if index is not None and index<len(plan.get('turns') or []) else {}
    if not isinstance(turn,dict):turn={}
    action_id=None;group_id=None
    if action_index is not None:
        key='sl_actions' if '.sl_actions' in path else 'regular_actions'
        actions=turn.get(key) or []
        if action_index<len(actions) and isinstance(actions[action_index],dict):action_id=actions[action_index].get('action_id')
    if group_index is not None:
        groups=turn.get('groups') or []
        if group_index<len(groups) and isinstance(groups[group_index],dict):group_id=groups[group_index].get('group_id')
    tab=('SL 技能' if '.sl_actions' in path else '技能顺序' if '.regular_actions' in path else
         '指令卡与宝具' if '.groups' in path else '规则与范围' if 'scope' in path or 'editor_rules' in path else
         '结果要求' if 'result_requirements' in path else '可视化编排')
    control=control or path.rsplit('.',1)[-1]
    labels={'target_ref':'技能目标','actor_ref':'技能使用者','skill':'技能编号',
            'in_ref':'换入身份（换人用）','out_ref':'换出身份（换人用）',
            'require_critical':'要求暴击','card_kind':'指令卡 / 宝具','gate_order':'本组所需普通卡',
            'hp_value':'敌方目标 / HP数值','success':'本回合成功后',
            'editor_special_option':'特殊选项（未支持草稿）','battle_turn':'现场回合（05控件待接）'}
    card=re.search(r'attack_sequence\[(\d+)\]',path)
    return dict(code=code,layer=layer,severity='error',path=path,message=message,
        turn_index=index,turn_number=turn.get('turn'),turn_id=turn.get('turn_id'),wave=turn.get('wave'),
        action_index=action_index,group_index=group_index,control=control,control_label=labels.get(control,control),
        card_index=int(card.group(1)) if card else None,
        action_id=action_id,group_id=group_id,tab=tab,blocks_execution=True)


def structure(plan):
    """Collect actionable errors before legacy validation can raise KeyError."""
    rows=[]
    if not isinstance(plan,dict):return [diagnostic({},'plan','object_required','剧本必须是对象','structure')]
    def error(path,code,message,index=None,ai=None,gi=None):
        rows.append(diagnostic(plan,path,code,message,'structure',index,ai,gi))
    for key,typ in [('party',list),('turns',list),('inactive_turns',list)]:
        if key not in plan and key=='inactive_turns':continue
        if not isinstance(plan.get(key),typ):error(key,'type','必须为列表')
    if rows:return rows
    if plan.get('schema_version')!='automata-plan-1':error('schema_version','version','请使用显式迁移入口读取旧版本')
    if plan.get('executable') is not False:error('executable','execution_marker','计划保存标记必须为false，不由此授予执行')
    if not isinstance(plan.get('plan_id'),str) or not plan['plan_id']:error('plan_id','plan_identity','计划ID必须为非空文本')
    if not plan['turns']:error('turns','empty_turns','至少保存一个回合')
    if not 1<=len(plan['party'])<=6:error('party','party_size','成员数量必须为1–6')
    if 'revision' in plan and (type(plan['revision']) is not int or plan['revision']<1):error('revision','revision','保存版本必须为正整数')
    for key in ['execution_scope','recovery']:
        if key in plan and not isinstance(plan[key],dict):error(key,'type','必须为对象')
    master=plan.get('mystic_code')
    if master is not None:
        if not isinstance(master,dict):error('mystic_code','type','御主礼装必须为对象')
        else:
            if master.get('level') is not None and (type(master['level']) is not int or not 1<=master['level']<=10):error('mystic_code.level','level','御主礼装等级必须为1–10或未知')
            if master.get('enabled') is not None and type(master['enabled']) is not bool:error('mystic_code.enabled','type','启用状态须为true/false/null')
    if 'quest_reentry' in plan:
        try:
            from quest_reentry import settings
            settings(plan)
        except (ValueError,KeyError,TypeError) as exc:
            name=next((k for k in ['max_reentries','max_support_refreshes','timeout_ms','region','quest_identity'] if k in str(exc)),None)
            error('quest_reentry'+('.'+name if name else ''),'reentry',str(exc))
    party=plan['party'];ids=set();slots=set()
    for i,m in enumerate(party):
        path='party[%d]'%i
        if not isinstance(m,dict):error(path,'type','成员必须为对象');continue
        ident=m.get('party_member_id')
        if not isinstance(ident,str) or not ident or ident in ids:error(path+'.party_member_id','identity','身份ID必须是唯一非空文本')
        elif ident:ids.add(ident)
        if not isinstance(m.get('display_name'),str):error(path+'.display_name','type','名称必须为文本')
        if m.get('data_ref') is not None and not isinstance(m['data_ref'],dict):error(path+'.data_ref','type','资料引用必须为对象')
        slot=m.get('initial_slot')
        if slot is not None:
            if type(slot) is not int or not 1<=slot<=6 or slot in slots:error(path+'.initial_slot','slot','初始站位必须是唯一1–6或未知')
            else:slots.add(slot)
        choices=m.get('skill_config',{})
        if not isinstance(choices,dict):error(path+'.skill_config','type','技能选择必须为对象')
        else:
            for number,choice in choices.items():
                cp=path+'.skill_config.'+str(number)
                if number not in ('1','2','3'):error(cp,'skill_number','技能选择键必须为1/2/3')
                if not isinstance(choice,dict):error(cp,'type','技能版本选择必须为对象');continue
                if choice.get('skill_id') is not None and (type(choice['skill_id']) is not int or choice['skill_id']<1):error(cp+'.skill_id','skill_id','资料ID必须为正整数')
                if choice.get('level') is not None and (type(choice['level']) is not int or not 1<=choice['level']<=10):error(cp+'.level','level','技能等级必须为1–10或未知')
                if not isinstance(choice.get('source_sha256'),str) or not choice['source_sha256']:error(cp+'.source_sha256','source','缺少技能版本来源')
        if 'craft_essence' in m and m['craft_essence'] is not None:
            try:
                from party_loadout import validate_loadout
                validate_loadout(dict(party=[m]))
            except (ValueError,TypeError,KeyError) as exc:error(path+'.craft_essence','loadout',str(exc))
    if isinstance(plan.get('support_conditions'),dict):
        from party_loadout import validate_condition
        for key,value in plan['support_conditions'].items():
            try:validate_condition(key,value)
            except (ValueError,KeyError,TypeError) as exc:error('support_conditions.'+key,'support_condition',str(exc))
    active_ids=set();action_ids=set();group_ids=set()
    for collection in ['turns','inactive_turns']:
        for i,t in enumerate(plan.get(collection,[])):
            index=i if collection=='turns' else None;path='%s[%d]'%(collection,i)
            if not isinstance(t,dict):error(path,'type','回合必须为对象',index);continue
            if 'editor_rules' in t and not isinstance(t['editor_rules'],dict):error(path+'.editor_rules','type','规则必须为对象',index)
            ordinal=i+1+(len(plan['turns']) if collection=='inactive_turns' else 0)
            if type(t.get('turn')) is not int or t['turn']!=ordinal:error(path+'.turn','ordinal','turn为连续计划序号，不能用Wave替代',index)
            if type(t.get('wave')) is not int or t['wave']<1:error(path+'.wave','wave','Wave必须为正整数',index)
            if 'battle_turn' in t and t['battle_turn'] is not None and (type(t['battle_turn']) is not int or t['battle_turn']<1):
                error(path+'.battle_turn','battle_turn','现场回合必须为正整数或未知',index)
            tid=t.get('turn_id')
            if not isinstance(tid,str) or not tid or tid in active_ids:error(path+'.turn_id','turn_identity','回合ID缺失或重复',index)
            else:active_ids.add(tid)
            for key in ['regular_actions','sl_actions']:
                actions=t.get(key)
                if key not in t:error(path+'.'+key,'missing_field','无技能需保存[]；待确认需保存null',index);continue
                if actions is None:continue
                if not isinstance(actions,list):error(path+'.'+key,'type','动作序列为列表或null',index);continue
                for ai,a in enumerate(actions):
                    p='%s.%s[%d]'%(path,key,ai)
                    if not isinstance(a,dict):error(p,'type','动作必须为对象',index,ai);continue
                    aid=a.get('action_id')
                    if not isinstance(aid,str) or not aid or aid in action_ids:error(p+'.action_id','action_identity','动作ID需在整个计划内唯一',index,ai)
                    else:action_ids.add(aid)
                    kind=a.get('kind')
                    if not isinstance(kind,str) or not kind:error(p+'.kind','action_kind','动作类型不能为空',index,ai)
                    if kind=='skill':
                        if a.get('actor_ref') not in list(ids)+['master']:error(p+'.actor_ref','actor','动作必须绑定成员身份',index,ai)
                        if type(a.get('skill')) is not int or not 1<=a['skill']<=3:error(p+'.skill','skill','技能编号必须为1–3',index,ai)
                        if a.get('target_ref') not in list(ids)+[None,'enemy1','enemy2','enemy3']:error(p+'.target_ref','target','目标必须是成员身份或敌方引用',index,ai)
                    elif kind=='swap':
                        if key=='sl_actions':error(p+'.kind','sl_swap','SL动作目前仅支持技能',index,ai)
                        if a.get('out_ref') not in list(ids) or a.get('in_ref') not in list(ids) or a.get('out_ref')==a.get('in_ref'):
                            error(p+'.in_ref','swap','换人必须绑定两个不同成员身份',index,ai)
            groups=t.get('groups')
            if not isinstance(groups,list):error(path+'.groups','type','配卡组必须为列表',index);continue
            for gi,g in enumerate(groups):
                p='%s.groups[%d]'%(path,gi)
                if not isinstance(g,dict):error(p,'type','配卡组必须为对象',index,gi=gi);continue
                gid=g.get('group_id')
                if not isinstance(gid,str) or not gid or gid in group_ids:error(p+'.group_id','group_identity','组ID需在整个计划内唯一',index,gi=gi)
                else:group_ids.add(gid)
                if g.get('owner_ref') not in list(ids):error(p+'.owner_ref','owner','主手必须绑定成员身份',index,gi=gi)
                gate=g.get('gate_order');counts=g.get('required_counts')
                if not isinstance(gate,str) or not gate or len(gate)>5 or any(c not in 'QAB' for c in gate):error(p+'.gate_order','gate','门槛为1–5张Q/A/B',index,gi=gi)
                elif not isinstance(counts,dict) or any(type(v) is not int or v<1 for v in counts.values()) or dict(Counter(gate))!=counts:
                    error(p+'.required_counts','counts','数量须与普通卡门槛一致',index,gi=gi)
                seq=g.get('attack_sequence')
                if not isinstance(seq,list) or len(seq)>3:error(p+'.attack_sequence','sequence','完整攻击为最多三个位置的列表',index,gi=gi);continue
                for ci,c in enumerate(seq):
                    cp=p+'.attack_sequence[%d]'%ci
                    if not isinstance(c,dict):error(cp,'type','攻击位置必须为对象',index,gi=gi);continue
                    if c.get('owner_ref') not in list(ids):error(cp+'.owner_ref','owner','出卡必须绑定成员身份',index,gi=gi)
                    if c.get('card_kind') not in ('normal','np'):error(cp+'.card_kind','card_kind','仅支持普通卡或宝具',index,gi=gi)
                    if c.get('card_kind')=='normal':
                        if c.get('color') not in ('Q','A','B'):error(cp+'.color','color','普通卡色必须为Q/A/B',index,gi=gi)
                        if c.get('require_critical') is not None and type(c['require_critical']) is not bool:error(cp+'.require_critical','critical','暴击为true/false/null',index,gi=gi)
                    elif c.get('require_critical') not in (None,False):error(cp+'.require_critical','np_critical','宝具不支持暴击约束',index,gi=gi)
                nps=[c.get('owner_ref') for c in seq if isinstance(c,dict) and c.get('card_kind')=='np']
                if len(nps)!=len(set(str(x) for x in nps)):error(p+'.attack_sequence','duplicate_np','同一宝具不能在一组重复使用',index,gi=gi)
            r=t.get('result_requirements')
            if not isinstance(r,dict):error(path+'.result_requirements','type','结果要求必须为对象',index)
            else:
                if 'require_break' not in r or r['require_break'] is not None and type(r['require_break']) is not bool:error(path+'.result_requirements.require_break','break','Break须为true/false/null',index)
                if r.get('break_target') not in (None,'enemy1','enemy2','enemy3'):error(path+'.result_requirements.break_target','enemy','敌方引用无效',index)
                if r.get('break_detection','bar_count') not in ('bar_count','icon_or_bar'):error(path+'.result_requirements.break_detection','break_detection','Break检测方式无效',index)
    if 'status_rules' in plan:
        from status_rules import diagnostics
        rows.extend(diagnostics(plan,'structure'))
    if 'enemy_targets' in plan:
        from enemy_targets import diagnostics
        rows.extend(diagnostics(plan,'structure'))
    return rows


def special_option_supported(plan, action):
    member=next((m for m in plan['party'] if m['party_member_id']==action.get('actor_ref')), {})
    return (action.get('kind')=='skill' and action.get('skill')==3 and
            (member.get('data_ref') or {}).get('svt_id')==405900 and
            action.get('editor_special_option')=='不付与即死' and action.get('target_ref') is None)


def frame_max_age_ms(plan):
    """Explicit saved step-observe scope. Never extends an SL/critical task."""
    policy=(plan.get('execution_scope') or {}).get('observation_policy')
    if policy is None:return 1500
    if (not isinstance(policy,dict) or set(policy)!={'mode','max_frame_age_ms'} or
            policy['mode']!='step_observe' or type(policy['max_frame_age_ms'])is not int or
            policy['max_frame_age_ms']!=5000):raise ValueError('step_observe_policy_invalid')
    if (any(v!='pause_for_review' for v in plan.get('recovery',{}).values()) or
            set(plan.get('recovery',{}))!={'missing_cards','unknown_observation','failed_attempt','exhausted'} or
            any(t.get('sl_actions') or t['result_requirements'].get('require_break') or
                not t['result_requirements'].get('require_settlement') or
                any(c.get('require_critical') for g in t['groups'] for c in g['attack_sequence']) for t in plan['turns']) or
            plan.get('status_rules')):raise ValueError('step_observe_requires_pause_only_no_timed_failure')
    return policy['max_frame_age_ms']


def unsupported(plan,index=None):
    """Fail closed for explicit semantics that old consumers could ignore."""
    rows=[]
    def add(path,code,message,i=None,ai=None,gi=None):
        rows.append(diagnostic(plan,path,code,message,'executor_support',i,ai,gi))
    try:frame_max_age_ms(plan)
    except ValueError as exc:add('execution_scope.observation_policy','observation_policy_unsupported',str(exc))
    if plan.get('required_features'):add('required_features','feature_unsupported','计划声明了未登记的必要语义特性')
    if 'status_rules' in plan:
        from status_rules import diagnostics
        rows.extend(d for d in diagnostics(plan,'executor_support') if index is None or d['turn_index'] in (None,index))
    if 'enemy_targets' in plan:
        from enemy_targets import diagnostics
        rows.extend(d for d in diagnostics(plan,'executor_support') if index is None or d['turn_index'] in (None,index))
    expected=dict(missing_cards='retreat_and_restart_quest',unknown_observation='pause_for_review',
                  failed_attempt='retry_groups_then_next_sl_skill',exhausted='retreat_and_restart_quest')
    for key,value in plan.get('recovery',{}).items():
        if key not in expected or value not in (expected[key],'pause_for_review'):add('recovery.'+key,'recovery_unsupported','恢复规则未有对应消费者，不能替换成默认动作')
    scope=plan.get('execution_scope') or {}
    if scope.get('on_success') not in (None,'stop'):
        add('execution_scope.on_success','scope_success_unsupported','未知范围完成行为，不得默认为停止')
    for i,t in enumerate(plan['turns']):
        if index is not None and i!=index:continue
        base='turns[%d]'%i
        if t.get('editor_rules'):add(base+'.editor_rules','editor_rules_unsupported','05结果分支/HP草稿已保存，01尚未声明消费',i)
        for key in ['regular_actions','sl_actions']:
            for ai,a in enumerate(t.get(key) or []):
                path=base+'.%s[%d]'%(key,ai)
                if a['kind'] not in ('skill','swap'):add(path+'.kind','action_unsupported','该动作类型仅保留草稿，禁止派发',i,ai)
                if a.get('editor_special_option') and not special_option_supported(plan,a):add(path+'.editor_special_option','special_option_unsupported','人工特殊选项未定义执行编码',i,ai)
                if a.get('extensions'):add(path+'.extensions','action_extensions_unsupported','未登记动作扩展，不得忽略',i,ai)
        for gi,g in enumerate(t['groups']):
            if g.get('extensions'):add(base+'.groups[%d].extensions'%gi,'group_extensions_unsupported','未登记卡组扩展',i,gi=gi)
        for key in t['result_requirements']:
            if key not in ('require_break','break_target','break_detection','require_extra','require_settlement'):
                add(base+'.result_requirements.'+key,'result_unsupported','结果条件没有消费者，禁止静默忽略',i)
            elif key in ('require_extra','require_settlement') and type(t['result_requirements'][key]) is not bool:
                add(base+'.result_requirements.'+key,'result_unsupported','结束要求必须明确为布尔值',i)
        if t.get('extensions'):add(base+'.extensions','turn_extensions_unsupported','未登记回合扩展',i)
        if t.get('required_features'):add(base+'.required_features','feature_unsupported','回合必要特性尚未登记',i)
    return rows


def transition(plan,index):
    """Project 05 values; an absent branch remains unspecified, never inferred."""
    t=plan['turns'][index];rules=t.get('editor_rules') or {};scope=plan.get('execution_scope') or {}
    success={'下一回合':'next_turn','停止':'stop'}.get(rules.get('success'))
    source='editor_rules.success' if success else None
    if success is None and index+1==scope.get('last_turn') and scope.get('on_success')=='stop':
        success='stop';source='execution_scope.on_success'
    target=plan['turns'][index+1]['turn_id'] if success=='next_turn' and index+1<len(plan['turns']) else None
    return dict(on_success=success or 'unspecified',next_turn_id=target,source=source,
        on_failure=({'暂停核对':'pause','沿用原SL顺序':'retry_groups_then_next_sl_skill'}.get(rules.get('failure'),'unsupported')
                    if rules.get('failure') else (plan.get('recovery') or {}).get('failed_attempt','unspecified')),
        on_unknown='pause' if rules.get('unknown') in (None,'暂停核对') else 'unsupported',raw_editor_rules=deepcopy(t.get('editor_rules')),
        scope_boundary=bool(scope and index+1==scope.get('last_turn')))


def review(plan,capabilities=None,observation=None,allowed_scope=None):
    """Five independent statuses. A supplied range is not game authorization.

    capabilities/observation are read-only reports, never permission or trust.
    No caller can make execution_eligible true through these optional arguments.
    """
    from turn_plan import validate,missing_fields
    from script_input import digest
    rows=structure(plan)
    if not rows:
        try:validate(plan)
        except (ValueError,KeyError,TypeError) as exc:
            rows.extend(getattr(exc,'diagnostics',[diagnostic(plan,'plan','legacy_validation',str(exc),'structure')]))
    if rows:return dict(schema_version='automata-plan-review-1',draft_saveable=False,configuration_complete=False,
        executor_support=dict(status='blocked'),field_match=dict(status='not_checked'),
        execution_scope=dict(status='not_checked'),diagnostics=rows,execution_eligible=False,device_dispatch=False)
    rows=[];configuration=[];runtime=[]
    # Preserve the established missing-field semantics, then locate each item.
    for text in missing_fields(plan,include_support=False):
        import re
        m=re.match(r'T(\d+)：',text);i=int(m.group(1))-1 if m else None
        path='turns[%d]'%i if i is not None else 'plan'
        gi=None
        gm=re.search(r'组(\d+)',text)
        if gm:gi=int(gm.group(1))-1
        if '组' in text:path+='.groups'
        if gi is not None:path+='[%d]'%gi
        if 'Break' in text:
            path+='.result_requirements'
            if i is not None:path+='.'+('require_break' if plan['turns'][i]['result_requirements'].get('require_break') is None else 'break_target')
        if '常规技能' in text:path+='.regular_actions'
        if 'SL 技能' in text:path+='.sl_actions'
        if i is None and '玩家配置已确认' in text:path='scenario_review.status'
        if i is None and '助战' in text:
            from party_loadout import FIELDS,EXTRA_FIELDS
            path=next(('support_conditions.'+key for key,label,_ in FIELDS+EXTRA_FIELDS if label in text),'party')
        unique=(plan.get('scenario_review') or {}).get('boss_targeting') or {}
        is_runtime=('现场' in text or '执行' in text or '适配' in text or
                    'Break' in text and unique.get('enemy_count')==1 and unique.get('selection')=='game_auto')
        d=diagnostic(plan,path,'runtime_pending' if is_runtime else 'configuration_missing',text,
                     'field_match' if is_runtime else 'configuration',i,group_index=gi)
        (runtime if is_runtime else configuration).append(d)
    from plan_readiness import field_diagnostics
    runtime.extend(field_diagnostics(plan))
    for i,t in enumerate(plan['turns']):
        tr=transition(plan,i)
        if 'battle_turn' in t and t['battle_turn'] is None:
            configuration.append(diagnostic(plan,'turns[%d].battle_turn'%i,'battle_turn_unknown','显式现场回合仍待确认，不用计划序号补填','configuration',i))
        rules=t.get('editor_rules') or {}
        if rules.get('success') not in (None,'沿用原计划','下一回合','停止'):
            configuration.append(diagnostic(plan,'turns[%d].editor_rules.success'%i,'success_invalid','成功分支选项无效','configuration',i))
        if rules.get('unknown') not in (None,'暂停核对'):
            configuration.append(diagnostic(plan,'turns[%d].editor_rules.unknown'%i,'unknown_branch_invalid','未知结果只能暂停，不能降级成成功/失败','configuration',i))
        if rules.get('hp_compare') not in (None,'不添加'):
            for key,valid in [('hp_compare',rules.get('hp_compare') in ('不高于','不低于')),
                              ('hp_target',rules.get('hp_target') in ('enemy1','enemy2','enemy3')),
                              ('hp_value',isinstance(rules.get('hp_value'),str) and rules['hp_value'].isdigit())]:
                if not valid:configuration.append(diagnostic(plan,'turns[%d].editor_rules.%s'%(i,key),'hp_condition_invalid','HP条件字段尚未正确填写','configuration',i,control=key))
        for key in ['regular_actions','sl_actions']:
            for ai,a in enumerate(t.get(key) or []):
                if a.get('kind')=='skill' and 'target_ref' not in a:
                    configuration.append(diagnostic(plan,'turns[%d].%s[%d].target_ref'%(i,key,ai),'target_unspecified','未填写目标不能当作已确认无目标','configuration',i,ai))
        if tr['on_success']=='unspecified':configuration.append(diagnostic(plan,'turns[%d].editor_rules.success'%i,'success_unspecified','成功后停止还是进入下一回合尚未明确','configuration',i))
        if tr['on_success']=='next_turn' and tr['next_turn_id'] is None:configuration.append(diagnostic(plan,'turns[%d].editor_rules.success'%i,'next_turn_missing','最后一个回合没有下一回合，不能静默改为停止','configuration',i))
        for gi,g in enumerate(t['groups']):
            for ci,c in enumerate(g['attack_sequence']):
                if c['card_kind']=='normal' and c.get('require_critical') is None:
                    configuration.append(diagnostic(plan,'turns[%d].groups[%d].attack_sequence[%d].require_critical'%(i,gi,ci),
                        'critical_unspecified','该普通卡暴击要求待确认','configuration',i,group_index=gi,control='require_critical'))
            if len(g['attack_sequence'])!=3:continue
            required=Counter({(g['owner_ref'],c):n for c,n in g['required_counts'].items()})
            attack=Counter((c['owner_ref'],c['color']) for c in g['attack_sequence'] if c['card_kind']=='normal')
            if sum((required|attack).values())>5:
                configuration.append(diagnostic(plan,'turns[%d].groups[%d].attack_sequence'%(i,gi),'impossible_five_cards','门槛和完整攻击合计需要超过五张普通卡','configuration',i,group_index=gi))
    if 'status_rules' in plan:
        from status_rules import diagnostics
        configuration.extend(diagnostics(plan,'configuration'))
    if 'enemy_targets' in plan:
        from enemy_targets import diagnostics
        configuration.extend(diagnostics(plan,'configuration'))
    support=unsupported(plan)
    from support_policy import freeze_support
    strict_support=freeze_support(plan)
    for text in strict_support['blockers']:
        if not any(d['message']==text for d in configuration):
            support.append(diagnostic(plan,'support_conditions','strict_support_pending',text,'executor_support'))
    # Capabilities are declarations only, with no promotion of device trust.
    declared=set((capabilities or {}).get('plan_features',[]))
    for i,t in enumerate(plan['turns']):
        if 'battle_turn' in t and 'wave_local_turn' not in declared:
            support.append(diagnostic(plan,'turns[%d].battle_turn'%i,'wave_local_turn_support','现场回合与计划序号分离需执行器声明支持','executor_support',i))
    scope=plan.get('execution_scope') or {};selected=allowed_scope
    scope_errors=[]
    valid_scope=isinstance(scope,dict) and type(scope.get('first_turn')) is int and type(scope.get('last_turn')) is int and 1<=scope['first_turn']<=scope['last_turn']<=len(plan['turns'])
    for value,path in [(scope,'execution_scope'),(selected,'allowed_scope')]:
        if value is None or path=='execution_scope' and not value:continue
        if not isinstance(value,dict) or type(value.get('first_turn')) is not int or type(value.get('last_turn')) is not int or not 1<=value['first_turn']<=value['last_turn']<=len(plan['turns']):
            scope_errors.append(diagnostic(plan,path,'scope_invalid','执行范围必须是有效的计划序号区间','scope'));continue
        if path=='allowed_scope' and scope and valid_scope and not scope['first_turn']<=value['first_turn']<=value['last_turn']<=scope['last_turn']:
            scope_errors.append(diagnostic(plan,path,'scope_outside_plan','本次范围越出计划绑定范围','scope'))
        if path=='allowed_scope' and value.get('plan_sha256')!=digest(plan):scope_errors.append(diagnostic(plan,path+'.plan_sha256','scope_unbound','范围未绑定此语义版本','scope'))
    field=dict(status='not_observed',evidence_is_authorization=False)
    if observation is not None:
        field=dict(status='not_verified',plan_bound=isinstance(observation,dict) and observation.get('plan_sha256')==digest(plan),
                   evidence_is_authorization=False)
        if not field['plan_bound']:runtime.append(diagnostic(plan,'observation.plan_sha256','observation_unbound','现场观测没有绑定当前计划版本','field_match'))
    selected_valid=bool(isinstance(selected,dict) and not scope_errors and
                        type(selected.get('first_turn')) is int and type(selected.get('last_turn')) is int)
    if selected_valid and transition(plan,selected['last_turn']-1)['on_success']=='next_turn':
        scope_errors.append(diagnostic(plan,'allowed_scope.last_turn','next_outside_scope',
            '范围末项要求进入下一回合，但下一回合不在本次范围；不能擅自改成停止或越界继续','scope',selected['last_turn']-1))
    selected_configuration=[d for d in configuration if d['turn_index'] is None or
                            selected_valid and selected['first_turn']<=d['turn_index']+1<=selected['last_turn']]
    selected_support=[d for d in support if d['turn_index'] is None or
                      selected_valid and selected['first_turn']<=d['turn_index']+1<=selected['last_turn']]
    return dict(schema_version='automata-plan-review-1',semantics_version=1,plan_sha256=digest(plan),
        draft_saveable=True,configuration_complete=not configuration,
        configuration_complete_within_scope=(not selected_configuration) if selected_valid else None,
        recovery_policy=deepcopy(plan.get('recovery')),strict_support=deepcopy(strict_support),
        executor_support=dict(status='blocked' if support else 'not_reported' if capabilities is None else 'declared_only',
                              declarations=deepcopy(capabilities),production_accepted=False,
                              within_scope_blockers=selected_support if selected_valid else None),
        field_match=field,execution_scope=dict(status='blocked' if scope_errors else 'bound_range_only' if selected else 'not_authorized',
            planned=deepcopy(scope),requested=deepcopy(selected),game_authorization=False),
        turns=[dict(turn_index=i,turn_id=t['turn_id'],ordinal=t['turn'],wave=t['wave'],
                    battle_turn=t.get('battle_turn'),legacy_turn_field='ordinal',transition=transition(plan,i),
                    group_priority=[g['group_id'] for g in t['groups']],sl_actions=deepcopy(t['sl_actions']),
                    sl_retry=dict(policy='all_available_groups_then_next_configured_skill',
                                  runtime_state=None,state_requires_attempt_turn_and_plan_binding=True),
                    result_requirements=deepcopy(t['result_requirements'])) for i,t in enumerate(plan['turns'])],
        diagnostics=configuration+support+runtime+scope_errors,execution_eligible=False,device_dispatch=False)


def editor_diagnostics(plan):
    """05-compatible row adapter; UI ownership stays with 05."""
    names={'structure':'草稿配置','configuration':'草稿配置','executor_support':'执行支持',
           'field_match':'现场核验','scope':'执行范围'}
    rows=[]
    for item in review(plan)['diagnostics']:
        row=deepcopy(item)
        row.update(semantic_layer=item['layer'],layer=names[item['layer']],index=item['turn_index'],
                   message=item['path']+'：'+item['message'])
        rows.append(row)
    return rows
