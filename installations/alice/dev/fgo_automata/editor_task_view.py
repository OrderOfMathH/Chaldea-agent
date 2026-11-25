"""05 presentation of original saved plans and service receipts, no executor."""
import json
from pathlib import Path
import sqlite3
from contextlib import closing


def read_task_store(task_root,data):
    """Read only the bound original Store. Never opens a device or writes state."""
    task=data.get('task_id')
    if not isinstance(task,str) or len(task)!=32 or any(c not in '0123456789abcdef' for c in task):
        return dict(status='unavailable',reason='invalid_task_id')
    path=Path(task_root).resolve()/'tasks'/task/'bridge.sqlite3'
    try:
        with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True,timeout=.2)) as db:
            row=db.execute('SELECT body FROM state WHERE id=1').fetchone()
        if not row:return dict(status='unavailable',reason='01_state_not_initialized')
        state=json.loads(row[0]);binding=data.get('binding') or {}
        if (state.get('task_id')!=task or state.get('saved_binding')!=binding or
                state.get('plan_sha256')!=binding.get('plan_sha256')):
            return dict(status='unavailable',reason='01_store_task_binding_mismatch')
        result=dict(status='read_only_snapshot',path=str(path),state=state,
                    note='原Store持久记录，不证明当前owner仍在线或历史帧仍新鲜')
        entry=state.get('entry_session_path')
        if entry:
            ep=Path(entry).resolve()/'state.json'
            if not ep.is_relative_to(path.parent.resolve()):
                result['entry_error']='entry_path_outside_bound_task'
            else:
                try:
                    value=json.loads(ep.read_text(encoding='utf-8'))
                    context=value.get('context') or {}
                    if context.get('run_id')!=state['session_id'] or context.get('quest_attempt_id')!=state['quest_attempt_id']:
                        raise ValueError('entry_context_mismatch')
                    result.update(entry_state=value,entry_path=str(ep))
                except (OSError,ValueError,KeyError) as exc:result['entry_error']=str(exc)
        return result
    except (OSError,ValueError,sqlite3.Error) as exc:
        return dict(status='unavailable',reason=str(exc))


def temporary_support_view(data,store=None,now=None):
    """Presentation only: no install/effective call, no grants or clock conversion."""
    result=dict(active=False,status='not_declared',message='本任务未记录临时助战覆盖；原保存要求保持。',
                expires_ms=None,remaining_ms=None,source='01 Store.temporary_support_policy')
    if not store or store.get('status')!='read_only_snapshot':
        result.update(status='unknown',message='临时助战声明未知：'+str((store or {}).get('reason','缺原Store绑定快照')))
        return result
    s=store['state'];public=data.get('progress') or {}
    row=public.get('temporary_support_policy',s.get('temporary_support_policy'))
    if 'temporary_support_policy' in public and row!=s.get('temporary_support_policy'):
        result.update(status='unknown',message='公开任务回执与原Store临时声明暂不一致；不恢复使用，等待重读。')
        return result
    if 'temporary_support_policy' in public:result['source']='TaskService.task_status.progress.temporary_support_policy（原Store绑定复核）'
    pb=public.get('public_state_binding')
    if pb is not None and any(pb.get(k)!=s.get(k) for k in ('session_id','plan_sha256','quest_attempt_id','state_version')):
        result.update(status='unknown',message='服务/Store状态版本已变化；等待重读，不恢复临时策略。')
        return result
    if row is None:return result
    try:
        from support_policy import digest,freeze_support,validate_snapshot
        d=row['declaration'];snap=row['snapshot'];binding=data['binding'];clock=d['clock']
        result.update(expires_ms=d.get('expires_ms'),declaration_sha256=row.get('declaration_sha256'),
                      conditions=snap.get('conditions'),authorization_ref=d.get('authorization_ref'))
        if (d['schema']!='automata-temporary-support-policy-1' or d['servant_id']!=205400 or
                row['declaration_sha256']!=digest(d) or row.get('saved_plan_changed') is not False):
            raise ValueError('temporary_declaration_invalid')
        validate_snapshot(snap)
        conditions=snap['conditions']
        if conditions.get('servant_id')!={'mode':'eq','value':205400} or any(
                v!={'mode':'any','value':None} for k,v in conditions.items() if k!='servant_id'):
            raise ValueError('temporary_policy_not_205400_only')
        base=freeze_support(s['handoff']['plan'])
        if d['base_policy_sha256']!=base['sha256'] or row['original_policy_sha256']!=base['sha256']:
            raise ValueError('original_policy_binding_changed')
        tb=d['task_binding']
        if (any(tb.get(k)!=s.get(k) for k in ('session_id','plan_sha256','quest_attempt_id')) or
                d['scope']!=s['requested_scope'] or d['scope']!=binding['scope']):
            raise ValueError('temporary_task_scope_changed')
        from execution_timing import valid_clock,CLOCK
        if not valid_clock(now) or any(clock.get(k)!=now[k] for k in CLOCK) or clock.get('unit')!='ms':
            raise ValueError('temporary_clock_unknown_or_rebooted')
        if type(d['expires_ms']) is not int or now['now_ms']>d['expires_ms']:
            result.update(status='expired',message='临时助战覆盖已过期；不得恢复使用，原保存要求未改。')
            return result
        result['remaining_ms']=d['expires_ms']-now['now_ms']
        dep=data.get('deployment') or {}
        if data.get('stop_latched') or s.get('phase')=='stopped':
            result.update(status='stopped',message='STOP已锁存；临时助战声明仅供审计，不恢复。')
        elif not (dep.get('task_id')==data['task_id'] and dep.get('owner_bound') is True and
                  dep.get('device_connected') is True and dep.get('host_reachable') is True):
            result.update(status='owner_unbound',message='临时声明仍有记录；当前owner未确认/已释放，不恢复宽松策略。')
        elif data.get('requires_reconciliation') or s.get('pause_requested'):
            result.update(status='paused',message='临时声明待对账；暂停期间不恢复使用。')
        else:
            result.update(active=True,status='declared_current',message='本次调试仅泳装提亚马特（205400）；NP/主技能/CE/满破/好友/等级/职阶/灵基等任意。')
    except (ValueError,KeyError,TypeError) as exc:
        result.update(status='invalid',message='临时助战声明不可用：'+str(exc))
    return result


def diagnostic_view(item,policy):
    """Keep the original diagnostic, annotate only relaxed support fields."""
    row=dict(item)
    ignored={'np_level','skill1','skill2','skill3','craft_essence_id','mlb','relation',
             'servant_level','class_name','ascension'}
    path=item.get('path','')
    relaxed=any(path=='support_conditions.'+k or path.startswith('support_conditions.'+k+'.') for k in ignored)
    if policy.get('active') and relaxed:
        row.update(display_layer='原保存要求（本次不适用）',
                   message='本次临时覆盖为任意；原诊断保留审计：'+item.get('message',item.get('code','')))
    return row


def entry_receipt_view(data,store=None):
    """Read-only correlation of navigation return, pending ticket and old frames."""
    public=data.get('progress') or {};local=(store or {}).get('state') or {}
    entry=(store or {}).get('entry_state') or {}
    receipt=public.get('local_execution_receipt',local.get('local_execution_receipt')) or {}
    pending=public.get('entry_pending',entry.get('pending'))
    action=pending or receipt.get('action') or {}
    context=action.get('context') or {}
    if action and (context.get('run_id')!=local.get('session_id') or context.get('quest_attempt_id')!=local.get('quest_attempt_id')):
        return dict(status='unknown',message='导航回执绑定不符；不重发、不推断进本。')
    posts=public.get('entry_readonly_poststates',local.get('entry_readonly_poststates')) or {}
    frames=[]
    for key,row in posts.items():
        if row.get('task_id')!=data.get('task_id') or row.get('action_id')!=action.get('action_id'):continue
        for record in row.get('frames') or []:
            f=record.get('frame') or {}
            frames.append(dict(scope_id=key,frame_id=f.get('frame_id'),path=f.get('original_path'),
                sha256=f.get('sha256'),capture_to_readable_ms=record.get('capture_to_readable_ms'),
                correlation_only=row.get('correlation_only'),effect_verified=row.get('effect_verified'),
                evidence_scope='历史自然后态，非当前帧/非效果提交'))
    state=action.get('dispatch_state')
    message='导航待决状态未知；不推断进本。'
    if pending is None and ('entry_pending' in public or 'pending' in entry):
        state='no_pending'
        message='当前entry无未决票据；历史选择回执仅供审计，效果/接续以正式回执为准，不自动继续。'
    elif action.get('kind')=='select_support' and state=='awaiting_effect':
        message='选择助战已派发并返回，awaiting_effect：等待正式效果对账；不得重发选择，尚不等于已进本。'
        if frames:message+=' 已取得%d张关联自然后态，效果尚未提交。'%len(frames)
    counters=public.get('entry_counters') or {k:entry.get(k) for k in ('game_dispatch_count','entry_count','support_refresh_count','retreat_count','reentry_count')}
    if type(counters.get('game_dispatch_count')) is int:
        message+=' 导航尝试/预留累计%d次（不等于真实命令次数）。'%counters['game_dispatch_count']
    return dict(status=state or 'unknown',message=message,action_id=action.get('action_id'),kind=action.get('kind'),
        pending=pending,receipt_event=receipt.get('event'),effect_verified=receipt.get('effect_verified'),
        counters=counters,poststate_frames=frames,entry_source=(store or {}).get('entry_path'),
        entry_error=(store or {}).get('entry_error'),
        effect_reconciliations=public.get('entry_effect_reconciliations',local.get('entry_effect_reconciliations')),
        continuation=public.get('continuation_parent',local.get('continuation_parent')),
        automatic_retry=False)


def budget_summary(data):
    remaining=(data.get('shared_budget') or {}).get('remaining') or {}
    return '家族剩余：%sms / %s次输入额度'%(remaining.get('timeout_ms','未知'),remaining.get('max_inputs','未知'))

LABELS={'service_error':'暂停 · 服务读取失败 / 待对账','review_only':'审阅任务（未开始游戏）','trial_waiting_owner':'受监督试验 · 等待现场owner/授权',
 'trial_waiting_authorization':'受监督试验 · 等待授权','blocked':'等待现场 / 能力阻塞',
 'paused':'暂停','stopped':'已停止','completed':'T1成功 · 仅观察下一前排',
 'succeeded':'T1成功 · 仅观察下一前排','reconciliation_required':'暂停 · 待对账',
 'awaiting_effect':'执行中 · 等待效果核验','ready_offline':'离线就绪（未执行游戏）'}

def state_label(data):
    if data.get('stop_latched'):return LABELS['stopped']
    if data.get('status') in ('paused','reconciliation_required','stopped'):return LABELS[data['status']]
    deployment=data.get('deployment') or {}
    states={'no_task':'尚无任务（未执行）','control_only':'仅控制服务（未连接FGO）',
        'waiting_scope':'等待当次01范围','not_connected':'01尚未连接','starting':'原01启动中（未确认连接）',
        'device_bound':'01设备/任务已绑定（等待可信字段）','missing_trusted_fields':'暂停 · 缺可信字段',
        'expired':'暂停 · 过期','other_task_running':'另一任务/宿主占用','disconnected_reconcile':'断线 · 待对账',
        'waiting_action_scope':'观察完成 · 等待动作范围'}
    if deployment.get('state') in states:return states[deployment['state']]
    return LABELS.get(data.get('status'),str(data.get('status','unknown'))+'（以服务回执为准）')

def differences(before,after,path=''):
    if before==after:return []
    if isinstance(before,dict) and isinstance(after,dict):
        return [x for k in sorted(set(before)|set(after)) for x in differences(before.get(k),after.get(k),path+'.'+k)]
    if isinstance(before,list) and isinstance(after,list) and len(before)==len(after):
        return [x for i,(a,b) in enumerate(zip(before,after)) for x in differences(a,b,path+'[%d]'%i)]
    return [dict(path=path.lstrip('.'),before=before,after=after)]

def plan_summary(p):
    names={m['party_member_id']:m.get('display_name',m['party_member_id']) for m in p['party']}
    text=['保存版本：%s / r%s'%(p['plan_id'],p.get('revision')),
          '六人 / 身份与初始位置：'+ '；'.join('%s:%s'%(m.get('initial_slot'),names[m['party_member_id']]) for m in p['party']),
          '御主衣服：%s · ID%s · Lv%s'%tuple(p.get('mystic_code',{}).get(k,'未知') for k in ('display_name','id','level')),
          '严格助战（原字段）：'+json.dumps(p.get('support_conditions'),ensure_ascii=False)]
    for t in p['turns']:
        actions=t.get('regular_actions') or []
        text.append('T%s：%d常规动作'%(t['turn'],len(actions)))
        for i,a in enumerate(actions):
            if a['kind']=='swap':line='御主换人：%s ↔ %s'%(names.get(a.get('out_ref')),names.get(a.get('in_ref')))
            else:line='%s 技能%s → %s'%(names.get(a.get('actor_ref'),a.get('actor_ref')),a.get('skill'),names.get(a.get('target_ref'),a.get('target_ref') or '无指定目标'))
            text.append('%02d %s [%s]'%(i+1,line,a['action_id']))
        for g in t.get('groups') or []:
            seq=g.get('attack_sequence') or []
            text.append('卡组 %s：'%g['group_id']+' → '.join(names.get(c.get('owner_ref'),str(c.get('owner_ref')))+':'+c.get('color',c.get('card_kind','?'))+(' ★实际暴击' if c.get('require_critical') else '') for c in seq))
        text.append('结果要求：'+json.dumps(t.get('result_requirements'),ensure_ascii=False))
        text.append('SL顺序：'+json.dumps(t.get('sl_actions'),ensure_ascii=False))
    text+=['原剧情重进/刷新政策：'+json.dumps(p.get('quest_reentry'),ensure_ascii=False),
           '成功与观察范围：'+json.dumps(p.get('execution_scope'),ensure_ascii=False),
           '当次试验预算另行提供；未采用的建议不生效。']
    return '\n'.join(text)

def task_text(data,store=None,now=None):
    progress=data.get('progress') or {}
    policy=temporary_support_view(data,store,now)
    local=(store or {}).get('state') or {}
    runtime=local.get('owned_runtime') or progress.get('owned_runtime')
    navigation=entry_receipt_view(data,store)
    startup=data.get('startup') or (data.get('deployment') or {}).get('detail') or {}
    shared=data.get('shared_budget') or {}
    fields=[('任务',data.get('task_id')),('模式',data.get('mode')),('冻结版本',data.get('binding')),
      ('运行态临时助战',policy),('原保存助战（不覆盖运行态声明）',(local.get('handoff') or {}).get('plan',{}).get('support_conditions')),
      ('部署/健康/owner绑定',data.get('deployment')),('运行代次',data.get('run_generation')),
      ('owner已释放（原启动回执）',startup.get('owner_released')),
      ('device_connected（原启动回执）',startup.get('device_connected')),
      ('STOP / 待对账',dict(stop_latched=data.get('stop_latched'),requires_reconciliation=data.get('requires_reconciliation'))),
      ('启动/释放原因',data.get('startup') or (data.get('deployment') or {}).get('detail')),
      ('01设备/页面（持久记录，当前有效性以健康为准）',runtime),
      ('助战/进本进度',local.get('entry_progress',progress.get('entry_progress'))),
      ('导航选择回执/待决票据',navigation),
      ('记录的输入尝试/预留计数',local.get('native_v2_dispatches',progress.get('native_v2_dispatches'))),
      ('原服务game_actions（记录计数，非真实命令总数）',progress.get('game_actions',data.get('game_actions'))),
      ('真实ADB输入总数','未知（公开接口未提供已确认命令聚合；不从尝试、预留或actual_device_dispatch标记推算）'),
      ('实际T2到达/仅观察记录',local.get('post_stop_observation',progress.get('post_stop_observation'))),
      ('T2输入政策','不发送T2技能或指令卡；T2配牌不限；缺实际到达证据保持unknown'),
      ('苹果正式资源修订',local.get('resource_amendment',data.get('resource_amendment'))),
      ('苹果消耗/库存/前后AP',local.get('ap_recovery',progress.get('ap_recovery'))),
      ('当前步骤/回执',progress.get('pending_operation')),('技能游标',progress.get('cursor')),
      ('卡组 / SL',progress.get('retry')),('已用动作',progress.get('used_actions')),
      ('冻结试验限额',data.get('frozen_budget')),('历代总预算',data.get('shared_budget')),('已用预算',progress.get('supervised_trial')),
      ('家族剩余额度',shared.get('remaining')),
      ('生命周期试验实际账本',progress.get('t1_lifecycle_trial',local.get('t1_lifecycle_trial'))),
      ('模型 / 暂停',data.get('model_actual_evidence')),('服务诊断（逐字段标记运行态适用性）',
        [diagnostic_view(b,policy) if isinstance(b,dict) else b for b in data.get('blockers') or []]),
      ('T1/SL验收','本UI不推断成功；以01正式结果和04独立验收证据为准，缺失则未验收'),
      ('Store来源',(store or {}).get('path') or (store or {}).get('reason'))]
    return state_label(data)+'\n'+navigation['message']+'\n'+budget_summary(data)+'\n'+policy['message']+'\n'+'\n'.join(k+'：'+('未知 / 尚无服务观测' if v is None else json.dumps(v,ensure_ascii=False)) for k,v in fields)+'\n\n原服务完整回执 / 证据路径：\n'+json.dumps(data,ensure_ascii=False,indent=2)
