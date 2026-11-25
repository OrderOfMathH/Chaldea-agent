"""05 state rule editing transactions on the actual 02 contract. No runtime."""
from copy import deepcopy
import json
from pathlib import Path
import uuid
from turn_plan import validate
from status_rules import VERSION,VERSION2,OPS
from party_results import OPS as PARTY_OPS


def blank_rule(plan,index):
    # Reuse the official pending template, never inherit a battle's SL setup.
    template=json.loads((Path(__file__).parent/'plans/status-rule-drafts/case-a.json').read_text(encoding='utf-8'))
    rule=deepcopy(template['status_rules']['rules'][0]);ident='rule-'+uuid.uuid4().hex
    rule.update(rule_id=ident,intent='新状态条件（待确认）')
    t=plan['turns'][index];rule['checkpoint'].update(turn_id=t['turn_id'],wave=None if t.get('wave_confirmed') is False else t['wave'],battle_turn=t.get('battle_turn'))
    rule['condition'].update(condition_id=ident+'-condition',op=None)
    return rule


def store_rule(plan,rule,index=None):
    p=deepcopy(plan)
    if p.get('plan_id')=='alice-max-t1-test-1.0':raise ValueError('冻结原有珠T1不追加状态条件；请先新建独立剧本。')
    if 'status_rules' not in p:p['status_rules']=dict(schema_version=VERSION,plan_binding=None,rules=[])
    if not isinstance(p['status_rules'],dict):raise ValueError('原状态扩展为待确认；不覆盖，请先明确修复。')
    def walk(node):
        if isinstance(node,dict):
            yield node
            for n in node.get('children') or []:
                for child in walk(n):yield child
    previous=p['status_rules']['rules'][index] if index is not None else {}
    old_party=[n for n in walk(previous.get('condition')) if n.get('op') in PARTY_OPS]
    if p['status_rules']['schema_version']!=VERSION2 and any(n.get('op') in PARTY_OPS and n not in old_party for n in walk(rule.get('condition'))):
        raise ValueError('退场/实际补位条件须先明确升级到v2；不会在保存时自动升级。')
    rows=p['status_rules']['rules']
    if index is None:rows.append(deepcopy(rule))
    else:rows[index]=deepcopy(rule)
    validate(p);return p


def remove_rule(plan,index):
    p=deepcopy(plan);rule=p['status_rules']['rules'][index];ident=rule.get('rule_id')
    refs=['enemy_targets.selections[%d].scope.rule_ref'%i for i,s in enumerate((p.get('enemy_targets') or {}).get('selections',[])) if (s.get('scope') or {}).get('rule_ref')==ident]
    cp=(rule.get('checkpoint') or {}).get('checkpoint_id')
    for i,r in enumerate(p['status_rules']['rules']):
        if i==index or not cp:continue
        if (r.get('requirements') or {}).get('baseline_checkpoint_id')==cp:refs.append('status_rules.rules[%d].requirements.baseline_checkpoint_id'%i)
        if (r.get('recovery') or {}).get('checkpoint_ref')==cp:refs.append('status_rules.rules[%d].recovery.checkpoint_ref'%i)
    if refs:raise ValueError('规则仍被引用，请先修复：\n'+'\n'.join(refs))
    del p['status_rules']['rules'][index];validate(p);return p


def at(data,path):
    value=data
    for key in path:
        if not isinstance(value,dict):return None
        value=value.get(key)
    return value


def put(data,path,value):
    node=data
    for key in path[:-1]:
        if not isinstance(node.get(key),dict):node[key]={}
        node=node[key]
    node[path[-1]]=value


LABELS={'rule_id':'规则ID','enabled':'启用','intent':'玩家意图','checkpoint_id':'检查点ID','turn_id':'计划回合ID',
 'wave':'Wave','battle_turn':'现场回合（可待确认）','phase':'结算阶段','kind':'类型','action_ref':'关联动作',
 'operation_id':'运行操作ID','skill_ref':'技能资料','attack_id':'运行攻击ID','break_id':'Break事件ID',
 'enemy_action_id':'敌方操作ID','actor_enemy_ref':'敌方行动者','victim_ref':'受击我方角色','enemy_action_ref':'敌方动作引用',
 'side':'对象阵营','role_ref':'逻辑角色/敌人','entity_ref':'运行实体（待证据）','condition_id':'条件ID','op':'条件类型',
 'effect_ref':'精确效果条目','metric':'比较指标','compare':'比较方式','value':'比较数值','member_ref':'指定我方角色',
 'slot':'指定前排槽','slot_policy':'槽位要求','entry_kind':'上场过程','lineup_mode':'最终阵容要求','expected_members':'最终阵容名单（复杂项只读）',
 'mode':'方式','enemy_ref':'逻辑敌人','provider':'资料提供者','region':'区服','catalog_revision':'资料版本',
 'definition_id':'精确Buff资料ID','state_type':'状态类型','instance_ref':'基线实例引用','candidates':'资料候选（由资料选择器编辑）',
 'baseline_checkpoint_id':'基线检查点','max_age_ms':'后态最大帧龄ms','baseline_max_age_ms':'基线最大帧龄ms',
 'min_frames':'最少稳定帧','coverage':'搜索覆盖','settled_required':'要求结算完成','decision_deadline_ms':'判定截止ms',
 'pass':'通过分支','fail':'失败分支','unknown':'未知分支','domain':'恢复域','checkpoint_ref':'拟返回恢复点',
 'window_status':'窗口配置状态','window_evidence_ref':'窗口证据引用','max_elapsed_ms':'最大耗时ms',
 'already_effective_action_refs':'已生效动作','retained_state_refs':'保留状态引用','replay_action_refs':'重放动作',
 'action_refs':'扰动动作','group_refs':'扰动卡组','limit':'有限次数','same_result_limit':'相同结果上限','repeat_changes_result':'重复结果经验'}
NAMES={'all':'全部满足','any':'任一满足','present':'存在','absent':'可靠不存在','retained':'保留',
 'not_added':'未新增实例','not_increased':'未增加','effect_succeeded':'逐效果成功','compare_stacks':'比较层数','compare_value':'比较数值',
 'member_retired':'确认死亡退场','member_not_in_front':'已不在前排','member_in_front':'实际在前排',
 'member_entered_front':'实际进入前排','member_alive':'确认存活','member_actionable':'实际可行动','frontline_matches':'最终阵容',
 'after_skill_effect':'技能结算后','after_player_attack':'我方攻击后','after_break_trigger':'Break结算后',
 'after_enemy_action':'敌方行动后','next_player_turn':'下一我方回合','configured_sl':'按独立恢复配置SL',
 'continue':'继续','stop':'停止','pause':'暂停','limited':'有限次数','unlimited':'明确不限','pending':'待确认',
 'ally':'我方','enemy':'敌方','any_confirmed':'任意已确认','specified_event':'指定事件原因',
 'reserve_replacement':'后排实际补位','exact':'指定','contains':'包含','definition':'精确资料','candidate':'候选集合','type':'资料类型'}
