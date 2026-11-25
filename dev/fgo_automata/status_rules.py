"""02 versioned state-condition data and pure offline checks; no game APIs.

No candidate/model/flag supplied in JSON can obtain live execution permission.
Absent extension is a no-op. No defaults are written into legacy plans.
"""
from copy import deepcopy
import json
import math
from pathlib import Path
from party_results import OPS as PARTY_OPS
from enemy_outcomes import OPS as OUTCOME_OPS

VERSION='automata-status-rules-1'
EVENT_PHASES={'after_skill_effect':'skill_resolution','after_player_attack':'player_attack_end',
    'after_break_trigger':'break_resolution','after_enemy_action':'enemy_action_end','next_player_turn':'player_turn_start'}
DOMAINS={'after_skill','after_player_attack','after_break_trigger','after_enemy_action'}
OPS={'all','any','present','absent','retained','not_added','not_increased','compare_stacks','compare_value','effect_succeeded'}
GATE_KEYS=('plan_sha256','turn_id','wave','battle_turn','phase','checkpoint_id','event_id',
           'attempt_id','collector_generation','identity_generation')
VERSION2='automata-status-rules-2'
VERSION3='automata-status-rules-3'
_SCHEMA={}


def schema(version=VERSION):
    key='3' if version==VERSION3 else '2' if version==VERSION2 else '1'
    if key not in _SCHEMA:
        _SCHEMA[key]=json.loads((Path(__file__).parent/('schemas/status-rules-'+key+'.schema.json')).read_text(encoding='utf-8'))
    return deepcopy(_SCHEMA[key])


def _finite(v):return type(v) in (int,float) and math.isfinite(v)


def _schema_errors(value,spec,path,root,depth=0):
    """Small validator for the schema's documented subset, stdlib/Python3.6.

    Tests cross-check this schema with Draft202012Validator. Unknown object keys
    are retained (additionalProperties defaults true) but block consumption.
    """
    errors=[]
    if depth>32:return [(path,'schema_depth','状态条件嵌套超过32层')]
    if '$ref' in spec:
        spec=root['$defs'][spec['$ref'].split('/')[-1]]
    typ=spec.get('type');kinds=typ if isinstance(typ,list) else [typ] if typ else []
    checks={'null':value is None,'object':isinstance(value,dict),'array':isinstance(value,list),
        'string':isinstance(value,str),'integer':type(value) is int,'number':_finite(value),'boolean':type(value) is bool}
    if kinds and not any(checks[k] for k in kinds):return [(path,'schema_type','字段类型与状态规则Schema不符')]
    if 'const' in spec and value!=spec['const']:errors.append((path,'schema_version','不支持的状态规则版本'))
    if 'enum' in spec and not any(type(value) is type(x) and value==x for x in spec['enum']):errors.append((path,'schema_enum','状态规则选项无效'))
    if _finite(value) and 'minimum' in spec and value<spec['minimum']:errors.append((path,'schema_minimum','数值不能为负'))
    if isinstance(value,dict):
        for key in spec.get('required',[]):
            if key not in value:errors.append((path+'.'+key,'schema_required','缺少状态规则结构字段'))
        for key,s in spec.get('properties',{}).items():
            if key in value:errors+=_schema_errors(value[key],s,path+'.'+key,root,depth+1)
    if isinstance(value,list):
        if len(value)>spec.get('maxItems',100000):errors.append((path,'schema_limit','状态规则条目过多'))
        for i,item in enumerate(value):
            if 'items' in spec:errors+=_schema_errors(item,spec['items'],path+'[%d]'%i,root,depth+1)
    return errors


def context_digest(plan):
    """Avoid a self-hash fixed point; only remove this extension's hash field."""
    from script_input import digest
    if 'enemy_targets' in plan or (plan.get('status_rules') or {}).get('schema_version') in (VERSION2,VERSION3):
        from enemy_targets import context_digest as shared_digest
        return shared_digest(plan)
    p=deepcopy(plan)
    ext=p.get('status_rules')
    if isinstance(ext,dict) and isinstance(ext.get('plan_binding'),dict):
        ext['plan_binding'].pop('semantic_sha256',None)
    return digest(p)


def bind_plan(plan):
    """Explicit binding of a reviewed copy; never called by load/save/migrate."""
    if 'enemy_targets' in plan or (plan.get('status_rules') or {}).get('schema_version') in (VERSION2,VERSION3):
        from enemy_targets import bind_plan as bind_extensions
        return bind_extensions(plan)
    p=deepcopy(plan)
    if not isinstance(p.get('status_rules'),dict):raise ValueError('需要明确的status_rules对象')
    p['status_rules']['plan_binding']=dict(plan_id=p['plan_id'],revision=p.get('revision'),semantic_sha256=None)
    p['status_rules']['plan_binding']['semantic_sha256']=context_digest(p)
    return p


def upgrade_to_v2(plan):
    """Explicit opt-in copy; never called on load/save; requires fresh binding."""
    p=deepcopy(plan)
    if not isinstance(p.get('status_rules'),dict) or p['status_rules'].get('schema_version') not in (VERSION,VERSION2):
        raise ValueError('仅可明确升级已知状态扩展版本')
    p['status_rules']['schema_version']=VERSION2
    return p


def _rules(plan):
    ext=plan.get('status_rules')
    value=ext.get('rules',[]) if isinstance(ext,dict) else []
    return value if isinstance(value,list) else []


def upgrade_to_v3(plan):
    """Explicit review copy, reusing v2 retirement semantics; no new rules."""
    p=deepcopy(plan)
    if not isinstance(p.get('status_rules'),dict) or p['status_rules'].get('schema_version') not in (VERSION,VERSION2,VERSION3):
        raise ValueError('仅可明确升级已知状态扩展')
    p['status_rules']['schema_version']=VERSION3
    return p


def _nodes(condition,path):
    if not isinstance(condition,dict):return
    yield condition,path
    for i,c in enumerate(condition.get('children') or []):
        for row in _nodes(c,path+'.children[%d]'%i):yield row


def diagnostics(plan,layer):
    """Location-compatible diagnostics consumed by existing shared validators."""
    if 'status_rules' not in plan:return []
    from plan_semantics import diagnostic
    ext=plan['status_rules'];version=(ext or {}).get('schema_version') if isinstance(ext,dict) else VERSION
    root=schema(version);rows=[]
    def add(path,code,message,index=None):
        rule_id=None
        for i,r in enumerate(_rules(plan)):
            if path.startswith('status_rules.rules[%d]'%i) and isinstance(r,dict):
                rule_id=r.get('rule_id');cp=r.get('checkpoint')
                if index is None and isinstance(cp,dict):
                    index=next((n for n,t in enumerate(plan['turns']) if t['turn_id']==cp.get('turn_id')),None)
        d=diagnostic(plan,path,code,message,layer,index,control=path.rsplit('.',1)[-1])
        d.update(tab='状态条件（05待接）',rule_id=rule_id)
        rows.append(d)
    errors=_schema_errors(ext,root,'status_rules',root)
    if layer=='structure':
        for path,code,message in errors:add(path,code,message)
        seen=set()
        if not errors:
            for i,r in enumerate(_rules(plan)):
                rid=r.get('rule_id')
                if rid is not None and (not rid or rid in seen):add('status_rules.rules[%d].rule_id'%i,'status_rule_id','规则ID为空或重复')
                seen.add(rid)
                seen_conditions=set()
                for c,path in _nodes(r.get('condition'),'status_rules.rules[%d].condition'%i):
                    cid=c.get('condition_id')
                    if cid is not None and (not cid or cid in seen_conditions):add(path+'.condition_id','status_condition_id','同一规则条件ID为空或重复')
                    seen_conditions.add(cid)
        return rows
    if errors:return []
    if layer=='executor_support':
        # All consumers must opt in through their own audited integration. A
        # JSON capabilities declaration or enabled=false does not erase data.
        for i,r in enumerate(_rules(plan)):
            cp=r.get('checkpoint') or {};tid=cp.get('turn_id')
            index=next((n for n,t in enumerate(plan['turns']) if t['turn_id']==tid),None)
            add('status_rules.rules[%d]'%i,'status_rules_consumer_pending','状态规则及其恢复域尚未接入执行器，禁止忽略后推进',index)
            if version in (VERSION2,VERSION3):
                for c,path in _nodes(r.get('condition'),'status_rules.rules[%d].condition'%i):
                    if c.get('op') in PARTY_OPS:add(path+'.op','party_result_consumer_pending','退场/实际补位/阵容结果未接入生产执行器',index)
                    if version==VERSION3:
                        from enemy_outcomes import OPS as OUTCOME_OPS
                        if c.get('op') in OUTCOME_OPS:add(path+'.op','enemy_outcome_consumer_pending','敌方行动结果/图标外观新条件未接入生产消费者',index)
        if ext is None or not _rules(plan):add('status_rules','status_rules_pending','已声明状态扩展，内容仍待确认')
        return rows
    if layer!='configuration':return []
    if ext is None:add('status_rules','status_rules_pending','状态规则仍待填写');return rows
    binding=ext.get('plan_binding') or {}
    for k,v in [('plan_id',plan['plan_id']),('revision',plan.get('revision')),('semantic_sha256',context_digest(plan))]:
        if binding.get(k)!=v:add('status_rules.plan_binding.'+k,'status_plan_binding','规则必须明确绑定当前计划版本，旧绑定不自动刷新')
    if not ext['rules']:add('status_rules.rules','status_rules_pending','未配置规则；不等于条件全部通过')
    actions={a['action_id']:a for t in plan['turns'] for k in ('regular_actions','sl_actions') for a in (t.get(k) or [])}
    groups={g['group_id'] for t in plan['turns'] for g in t['groups']}
    members={m['party_member_id'] for m in plan['party']}
    for i,r in enumerate(ext['rules']):
        path='status_rules.rules[%d]'%i;cp=r.get('checkpoint') or {};event=cp.get('event') or {}
        index=next((n for n,t in enumerate(plan['turns']) if t['turn_id']==cp.get('turn_id')),None)
        def pending(key,message='状态规则字段待确认'):
            add(path+'.'+key,'status_field_pending',message,index)
        if not r.get('rule_id'):pending('rule_id')
        if r.get('enabled') is None:pending('enabled')
        if r.get('enabled') is False:continue
        for k in ('checkpoint_id','turn_id','wave','battle_turn','phase'):
            if cp.get(k) is None:pending('checkpoint.'+k)
        if index is None:pending('checkpoint.turn_id','事件回合尚未绑定计划turn_id')
        elif cp.get('wave')!=plan['turns'][index]['wave'] or cp.get('battle_turn')!=plan['turns'][index].get('battle_turn',plan['turns'][index]['turn']):
            pending('checkpoint.wave','检查点Wave/现场回合与对应计划项不一致')
        if event.get('kind') not in EVENT_PHASES:pending('checkpoint.event.kind','未知或未支持的事件类型')
        elif cp.get('phase')!=EVENT_PHASES[event['kind']]:pending('checkpoint.phase','Break结算、敌方动作、攻击结束与下个我方回合不可混用')
        turn_actions={} if index is None else {a['action_id']:a for k in ('regular_actions','sl_actions') for a in (plan['turns'][index].get(k) or [])}
        if event.get('kind')=='after_skill_effect' and (event.get('action_ref') not in turn_actions or turn_actions.get(event.get('action_ref'),{}).get('kind')!='skill'):
            pending('checkpoint.event.action_ref','技能检查点需明确技能动作引用')
        target=r.get('target') or {}
        if target.get('side') is None:pending('target.side')
        if target.get('role_ref') is None or target.get('side')=='ally' and target.get('role_ref') not in members:
            pending('target.role_ref','目标使用逻辑角色身份，不能用当前站位代替')
        nodes=list(_nodes(r.get('condition'),path+'.condition'))
        if not nodes:pending('condition')
        for c,cpath in nodes:
            def issue(key,msg):add(cpath+'.'+key,'status_condition_pending',msg,index)
            op=c.get('op');s=c.get('state') or {}
            if not c.get('condition_id'):issue('condition_id','条件ID待确认')
            from party_results import configuration_issues
            from enemy_outcomes import OPS as OUTCOME_OPS, configuration_issues as outcome_issues
            if version==VERSION3 and op in OUTCOME_OPS:
                for key,msg in outcome_issues(plan,r,c):
                    if key.startswith('^'):add(path+'.'+key[1:],'status_condition_pending',msg,index)
                    else:issue(key,msg)
            elif op in PARTY_OPS and version in (VERSION2,VERSION3):
                for key,msg in configuration_issues(c,members):issue(key,msg)
                cause=c.get('cause') or {}
                if cause.get('mode')=='specified_event':
                    for key,event_key in [('enemy_ref','actor_enemy_ref'),('action_ref','enemy_action_ref')]:
                        if not event.get(event_key) or event[event_key]!=cause.get(key):issue('cause.'+key,'指定退场原因须与检查点敌方动作一致')
            elif op not in OPS:issue('op','未知状态条件保留草稿，不执行')
            elif op in ('all','any'):
                if not c.get('children'):issue('children','空all/any不能当作通过')
            elif op=='effect_succeeded':
                if not c.get('effect_ref'):issue('effect_ref','必须逐个指定效果，不以无MISS代表成功')
            else:
                if s.get('kind') not in ('definition','type'):issue('state','状态候选仍需选择；图标不是Buff实例')
                for key in ('provider','region','catalog_revision'):
                    if not s.get(key):issue('state.'+key,'状态资料引用/版本待确认')
                if s.get('kind')=='definition' and not s.get('definition_id'):issue('state.definition_id','精确状态ID待确认')
                if s.get('kind')=='type' and not s.get('state_type'):issue('state.state_type','状态类型待确认')
            if op in ('compare_stacks','compare_value') and (c.get('compare') is None or c.get('value') is None):issue('value','层数/数值比较符和值待确认')
            if op=='not_increased' and c.get('metric') is None:issue('metric','需明确层数还是数值未增加')
        req=r.get('requirements') or {}
        for key in ('max_age_ms','min_frames','coverage','settled_required','decision_deadline_ms'):
            if req.get(key) is None:pending('requirements.'+key)
        if req.get('min_frames') is not None and req['min_frames']<1:pending('requirements.min_frames','稳定帧数量至少为1，不表示重复遮挡会变可靠')
        if req.get('settled_required') is False:pending('requirements.settled_required','本版需明确相关事件已结算')
        if any(c.get('op') in ('retained','not_added','not_increased','member_retired','member_entered_front','member_not_retired') for c,_ in nodes):
            for key in ('baseline_checkpoint_id','baseline_max_age_ms'):
                if req.get(key) is None:pending('requirements.'+key,'时序比较须明确基线检查点和有效期')
        branches=r.get('branches') or {}
        if branches.get('pass') not in ('continue','stop','pause'):pending('branches.pass')
        if branches.get('fail') not in ('configured_sl','pause','stop'):pending('branches.fail')
        if branches.get('unknown')!='pause':pending('branches.unknown','未知仅暂停，不能转为SL或继续')
        if branches.get('fail')=='configured_sl':
            rec=r.get('recovery') or {};perturb=rec.get('perturbation') or {};budget=rec.get('budget') or {}
            if rec.get('domain') not in DOMAINS:pending('recovery.domain','技能/攻击/Break/敌方行动恢复域必须单独确认')
            for key in ('checkpoint_ref','max_elapsed_ms','already_effective_action_refs','retained_state_refs','replay_action_refs'):
                if rec.get(key) is None:pending('recovery.'+key)
            if rec.get('window_status')!='verified' or not rec.get('window_evidence_ref'):
                pending('recovery.window_status','恢复窗口未证实，不能承诺可回退')
            if perturb.get('kind') not in ('configured_actions','retry_card_group','repeat_event'):pending('recovery.perturbation.kind')
            if perturb.get('kind')=='retry_card_group' and rec.get('domain')!='after_player_attack':
                pending('recovery.perturbation.kind','卡组重试不能充当敌方行动或Break事件重放')
            for key,allowed in [('replay_action_refs',actions),('already_effective_action_refs',actions)]:
                if any(x not in allowed for x in (rec.get(key) or [])):pending('recovery.'+key,'恢复动作引用不存在，不继承其他计划SL')
            if perturb.get('kind')=='configured_actions' and not perturb.get('action_refs'):pending('recovery.perturbation.action_refs')
            if perturb.get('kind')=='retry_card_group' and not perturb.get('group_refs'):pending('recovery.perturbation.group_refs')
            if any(x not in actions for x in (perturb.get('action_refs') or [])):pending('recovery.perturbation.action_refs','扰动技能必须由玩家明确配置')
            if version==VERSION3 and perturb.get('kind')=='configured_actions':
                sl_actions=None if index is None else plan['turns'][index].get('sl_actions')
                selected=None if sl_actions is None else {a['action_id'] for a in sl_actions}
                if selected is None or any(x not in selected for x in (perturb.get('action_refs') or [])):
                    pending('recovery.perturbation.action_refs','新规则SL只能引用当前回合已保存的sl_actions，未选则待确认')
            if any(x not in groups for x in (perturb.get('group_refs') or [])):pending('recovery.perturbation.group_refs','扰动卡组引用不存在')
            if budget.get('mode') not in ('limited','unlimited'):pending('recovery.budget.mode','状态SL预算不能继承缺卡的无限设置')
            if budget.get('mode')=='limited' and budget.get('limit') is None:pending('recovery.budget.limit')
            if budget.get('mode')=='unlimited' and budget.get('limit') is not None:pending('recovery.budget.limit','明确不限须保存null，不能同时有次数')
            if budget.get('same_result_limit') is None:pending('recovery.budget.same_result_limit','相同结果重复时的停止预算待确认')
    return rows


def extension_contract(plan):
    if 'status_rules' not in plan:return None
    return dict(schema_version=(plan.get('status_rules') or {}).get('schema_version',VERSION),plan_extension=deepcopy(plan['status_rules']),
        configuration_pending=diagnostics(plan,'configuration'),executor_support='unsupported',
        evaluation='offline_only',live_validation=False,device_dispatch=False)


def combine(values,operator='all'):
    """Three-valued all/any; an empty required set is unknown, never vacuous pass."""
    if not values or any(v not in ('pass','fail','unknown') for v in values):return 'unknown'
    if operator=='all':return 'fail' if 'fail' in values else 'unknown' if 'unknown' in values else 'pass'
    if operator=='any':return 'pass' if 'pass' in values else 'unknown' if 'unknown' in values else 'fail'
    return 'unknown'


def _selector_key(state):
    if not isinstance(state,dict):return None
    base=tuple(state.get(k) for k in ('kind','provider','region','catalog_revision'))
    if any(v is None for v in base):return None
    if state['kind']=='definition' and type(state.get('definition_id')) is int and state['definition_id']>0:
        return base+(state['definition_id'],)
    if state['kind']=='type' and state.get('state_type'):return base+(state['state_type'],)
    return None


def _evidence_schema_errors(evidence):
    key='3' if isinstance(evidence,dict) and evidence.get('schema_version')=='automata-status-evidence-3' else '2' if isinstance(evidence,dict) and evidence.get('schema_version')=='automata-status-evidence-2' else '1'
    s=json.loads((Path(__file__).parent/('schemas/status-evidence-'+key+'.schema.json')).read_text(encoding='utf-8'))
    return _schema_errors(evidence,s,'evidence',s)


def evaluate_rule(plan,rule_id,evidence,baseline=None,now_ms=None,clock=None,mode='candidate',context=None):
    """Pure event/condition evaluation. Only explicit offline fixtures can pass.

    Future 01/03 adapters must perform independent field trust/lineage checking;
    this API cannot promote an input's verified=true or invoke recovery/close.
    """
    from script_input import digest
    result=dict(schema_version='automata-status-check-result-1',rule_id=rule_id,outcome='unknown',conditions=[],reasons=[],
        evidence_scope='offline_fixture' if mode=='offline_fixture' else 'unverified_candidate',
        execution_eligible=False,device_dispatch=False,mechanism_attribution='not_inferred')
    def unknown(reason):result['reasons'].append(reason);return result
    if mode!='offline_fixture':return unknown('live_evidence_validator_not_implemented')
    if not isinstance(plan,dict):return unknown('plan_required')
    if diagnostics(plan,'structure'):return unknown('status_rules_schema_invalid')
    rules=[r for r in _rules(plan) if r.get('rule_id')==rule_id]
    if len(rules)!=1:return unknown('rule_binding_unknown')
    r=rules[0];cp=r.get('checkpoint') or {};event=cp.get('event') or {};req=r.get('requirements') or {}
    if r.get('enabled') is not True:return unknown('rule_not_enabled')
    binding=(plan.get('status_rules') or {}).get('plan_binding') or {}
    if binding!=dict(plan_id=plan['plan_id'],revision=plan.get('revision'),semantic_sha256=context_digest(plan)):
        return unknown('rule_plan_binding_stale')
    if _evidence_schema_errors(evidence):return unknown('evidence_schema_invalid')
    version=plan['status_rules']['schema_version']
    if evidence['schema_version']!=('automata-status-evidence-3' if version==VERSION3 else 'automata-status-evidence-2' if version==VERSION2 else 'automata-status-evidence-1'):
        return unknown('evidence_contract_version_mismatch')
    b=evidence['binding'];target=evidence['target'];sampling=evidence['sampling'];wanted=r.get('target') or {}
    if version in (VERSION2,VERSION3):
        if not isinstance(context,dict) or any(context.get(k) is None or context[k]!=b.get(k) for k in
            ('plan_sha256','attempt_id','collector_generation','identity_generation','event_id')):
            return unknown('current_event_context_required_or_changed')
        entity_bindings=context.get('party_entities')
        if not isinstance(entity_bindings,dict) or any(entity_bindings.get(row.get('member_ref'))!=row.get('entity_id') or not row.get('entity_id') for row in (evidence.get('party_entities') or [])):
            return unknown('current_party_entity_binding_mismatch')
        if b.get('actor_enemy_ref') and (context.get('enemy_entities') or {}).get(b['actor_enemy_ref'])!=b.get('actor_enemy_entity_id'):
            return unknown('current_enemy_actor_entity_mismatch')
        if b.get('victim_ref') and entity_bindings.get(b['victim_ref'])!=b.get('victim_entity_id'):
            return unknown('current_victim_entity_mismatch')
    expected=dict(plan_sha256=digest(plan),plan_id=plan['plan_id'],revision=plan.get('revision'),
        checkpoint_id=cp.get('checkpoint_id'),turn_id=cp.get('turn_id'),wave=cp.get('wave'),
        battle_turn=cp.get('battle_turn'),phase=cp.get('phase'),event_kind=event.get('kind'))
    if any(v is None or b.get(k)!=v for k,v in expected.items()):return unknown('checkpoint_event_binding_mismatch')
    if EVENT_PHASES.get(event.get('kind'))!=cp.get('phase'):return unknown('event_phase_mismatch')
    turns=[t for t in plan['turns'] if t['turn_id']==cp.get('turn_id')]
    if len(turns)!=1 or turns[0]['wave']!=cp.get('wave') or turns[0].get('battle_turn',turns[0]['turn'])!=cp.get('battle_turn'):
        return unknown('checkpoint_plan_turn_mismatch')
    if event.get('kind')=='after_skill_effect':
        actions=[a for k in ('regular_actions','sl_actions') for a in (turns[0].get(k) or [])]
        if not any(a['action_id']==event.get('action_ref') and a.get('kind')=='skill' for a in actions):
            return unknown('checkpoint_skill_not_in_turn')
    if not all(b.get(k) for k in ('event_id','attempt_id','collector_generation')) or type(b.get('identity_generation')) is not int:
        return unknown('attempt_or_generation_unknown')
    required_event={'after_skill_effect':'operation_id','after_player_attack':'attack_id',
        'after_break_trigger':'break_id','after_enemy_action':'enemy_action_id'}.get(event.get('kind'))
    if required_event and not b.get(required_event):return unknown('event_operation_unknown')
    for key in ('operation_id','action_ref','attack_id','break_id','enemy_action_id','actor_enemy_ref','victim_ref','enemy_action_ref'):
        if event.get(key) is not None and event[key]!=b.get(key):return unknown('event_operation_mismatch')
    if event.get('kind')=='after_skill_effect' and not event.get('action_ref'):return unknown('skill_action_unknown')
    if not target.get('entity_id') or any(wanted.get(k) is None or target.get(k)!=wanted[k] for k in ('side','role_ref')):
        return unknown('target_entity_unbound')
    if wanted.get('entity_ref') is not None and wanted['entity_ref']!=target['entity_id']:return unknown('target_entity_changed')
    if version==VERSION3:
        mapping=(context or {}).get('enemy_entities' if target['side']=='enemy' else 'party_entities') or {}
        if mapping.get(target['role_ref'])!=target['entity_id']:return unknown('current_target_entity_mismatch')
    evidence_clock=evidence['clock']
    if not isinstance(clock,dict) or not all(clock.get(k) for k in ('host_id','boot_id','domain')) or clock.get('unit')!='ms' or evidence_clock!=clock:
        return unknown('clock_domain_mismatch')
    age=req.get('max_age_ms');stamp=sampling.get('captured_ms');published=sampling.get('published_ms')
    if not _finite(now_ms) or not _finite(stamp) or not _finite(published) or not _finite(age) or not 0<=now_ms-stamp<=age or not stamp<=published<=now_ms:
        return unknown('evidence_stale_future_or_incomplete_clock')
    event_ms=b.get('event_ms')
    if not _finite(event_ms) or event_ms>stamp or not _finite(req.get('decision_deadline_ms')) or not 0<=now_ms-event_ms<=req['decision_deadline_ms']:
        return unknown('decision_window_expired_or_event_time_unknown')
    sha=sampling.get('frame_sha256') or '';roi=sampling.get('roi')
    if not all(sampling.get(k) for k in ('frame_id','algorithm_revision','evidence_id')) or len(sha)!=64 or any(c not in '0123456789abcdefABCDEF' for c in sha) or not isinstance(roi,list) or len(roi)!=4 or any(type(x) is not int or x<0 for x in roi) or roi[2]<1 or roi[3]<1:
        return unknown('frame_roi_or_algorithm_evidence_missing')
    if type(req.get('min_frames')) is not int or req['min_frames']<1 or type(sampling.get('stable_frames')) is not int or sampling['stable_frames']<req['min_frames']:
        return unknown('visibility_time_coverage_insufficient')
    if req.get('settled_required') is not True or sampling.get('settled') is not True:return unknown('event_not_reliably_settled')
    if req.get('coverage') not in ('complete','partial'):return unknown('visibility_requirement_pending')
    def complete(e):return e['sampling'].get('coverage')=='complete'
    if req['coverage']=='complete' and not complete(evidence):return unknown('target_region_not_completely_visible')
    needs_baseline=any(c.get('op') in ('retained','not_added','not_increased','member_retired','member_entered_front','member_not_retired') for c,_ in _nodes(r.get('condition'),'condition'))
    if needs_baseline:
        if not isinstance(baseline,dict) or _evidence_schema_errors(baseline):return unknown('baseline_missing')
        if baseline.get('schema_version')!=evidence['schema_version']:return unknown('baseline_contract_version_mismatch')
        bb=baseline['binding'];bs=baseline['sampling']
        keys=('plan_sha256','plan_id','revision','attempt_id','collector_generation','identity_generation')
        if any(bb.get(k)!=b.get(k) for k in keys) or baseline['target']!=target or baseline['clock']!=clock:
            return unknown('baseline_entity_attempt_or_generation_changed')
        if not req.get('baseline_checkpoint_id') or bb.get('checkpoint_id')!=req['baseline_checkpoint_id']:
            return unknown('baseline_checkpoint_mismatch')
        if not _finite(bs.get('captured_ms')) or not _finite(req.get('baseline_max_age_ms')) or not 0<=now_ms-bs['captured_ms']<=req['baseline_max_age_ms'] or bs['captured_ms']>event_ms:
            return unknown('baseline_stale_or_reordered')
        if bs.get('settled') is not True or not bs.get('frame_id') or not bs.get('frame_sha256') or not bs.get('evidence_id'):
            return unknown('baseline_evidence_incomplete')
        if not complete(baseline):return unknown('baseline_region_not_completely_visible')
        if not _finite(bs.get('published_ms')) or not bs['captured_ms']<=bs['published_ms']<=now_ms or not bs.get('algorithm_revision') or not isinstance(bs.get('roi'),list) or len(bs['roi'])!=4 or len(bs['frame_sha256'])!=64:
            return unknown('baseline_frame_provenance_incomplete')
    def facts(e,c):
        values=[f for f in e['facts'] if f.get('condition_id')==c.get('condition_id')]
        if c.get('op')=='effect_succeeded':
            values=[f for f in values if c.get('effect_ref') and f.get('effect_ref')==c['effect_ref'] and f.get('proof_kind')=='effect_outcome']
        else:
            key=_selector_key(c.get('state'))
            values=[f for f in values if key is not None and _selector_key(f.get('state_ref'))==key and f.get('proof_kind') in ('state_instance','complete_search')]
        if not values:return None,'missing_or_ambiguous_state_or_effect'
        signatures={json.dumps({k:f.get(k) for k in ('presence','effect_result','instance_ids','stacks','value')},sort_keys=True) for f in values}
        if len(signatures)!=1:return None,'conflicting_evidence'
        f=values[0]
        if f.get('presence')=='absent' and f.get('instance_ids'):
            return None,'conflicting_presence_and_instance_evidence'
        if f.get('presence')=='absent' and (not complete(e) or f.get('proof_kind')!='complete_search'):
            return None,'absence_not_reliably_observed'
        return f,None
    def evaluate(c):
        if not isinstance(c,dict) or not c.get('condition_id'):return 'unknown'
        op=c.get('op');reason=None
        if op in ('all','any'):
            value=combine([evaluate(child) for child in (c.get('children') or [])],op)
        elif version==VERSION3 and op in OUTCOME_OPS:
            from enemy_outcomes import evaluate as evaluate_outcome
            value,reason=evaluate_outcome(plan,r,c,evidence,baseline,context)
        elif version in (VERSION2,VERSION3) and op in PARTY_OPS:
            from party_results import evaluate as evaluate_party
            value,reason=evaluate_party(c,evidence,baseline)
        elif op not in OPS:value='unknown';reason='unsupported_condition'
        else:
            f,reason=facts(evidence,c);value='unknown'
            if f is not None:
                presence=f.get('presence')
                if op=='effect_succeeded':value={'success':'pass','failure':'fail'}.get(f.get('effect_result'),'unknown')
                elif op in ('present','absent'):
                    value=({'present':'pass','absent':'fail'} if op=='present' else {'present':'fail','absent':'pass'}).get(presence,'unknown')
                elif op in ('retained','not_added','not_increased'):
                    old,reason=facts(baseline,c)
                    if old is not None:
                        if old.get('presence') not in ('present','absent') or presence not in ('present','absent'):
                            result['conditions'].append(dict(condition_id=c['condition_id'],outcome='unknown',reason='baseline_or_current_presence_unknown'))
                            return 'unknown'
                        if op in ('not_added','not_increased') and not complete(evidence):
                            result['conditions'].append(dict(condition_id=c['condition_id'],outcome='unknown',reason='negative_change_coverage_incomplete'))
                            return 'unknown'
                        if op=='not_increased':
                            metric=c.get('metric');left=f.get(metric);right=old.get(metric)
                            if metric in ('stacks','value') and _finite(left) and _finite(right):value='pass' if left<=right else 'fail'
                        else:
                            old_ids=old.get('instance_ids');new_ids=f.get('instance_ids')
                            if old.get('presence')=='absent':old_ids=[]
                            if presence=='absent':new_ids=[]
                            if old.get('presence')=='present' and not old_ids or presence=='present' and not new_ids:
                                result['conditions'].append(dict(condition_id=c['condition_id'],outcome='unknown',reason='state_instance_identity_unknown'))
                                return 'unknown'
                            if isinstance(old_ids,list) and isinstance(new_ids,list):
                                requested=(c.get('state') or {}).get('instance_ref')
                                old_set=set(old_ids);new_set=set(new_ids)
                                if op=='retained' and requested and requested not in old_set:value='unknown';reason='required_instance_not_in_baseline'
                                elif op=='retained' and not old_set:value='unknown';reason='no_required_baseline_instance'
                                else:
                                    missing=bool(({requested} if requested else old_set)-new_set) if op=='retained' else bool(new_set-old_set)
                                    value='pass' if not missing else 'fail' if complete(evidence) else 'unknown'
                elif op in ('compare_stacks','compare_value'):
                    observed=f.get('stacks' if op=='compare_stacks' else 'value');wanted_value=c.get('value')
                    if presence in ('present','absent') and _finite(observed) and _finite(wanted_value):
                        choices={'eq':observed==wanted_value,'ne':observed!=wanted_value,'lt':observed<wanted_value,
                            'lte':observed<=wanted_value,'gt':observed>wanted_value,'gte':observed>=wanted_value}
                        if c.get('compare') in choices:value='pass' if choices[c['compare']] else 'fail'
        result['conditions'].append(dict(condition_id=c['condition_id'],outcome=value,reason=reason))
        return value
    result['outcome']=evaluate(r.get('condition'))
    result.update(binding=deepcopy(b),target=deepcopy(target),clock=deepcopy(clock),evidence_id=sampling['evidence_id'])
    result['gate_binding']={k:b[k] for k in GATE_KEYS}
    return result


def checkpoint_gate(required_check_ids,required_results,binding=None):
    """Caller supplies *all current-stage required* checks, including old ones.

    Passes never erase a fail. Missing, conflicting or unverified checks block.
    This is a pure result gate, not a stage cursor or execution controller.
    """
    checked={};reasons=[]
    if not isinstance(binding,dict) or any(binding.get(k) is None for k in GATE_KEYS):
        return dict(outcome='unknown',required_checks={},reasons=['current_checkpoint_context_required'],
                    may_advance_offline=False,execution_eligible=False,device_dispatch=False)
    if not isinstance(required_check_ids,list) or not required_check_ids or any(not isinstance(x,str) or not x for x in required_check_ids) or len(set(required_check_ids))!=len(required_check_ids) or not isinstance(required_results,list):
        return dict(outcome='unknown',required_checks={},reasons=['required_check_set_missing_or_duplicate'],
                    may_advance_offline=False,execution_eligible=False,device_dispatch=False)
    for result in required_results:
        if not isinstance(result,dict):reasons.append('invalid_required_check');continue
        key=result.get('check_id') or result.get('rule_id')
        if not key:reasons.append('required_check_identity_missing');continue
        if key not in required_check_ids:continue
        value=result.get('outcome','unknown')
        if result.get('evidence_scope')!='offline_fixture':value='unknown'
        if result.get('gate_binding')!=binding:value='unknown';reasons.append('check_context_mismatch:'+key)
        if key in checked and checked[key]!=value:checked[key]='unknown';reasons.append('conflicting_check:'+key)
        elif key not in checked:checked[key]=value
    for key in required_check_ids:
        if key not in checked:checked[key]='unknown';reasons.append('required_check_missing:'+key)
    outcome=combine(list(checked.values()),'all')
    return dict(outcome=outcome,required_checks=checked,reasons=reasons,
                may_advance_offline=outcome=='pass',execution_eligible=False,device_dispatch=False)


def required_checks(plan,turn_id,event_kind,group_id=None,checkpoint_id=None,action_ref=None):
    """Independent requirements for one event, not a result or a stage advance."""
    turns=[t for t in plan['turns'] if t['turn_id']==turn_id]
    if len(turns)!=1 or event_kind not in EVENT_PHASES:return ['checkpoint_binding_pending']
    turn=turns[0];ids=[]
    for i,r in enumerate(_rules(plan)):
        cp=r.get('checkpoint') or {};event=cp.get('event') or {}
        if r.get('enabled') is False:continue
        if cp.get('turn_id') not in (None,turn_id) or event.get('kind') not in (None,event_kind):continue
        if checkpoint_id is not None and cp.get('checkpoint_id') not in (None,checkpoint_id):continue
        if action_ref is not None and event.get('action_ref') not in (None,action_ref):continue
        ids.append(r.get('rule_id') or 'pending_status_rule_%d'%i)
    if event_kind=='after_skill_effect' and checkpoint_id is None and action_ref is None and len(ids)>1:
        ids.append('skill_checkpoint_binding_pending')
    if event_kind in ('after_player_attack','after_break_trigger'):
        if turn['result_requirements'].get('require_break') is True:ids.append('break:'+turn_id)
        elif turn['result_requirements'].get('require_break') is None:ids.append('break_requirement_pending:'+turn_id)
    if event_kind=='after_player_attack':
        ids+=['attack_end:'+turn_id,'extra_resolution:'+turn_id]
        groups=[g for g in turn['groups'] if g['group_id']==group_id]
        if len(groups)!=1:ids.append('attack_group_binding_pending')
        else:
            if len(groups[0]['attack_sequence'])!=3:ids.append('attack_sequence_pending:'+group_id)
            for i,c in enumerate(groups[0]['attack_sequence']):
                if c['card_kind']=='normal' and c.get('require_critical') is True:ids.append('critical:%s:%d'%(group_id,i))
                elif c['card_kind']=='normal' and c.get('require_critical') is None:ids.append('critical_pending:%s:%d'%(group_id,i))
    return ids


def recovery_preview(plan,rule_id,decision,context,mode='candidate'):
    """Review only this rule's recovery domain. Never imports card RetryCursor."""
    from script_input import digest
    out=dict(status='blocked',reasons=[],proposal=None,device_dispatch=False,execution_eligible=False)
    def block(reason):out['reasons'].append(reason);return out
    if mode!='offline_fixture':return block('live_recovery_validator_not_implemented')
    if not isinstance(plan,dict) or not isinstance(decision,dict) or not isinstance(context,dict):return block('recovery_inputs_pending')
    if diagnostics(plan,'structure'):return block('status_rules_schema_invalid')
    rules=[r for r in _rules(plan) if r.get('rule_id')==rule_id]
    if len(rules)!=1:return block('rule_unknown')
    r=rules[0];rec=r.get('recovery') or {};budget=rec.get('budget') or {};p=rec.get('perturbation') or {}
    if r.get('enabled') is not True or (r.get('branches') or {}).get('fail')!='configured_sl':return block('configured_sl_branch_not_enabled')
    if decision.get('outcome')!='fail' or decision.get('rule_id')!=rule_id or decision.get('evidence_scope')!='offline_fixture':
        return block('confirmed_failure_required')
    db=decision.get('binding') or {}
    if any(db.get(k) is None or db[k]!=context.get(k) for k in ('plan_sha256','attempt_id','collector_generation','identity_generation')):
        return block('failure_evidence_context_changed')
    if context.get('plan_sha256')!=digest(plan) or context.get('rule_id')!=rule_id or not context.get('attempt_id'):
        return block('recovery_context_unbound')
    if context.get('trigger_checkpoint_id')!=db.get('checkpoint_id') or context.get('failure_evidence_id')!=decision.get('evidence_id') or not context.get('target_entity_id') or context['target_entity_id']!=(decision.get('target') or {}).get('entity_id'):
        return block('recovery_failure_or_target_binding_mismatch')
    if context.get('event_id')!=db.get('event_id'):return block('recovery_trigger_event_mismatch')
    if rec.get('domain') not in DOMAINS or not rec.get('checkpoint_ref') or context.get('domain')!=rec.get('domain') or context.get('checkpoint_ref')!=rec.get('checkpoint_ref'):
        return block('recovery_domain_or_checkpoint_mismatch')
    if rec.get('window_status')!='verified' or not rec.get('window_evidence_ref') or context.get('recoverable') is not True:
        return block('recovery_window_unverified_or_unavailable')
    if not _finite(context.get('elapsed_ms')) or not _finite(rec.get('max_elapsed_ms')) or not 0<=context['elapsed_ms']<=rec['max_elapsed_ms']:
        return block('recovery_window_expired')
    if context.get('clock')!=decision.get('clock') or not _finite(context.get('now_ms')) or not _finite(db.get('event_ms')) or context['now_ms']-db['event_ms']!=context['elapsed_ms']:
        return block('recovery_clock_or_event_time_mismatch')
    used=context.get('attempts_used');same=context.get('same_result_count')
    if type(used) is not int or used<0 or type(same) is not int or same<0:return block('retry_counters_unknown')
    if budget.get('mode')=='pending' or budget.get('mode') is None:return block('retry_budget_pending')
    if budget.get('mode') not in ('limited','unlimited'):return block('retry_budget_unsupported')
    if budget.get('mode')=='limited' and (type(budget.get('limit')) is not int or used>=budget['limit']):return block('retry_budget_exhausted')
    if budget.get('mode')=='unlimited' and budget.get('limit') is not None:return block('contradictory_retry_budget')
    if type(budget.get('same_result_limit')) is not int or same>=budget['same_result_limit']:return block('same_result_stop_or_pending_budget')
    if any(rec.get(k) is None for k in ('already_effective_action_refs','retained_state_refs','replay_action_refs')):
        return block('preserved_effects_or_progress_unknown')
    if p.get('kind')=='retry_card_group' and rec.get('domain')!='after_player_attack':return block('enemy_event_is_not_card_retry')
    if p.get('kind') not in ('configured_actions','retry_card_group','repeat_event'):return block('perturbation_pending_or_unsupported')
    if p.get('kind')=='configured_actions' and not p.get('action_refs'):return block('perturbation_actions_pending')
    if p.get('kind')=='retry_card_group' and not p.get('group_refs'):return block('perturbation_groups_pending')
    applied=context.get('applied_action_refs')
    if not isinstance(applied,list):return block('applied_action_progress_unknown')
    actions={a['action_id'] for t in plan['turns'] for k in ('regular_actions','sl_actions') for a in (t.get(k) or [])}
    groups={g['group_id'] for t in plan['turns'] for g in t['groups']}
    refs=(rec.get('replay_action_refs') or [])+(rec.get('already_effective_action_refs') or [])+(p.get('action_refs') or [])
    if any(x not in actions for x in refs) or any(x not in groups for x in (p.get('group_refs') or [])):
        return block('recovery_action_or_group_reference_unknown')
    if set(rec['already_effective_action_refs'])-set(applied):return block('applied_action_progress_incomplete')
    requested=(rec.get('replay_action_refs') or [])+(p.get('action_refs') or [])
    if set(requested)&(set(applied)|set(rec['already_effective_action_refs'])):return block('already_effective_action_would_repeat')
    if context.get('stopped') is not False:return block('stop_or_stop_state_unknown')
    out.update(status='offline_proposal_only',proposal=dict(domain=rec['domain'],checkpoint_ref=rec['checkpoint_ref'],
        perturbation=deepcopy(p),replay_action_refs=deepcopy(rec['replay_action_refs']),
        retained_state_refs=deepcopy(rec['retained_state_refs']),repeat_changes_result=rec.get('repeat_changes_result')))
    return out
