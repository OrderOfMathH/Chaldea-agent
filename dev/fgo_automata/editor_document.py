"""Editing transactions over the original automata-plan-1; no execution state."""
from copy import deepcopy
import uuid
from turn_plan import validate, new_turn, missing_fields
from plan_builders import planned_front


class History:
    def __init__(self, plan, index=0):
        self.items=[(deepcopy(plan),index)];self.position=0

    def record(self, plan, index):
        if self.items[self.position][0]==plan:return
        del self.items[self.position+1:]
        self.items.append((deepcopy(plan),index));self.items=self.items[-60:]
        self.position=len(self.items)-1

    def step(self, delta):
        target=self.position+delta
        if not 0<=target<len(self.items):return None
        self.position=target
        return deepcopy(self.items[target])


def duplicate(value):
    value=deepcopy(value)
    def visit(obj):
        if isinstance(obj,dict):
            for key in ('turn_id','action_id','group_id'):
                if key in obj:obj[key]=uuid.uuid4().hex
            for child in obj.values():visit(child)
        elif isinstance(obj,list):
            for child in obj:visit(child)
    visit(value);return value


def check_turn_references(plan):
    """Conservatively reject unknown positional contracts before changing turns."""
    if plan.get('execution_scope'):
        raise ValueError('execution_scope：本剧本已绑定执行回合范围。请先在“规则与范围”解除旧范围，再调整回合；原T1范围不会自动扩展。')
    reference_keys={'turn_ref','turn_index','target_turn','next_turn','on_turn','turn_number','wave_ref',
                    'target_turn_id','next_turn_id'}
    def scan(obj,path='plan'):
        if isinstance(obj,dict):
            for key,value in obj.items():
                if key in reference_keys:raise ValueError(path+'.'+key+'：存在回合引用，需02确认映射后才能调整回合')
                scan(value,path+'.'+key)
        elif isinstance(obj,list):
            for i,value in enumerate(obj):scan(value,path+'[%d]'%i)
    scan(plan)


def edit_turns(plan, index, operation, destination=None):
    check_turn_references(plan)
    result=deepcopy(plan);turns=result['turns']
    if operation=='insert':turns.insert(index+1,new_turn(index+2));selected=index+1
    elif operation=='duplicate':
        source=turns[index];copied=duplicate(source)
        if 'battle_turn' in copied:copied['battle_turn']=None
        turns.insert(index+1,copied);selected=index+1
        action_map={a['action_id']:b['action_id'] for key in ('regular_actions','sl_actions') for a,b in zip(source.get(key) or [],copied.get(key) or [])}
        group_map={a['group_id']:b['group_id'] for a,b in zip(source['groups'],copied['groups'])};rule_map={}
        status=result.get('status_rules')
        if isinstance(status,dict):
            for old in list(status.get('rules',[])):
                if (old.get('checkpoint') or {}).get('turn_id')!=source['turn_id']:continue
                new=deepcopy(old);new['rule_id']='rule-'+uuid.uuid4().hex;rule_map[old.get('rule_id')]=new['rule_id']
                cp=new['checkpoint'];cp.update(turn_id=copied['turn_id'],battle_turn=copied.get('battle_turn',copied['turn']))
                cp['checkpoint_id']=None
                event=cp.get('event') or {}
                if event.get('action_ref') is not None:event['action_ref']=action_map.get(event['action_ref'])
                for key in ('operation_id','attack_id','break_id','enemy_action_id'):
                    if key in event:event[key]=None
                if isinstance(new.get('requirements'),dict):new['requirements']['baseline_checkpoint_id']=None
                if isinstance(new.get('recovery'),dict):
                    recovery=new['recovery'];recovery.update(checkpoint_ref=None,window_status='pending',window_evidence_ref=None)
                    def remap(values,mapping):
                        if values is None:return None
                        return [mapping[x] for x in values] if all(x in mapping for x in values) else None
                    for key in ('already_effective_action_refs','replay_action_refs'):
                        if key in recovery:recovery[key]=remap(recovery[key],action_map)
                    perturb=recovery.get('perturbation')
                    if isinstance(perturb,dict):
                        for key,mapping in (('action_refs',action_map),('group_refs',group_map)):
                            if key in perturb:perturb[key]=remap(perturb[key],mapping)
                status['rules'].append(new)
        if isinstance(result.get('enemy_targets'),dict):
            from enemy_targets import copy_selections
            result=copy_selections(result,source['turn_id'],copied['turn_id'],action_map,group_map,rule_map)
            turns=result['turns']
    elif operation=='delete':
        if len(turns)==1:raise ValueError('至少保留一个回合')
        tid=turns[index]['turn_id']
        if any(s.get('turn_id')==tid for s in (result.get('enemy_targets') or {}).get('selections',[])) or any((r.get('checkpoint') or {}).get('turn_id')==tid for r in (result.get('status_rules') or {}).get('rules',[])):
            raise ValueError('本回合仍有enemy_targets/status_rules引用；请先修复或移除对应意图/规则，不静默删除')
        turns.pop(index);selected=min(index,len(turns)-1)
    elif operation=='move':
        if destination is None or not 0<=destination<len(turns):return result,index
        turns.insert(destination,turns.pop(index));selected=destination
    else:raise ValueError('未知回合编辑操作')
    for n,turn in enumerate(turns+result.get('inactive_turns',[]),1):turn['turn']=n
    validate(result)
    for n in range(len(turns)):planned_front(result,n)
    return result,selected


def issues(plan):
    """Location-bearing editor diagnostics, not a new plan validator."""
    validate(plan);rows=[]
    for member in plan['party']:
        if member.get('is_support') is None:
            rows.append(dict(layer='草稿配置',index=None,tab='可视化编排',
                message='%s / %s：助战身份待确认；请在从者设置中明确自有或助战，空白不等于不限'%(
                    member['party_member_id'],member.get('display_name') or '未命名从者')))
    for text in missing_fields(plan):
        if 'enemy_targets' in text or 'status_rules' in text:continue
        index=None
        if text.startswith('T') and '：' in text:
            try:index=int(text[1:text.index('：')])-1
            except ValueError:pass
        runtime=('现场' in text or '执行' in text or '适配' in text)
        if 'Break 要求或目标' in text and index is not None:
            boss=(plan.get('scenario_review') or {}).get('boss_targeting',{})
            runtime=boss.get('enemy_count')==1 and boss.get('selection')=='game_auto'
            if runtime:text='T%d：已确认单Boss自动目标；执行时需核验当前敌方与Break结果，不再索取玩家目标配置'%(index+1)
        rows.append(dict(layer='现场核验' if runtime else '草稿配置',index=index,
                         tab='结果要求' if 'Break' in text else '可视化编排',message=text))
    for index,turn in enumerate(plan['turns']):
        for key in ('regular_actions','sl_actions'):
            for n,action in enumerate(turn.get(key) or []):
                if action.get('editor_special_option'):
                    rows.append(dict(layer='执行支持',index=index,tab='技能顺序' if key=='regular_actions' else 'SL 技能',
                        message='T%d / %s / 第%d项：特殊选项仅草稿，01/02尚未定义执行语义：%s'%(index+1,key,n+1,action['editor_special_option'])))
        rules=turn.get('editor_rules')
        if rules:
            rows.append(dict(layer='执行支持',index=index,tab='规则与范围',
                message='T%d / editor_rules：逐回合结果分支/HP等扩展已保存为草稿，02/01尚未消费，禁止执行'% (index+1)))
        try:planned_front(plan,index)
        except ValueError as exc:rows.append(dict(layer='草稿配置',index=index,tab='技能顺序',message='T%d / 推算阵容：%s'%(index+1,exc)))
    scope=plan.get('execution_scope')
    if scope and not (type(scope.get('first_turn')) is int and type(scope.get('last_turn')) is int and
                      1<=scope['first_turn']<=scope['last_turn']<=len(plan['turns'])):
        rows.append(dict(layer='草稿配置',index=None,tab='规则与范围',message='execution_scope：执行范围超出当前回合'))
    if 'enemy_targets' in plan or 'status_rules' in plan:
        from plan_semantics import editor_diagnostics
        for d in editor_diagnostics(plan):
            if d.get('path','').startswith(('enemy_targets','status_rules')):
                rows.append(dict(d,index=d.get('turn_index'),tab='敌方目标' if d['path'].startswith('enemy_targets') else '状态条件',
                    message=d['code']+' · '+d['path']+'：'+d['message']))
    return rows
