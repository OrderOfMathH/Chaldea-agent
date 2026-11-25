"""02 enemy identity/selection contract. Pure data; no UI or game controller."""
from copy import deepcopy
import json
from pathlib import Path
import uuid

VERSION='automata-enemy-targets-1'
LEGACY={'enemy1','enemy2','enemy3'}


def schema(name='enemy-targets-1'):
    return json.loads((Path(__file__).parent/'schemas'/ (name+'.schema.json')).read_text(encoding='utf-8'))


def context_digest(plan):
    from script_input import digest
    value=deepcopy(plan)
    for key in ('enemy_targets','status_rules'):
        ext=value.get(key)
        if isinstance(ext,dict) and isinstance(ext.get('plan_binding'),dict):ext['plan_binding'].pop('semantic_sha256',None)
    # Avoid the second self-reference introduced by explicit import confirmation.
    # Source, trace, review flags and all actual configuration stay in the hash.
    if isinstance(value.get('script_input'),dict):value['script_input'].pop('confirmed_semantics_sha256',None)
    return digest(value)


def bind_plan(plan):
    """Explicitly bind all declared optional contracts on a copy, not on save."""
    p=deepcopy(plan)
    for key in ('enemy_targets','status_rules'):
        if isinstance(p.get(key),dict):p[key]['plan_binding']=dict(plan_id=p['plan_id'],revision=p.get('revision'),semantic_sha256=None)
    value=context_digest(p)
    for key in ('enemy_targets','status_rules'):
        if isinstance(p.get(key),dict):p[key]['plan_binding']['semantic_sha256']=value
    return p


def _items(plan,key):
    ext=plan.get('enemy_targets');items=ext.get(key) if isinstance(ext,dict) else None
    return items if isinstance(items,list) else []


def new_enemy_draft(plan,wave=None,appearance_id=None):
    """05 explicitly opts in for a new draft. Never invoked on legacy load."""
    if 'enemy_targets' in plan:raise ValueError('敌方合同已存在；请添加/编辑，不覆盖')
    p=deepcopy(plan);p['enemy_targets']=dict(schema_version=VERSION,plan_binding=None,enemies=[],selections=[])
    return add_enemy(p,wave=wave,appearance_id=appearance_id)


def add_enemy(plan,display_name='',wave=None,appearance_id=None,data_ref=None):
    p=deepcopy(plan)
    if not isinstance(p.get('enemy_targets'),dict):raise ValueError('请显式创建敌方草稿')
    p['enemy_targets']['enemies'].append(dict(enemy_id='foe-'+uuid.uuid4().hex,display_name=display_name,
        wave=wave,appearance_id=appearance_id,data_ref=deepcopy(data_ref)))
    return p


def edit_enemy(plan,enemy_id,**changes):
    if any(k not in ('display_name','wave','appearance_id','data_ref') for k in changes):raise ValueError('逻辑ID不可重命名或作为屏幕位置')
    p=deepcopy(plan);matches=[e for e in _items(p,'enemies') if e.get('enemy_id')==enemy_id]
    if len(matches)!=1:raise ValueError('敌方身份不唯一或不存在')
    matches[0].update(deepcopy(changes));return p


def references(plan,enemy_id):
    """Enumerate typed references, including inactive turns and status targets."""
    paths=[]
    def visit(v,path):
        if isinstance(v,dict):
            for k,x in v.items():
                dest=path+'.'+k if path else k
                if k in ('enemy_ref','actor_enemy_ref') and x==enemy_id:paths.append(dest)
                if k=='role_ref' and v.get('side')=='enemy' and x==enemy_id:paths.append(dest)
                visit(x,dest)
        elif isinstance(v,list):
            for i,x in enumerate(v):visit(x,path+'[%d]'%i)
    visit(plan,'');return paths


class EnemyReferenceError(ValueError):
    def __init__(self,enemy_id,paths):
        self.enemy_id=enemy_id;self.paths=paths
        super(EnemyReferenceError,self).__init__('敌人仍被引用，先明确修复：'+', '.join(paths))


def remove_enemy(plan,enemy_id):
    refs=references(plan,enemy_id)
    if refs:raise EnemyReferenceError(enemy_id,refs)
    if not any(e.get('enemy_id')==enemy_id for e in _items(plan,'enemies')):raise ValueError('敌人不存在')
    p=deepcopy(plan);p['enemy_targets']['enemies']=[e for e in p['enemy_targets']['enemies'] if e['enemy_id']!=enemy_id]
    return p


def copy_enemy(plan,enemy_id,**changes):
    matches=[e for e in _items(plan,'enemies') if e.get('enemy_id')==enemy_id]
    if len(matches)!=1:raise ValueError('敌方身份不唯一或不存在')
    p=deepcopy(plan);e=deepcopy(matches[0]);e['enemy_id']='foe-'+uuid.uuid4().hex
    p['enemy_targets']['enemies'].append(e)
    return edit_enemy(p,e['enemy_id'],**changes) if changes else p


def copy_selections(plan,source_turn_id,target_turn_id,action_map=None,group_map=None,rule_map=None,enemy_map=None):
    """Call after 05 copies its existing turn; unresolved new IDs remain null."""
    if source_turn_id==target_turn_id:raise ValueError('复制需不同回合身份')
    p=deepcopy(plan)
    if not any(t['turn_id']==target_turn_id for t in p['turns']):raise ValueError('目标回合不存在')
    wave=next(t['wave'] for t in p['turns'] if t['turn_id']==target_turn_id)
    for s in _items(plan,'selections'):
        if s.get('turn_id')!=source_turn_id:continue
        c=deepcopy(s);c.update(selection_id='target-'+uuid.uuid4().hex,turn_id=target_turn_id,wave=wave)
        for block,key,mapping in [('scope','action_ref',action_map),('at','action_ref',action_map),
                                  ('scope','group_ref',group_map),('scope','rule_ref',rule_map)]:
            if (c.get(block) or {}).get(key) is not None:c[block][key]=(mapping or {}).get(c[block][key])
        if c.get('enemy_ref') in (enemy_map or {}):c['enemy_ref']=enemy_map[c['enemy_ref']]
        p['enemy_targets']['selections'].append(c)
    return p


def selection_for(plan,turn_id,purpose,action_ref=None,group_ref=None,rule_ref=None):
    """Intent lookup, not a live focus cache. Skill scopes never leak to attack."""
    rows=[s for s in _items(plan,'selections') if s.get('turn_id')==turn_id and s.get('purpose')==purpose]
    if purpose=='attack':
        specific=[s for s in rows if (s.get('scope') or {}).get('kind')=='attack' and group_ref is not None and (s.get('scope') or {}).get('group_ref')==group_ref]
        rows=specific or [s for s in rows if (s.get('scope') or {}).get('kind')=='turn']
    elif purpose=='skill':rows=[s for s in rows if action_ref is not None and (s.get('scope') or {}).get('action_ref')==action_ref]
    elif purpose=='status_check':rows=[s for s in rows if rule_ref is not None and (s.get('scope') or {}).get('rule_ref')==rule_ref]
    return deepcopy(rows[0]) if len(rows)==1 else None


def diagnostics(plan,layer):
    if 'enemy_targets' not in plan:return []
    from status_rules import _schema_errors
    from plan_semantics import diagnostic
    rows=[];ext=plan['enemy_targets'];spec=schema()
    def add(path,code,message,s=None):
        tid=(s or {}).get('turn_id');i=next((i for i,t in enumerate(plan['turns']) if t['turn_id']==tid),None)
        d=diagnostic(plan,path,code,message,layer,i,control=path.rsplit('.',1)[-1]);d['tab']='敌方配置（05待接）'
        d['selection_id']=(s or {}).get('selection_id');rows.append(d)
        if i is not None:
            aid=((s or {}).get('scope') or {}).get('action_ref') or ((s or {}).get('at') or {}).get('action_ref')
            if aid:
                d['action_id']=aid
                d['action_index']=next((n for n,a in enumerate(plan['turns'][i].get('regular_actions') or []) if a.get('action_id')==aid),None)
    errors=_schema_errors(ext,spec,'enemy_targets',spec)
    if layer=='structure':
        for path,code,msg in errors:add(path,code,msg)
        if not errors:
            for key,ident in [('enemies','enemy_id'),('selections','selection_id')]:
                seen=set()
                for i,v in enumerate(_items(plan,key)):
                    value=v.get(ident)
                    if value is not None and (not value or value in seen or ident=='enemy_id' and value in LEGACY):
                        add('enemy_targets.%s[%d].%s'%(key,i,ident),'enemy_identity_invalid','身份ID须唯一且不能复用旧enemy1/2/3',v)
                    seen.add(value)
        return rows
    if errors:return []
    if layer=='executor_support':
        add('enemy_targets','enemy_targets_consumer_pending','敌方名单与有序目标尚无已验收消费者；不能忽略后执行')
        for i,s in enumerate(_items(plan,'selections')):
            add('enemy_targets.selections[%d]'%i,'enemy_selection_consumer_pending','目标用途/时序/交互未接入执行器',s)
        return rows
    if layer!='configuration':return []
    if ext is None:add('enemy_targets','enemy_contract_pending','敌方合同待确认');return rows
    binding=ext.get('plan_binding') or {}
    if binding!=dict(plan_id=plan['plan_id'],revision=plan.get('revision'),semantic_sha256=context_digest(plan)):
        add('enemy_targets.plan_binding','enemy_plan_binding','配置修改或复制后必须显式绑定当前版本')
    enemies={e.get('enemy_id'):e for e in ext['enemies']};turns={t['turn_id']:t for t in plan['turns']}
    rules={r.get('rule_id'):r for r in (plan.get('status_rules') or {}).get('rules',[])}
    if not enemies:add('enemy_targets.enemies','enemy_field_pending','没有配置敌人，不代表运行时数量为零')
    for i,e in enumerate(ext['enemies']):
        path='enemy_targets.enemies[%d]'%i
        for key in ('enemy_id','wave','appearance_id'):
            if not e.get(key):add(path+'.'+key,'enemy_field_pending','逻辑身份/Wave/出现批次待确认')
        if not (e.get('display_name') or e.get('data_ref')):add(path+'.display_name','enemy_field_pending','手工名称或资料引用待确认')
    order={};seen_scopes=set()
    for i,s in enumerate(ext['selections']):
        path='enemy_targets.selections[%d]'%i;t=turns.get(s.get('turn_id'));scope=s.get('scope') or {};at=s.get('at') or {}
        def issue(key,msg='目标配置待确认'):add(path+'.'+key,'enemy_selection_pending',msg,s)
        for key in ('selection_id','turn_id','wave','appearance_id','purpose','effect_scope','interaction','policy'):
            if not s.get(key):issue(key)
        if t is None:issue('turn_id','目标回合不存在或仍待确认');continue
        if s.get('wave')!=t['wave']:issue('wave','目标作用Wave与当前回合不一致')
        actions={a['action_id']:a for k in ('regular_actions','sl_actions') for a in (t.get(k) or [])}
        regular={a['action_id']:n for n,a in enumerate(t.get('regular_actions') or [])}
        groups={g['group_id']:g for g in t['groups']}
        purpose=s.get('purpose');kind=scope.get('kind')
        scope_key=(s.get('turn_id'),purpose,kind,scope.get('action_ref'),scope.get('group_ref'),scope.get('rule_ref'))
        if scope_key in seen_scopes:issue('scope','同一作用范围有冲突目标，不采用最后一个覆盖')
        seen_scopes.add(scope_key)
        valid={'attack':('turn','attack'),'skill':('skill',),'break_check':('check',),'status_check':('check',)}
        if purpose not in valid or kind not in valid[purpose]:issue('scope.kind','目标用途与作用范围不匹配')
        if s.get('policy') not in ('explicit','game_auto_unique'):issue('policy','未支持目标策略，不降级为自动选人')
        single=s.get('effect_scope')=='single' or purpose=='attack'
        allowed_effects=('focus_only',) if purpose=='attack' else ('single','all')
        if s.get('effect_scope') not in allowed_effects:issue('effect_scope','攻击只设置焦点；技能单体/全体范围须另行确认')
        if single:
            e=enemies.get(s.get('enemy_ref'))
            if e is None:issue('enemy_ref','需单选一个存在的逻辑敌人，不以槽位或同名代替')
            elif (e.get('wave'),e.get('appearance_id'))!=(s.get('wave'),s.get('appearance_id')):
                issue('enemy_ref','跨Wave/出现批次引用必须显式修复，不能静默指向增援')
        elif s.get('enemy_ref') is not None:issue('enemy_ref','全体效果不勾多个单体目标；焦点另建attack意图')
        interactions={'attack':('current_focus',),'skill':('current_focus','selection_dialog','no_target'),
                      'break_check':('observe_only',),'status_check':('observe_only',)}
        if s.get('interaction') not in interactions.get(purpose,()):issue('interaction','焦点/技能专门选人窗/只观察必须明确')
        if purpose=='skill':
            a=actions.get(scope.get('action_ref'))
            if a is None or a.get('kind')!='skill':issue('scope.action_ref','技能目标需绑定同回合技能动作')
            elif a.get('target_ref') is not None:issue('scope.action_ref','新敌方目标不得与旧技能target_ref同时定义')
            if single and s.get('interaction')=='no_target':issue('interaction','单体敌方技能选人方式不能留空')
            if not single and s.get('interaction')!='no_target':issue('interaction','全体技能不应操作单体选人控件')
            if at.get('kind')!='before_action' or at.get('action_ref')!=scope.get('action_ref'):issue('at','技能目标必须在对应动作前生效')
        elif purpose=='attack':
            if kind=='attack' and scope.get('group_ref') not in groups:issue('scope.group_ref','本次攻击需明确原候选卡组')
            if kind=='turn' and at.get('kind')!='turn_start':issue('at.kind','本回合默认攻击焦点从回合起点生效')
            if kind=='attack' and at.get('kind')!='before_attack':issue('at.kind','本次攻击目标在攻击开始前生效')
        elif purpose in ('break_check','status_check'):
            if not single:issue('effect_scope','结果条件逐目标配置，不由当前焦点推断')
            if at.get('kind')!='check':issue('at.kind','结果对象不是一次锁敌动作')
            if purpose=='break_check' and t['result_requirements'].get('require_break') is not True:issue('purpose','未启用原Break条件')
            if purpose=='break_check' and t['result_requirements'].get('break_target') is not None:issue('enemy_ref','旧Break引用与新敌方身份不得并存映射；请显式选择一种合同')
            if purpose=='status_check':
                r=rules.get(scope.get('rule_ref'))
                if not r or (r.get('checkpoint') or {}).get('turn_id')!=s['turn_id'] or (r.get('target') or {})!={'side':'enemy','role_ref':s.get('enemy_ref'),'entity_ref':(r.get('target') or {}).get('entity_ref')}:
                    issue('scope.rule_ref','状态检查须明确绑定该回合该敌人的规则')
        if at.get('kind') not in ('turn_start','before_action','before_attack','check'):issue('at.kind','改目标时机待确认或未支持')
        rank=regular.get(at.get('action_ref')) if at.get('kind')=='before_action' else -1 if at.get('kind')=='turn_start' else len(regular) if at.get('kind')=='before_attack' else None
        if rank is not None:
            prev=order.get(s['turn_id'],-1)
            if rank<prev:issue('at','目标意图顺序与原动作顺序冲突')
            order[s['turn_id']]=rank
    # Includes references in rules, causes and the inactive tail. No auto repair.
    for path,value in _typed_refs(plan):
        if value not in enemies:add(path,'enemy_reference_missing','逻辑敌人已删除或从未配置')
    for i,r in enumerate((plan.get('status_rules') or {}).get('rules',[])):
        cp=r.get('checkpoint') or {};event=cp.get('event') or {};target=r.get('target') or {}
        for key,value in [('target.role_ref',target.get('role_ref') if target.get('side')=='enemy' else None),
                          ('checkpoint.event.actor_enemy_ref',event.get('actor_enemy_ref'))]:
            if value in enemies and enemies[value].get('wave')!=cp.get('wave'):
                add('status_rules.rules[%d].%s'%(i,key),'enemy_reference_wave','状态/退场事件敌人Wave引用失配',{'turn_id':cp.get('turn_id')})
    return rows


def _typed_refs(plan):
    refs=[]
    def walk(v,path):
        if isinstance(v,dict):
            for k,x in v.items():
                p=path+'.'+k if path else k
                if k in ('enemy_ref','actor_enemy_ref') or k=='role_ref' and v.get('side')=='enemy':
                    if isinstance(x,str):refs.append((p,x))
                walk(x,p)
        elif isinstance(v,list):
            for i,x in enumerate(v):walk(x,path+'[%d]'%i)
    walk(plan,'');return refs


def extension_contract(plan):
    if 'enemy_targets' not in plan:return None
    return dict(schema_version=VERSION,plan_extension=deepcopy(plan['enemy_targets']),
        configuration_pending=diagnostics(plan,'configuration'),executor_support='unsupported',device_dispatch=False)


def resolve_selection(plan,selection_id,evidence,context,now_ms=None,clock=None,mode='candidate'):
    """Evaluate a synthetic observed selection only, never choose/click a slot."""
    from status_rules import _schema_errors,_finite
    from script_input import digest
    out=dict(selection_id=selection_id,outcome='unknown',reasons=[],entity_id=None,screen_position=None,
        evidence_scope='offline_fixture' if mode=='offline_fixture' else 'unverified_candidate',device_dispatch=False,execution_eligible=False)
    def unknown(reason):out['reasons'].append(reason);return out
    if mode!='offline_fixture':return unknown('live_target_validator_not_implemented')
    if diagnostics(plan,'structure') or diagnostics(plan,'configuration'):return unknown('target_configuration_pending')
    found=[s for s in _items(plan,'selections') if s.get('selection_id')==selection_id]
    if len(found)!=1:return unknown('selection_unknown')
    s=found[0];spec=schema('target-evidence-1')
    if _schema_errors(evidence,spec,'evidence',spec):return unknown('target_evidence_schema_invalid')
    b=evidence['binding'];sampling=evidence['sampling']
    expected=dict(plan_sha256=digest(plan),plan_id=plan['plan_id'],revision=plan['revision'],selection_id=selection_id,
        turn_id=s['turn_id'],wave=s['wave'],appearance_id=s['appearance_id'])
    if any(b.get(k)!=v for k,v in expected.items()):return unknown('target_plan_wave_or_appearance_mismatch')
    if not isinstance(context,dict) or any(context.get(k) is None or context[k]!=b.get(k) for k in
        ('plan_sha256','attempt_id','collector_generation','identity_generation','turn_id','event_id')):return unknown('target_runtime_context_changed')
    if b.get('battle_turn')!=next(t.get('battle_turn',t['turn']) for t in plan['turns'] if t['turn_id']==s['turn_id']):return unknown('battle_turn_mismatch')
    if not clock or clock!=evidence.get('clock') or clock.get('unit')!='ms' or not all(clock.get(k) for k in ('host_id','boot_id','domain')):return unknown('target_clock_mismatch')
    age=context.get('max_age_ms');stamp=sampling.get('captured_ms');published=sampling.get('published_ms')
    if not all(_finite(v) for v in (age,stamp,published,now_ms)) or not 0<=now_ms-stamp<=age or not stamp<=published<=now_ms:return unknown('target_evidence_stale')
    sha=sampling.get('frame_sha256') or '';roi=sampling.get('roi')
    if len(sha)!=64 or any(c not in '0123456789abcdefABCDEF' for c in sha) or not isinstance(roi,list) or len(roi)!=4 or any(type(x) is not int or x<0 for x in roi) or min(roi[2:])<1 or not all(sampling.get(k) for k in ('frame_id','evidence_id','algorithm_revision')):
        return unknown('target_frame_provenance_missing')
    if evidence.get('roster_complete') is not True or sampling.get('coverage')!='complete' or sampling.get('settled') is not True:
        return unknown('observed_enemy_count_or_visibility_unknown')
    rows=evidence.get('enemies') or [];entities=[e.get('entity_id') for e in rows];positions=[e.get('screen_position') for e in rows]
    if any(not x for x in entities) or len(entities)!=len(set(entities)) or any(type(x) is not int or x<1 for x in positions) or len(positions)!=len(set(positions)):
        return unknown('enemy_entity_or_position_conflict')
    if s['effect_scope']=='all':out['outcome']='pass';return out
    matches=[e for e in rows if (e.get('enemy_ref'),e.get('wave'),e.get('appearance_id'))==(s['enemy_ref'],s['wave'],s['appearance_id'])]
    if len(matches)!=1:return unknown('target_identity_ambiguous_or_missing')
    e=matches[0]
    if (context.get('enemy_entities') or {}).get(s['enemy_ref'])!=e['entity_id']:return unknown('enemy_entity_binding_mismatch')
    if s['interaction'] in ('current_focus','selection_dialog') and e.get('selectable') is not True:return unknown('enemy_selectability_unknown')
    if s['policy']=='game_auto_unique' and len(rows)!=1:return unknown('unique_enemy_not_observed')
    out.update(entity_id=e['entity_id'],screen_position=e['screen_position'])
    actual=evidence.get('focus_entity_id') if s['interaction']=='current_focus' else evidence.get('dialog_entity_id') if s['interaction']=='selection_dialog' else e['entity_id']
    out['outcome']='unknown' if not actual else 'pass' if actual==e['entity_id'] else 'fail'
    return out
