"""Mystic-code skills in the original workbench; configured identities, no device."""
from copy import deepcopy
import json
import tkinter as tk
from tkinter import ttk
import uuid
from plan_builders import planned_positions
from turn_plan import validate
from loadout import choose_master


def target_mode(skill):
    functions=skill.get('functions') or []
    targets={f.get('funcTargetType') for f in functions}
    if any(f.get('funcType')=='replaceMember' for f in functions):
        return 'swap' if targets=={'ptselectOneSub'} else 'unknown'
    if not targets or not targets<={'ptOne','ptAll','self','enemy'}:return 'unknown'
    if 'ptOne' in targets and 'enemy' in targets:return 'unknown'
    if 'ptOne' in targets:return 'ally'
    if 'enemy' in targets:return 'enemy'
    return 'none'


def selected_master_skill(plan,record,number):
    master=plan.get('mystic_code') or {}
    if not record or master.get('id')!=record['id'] or master.get('region',record['region'])!=record['region']:
        raise ValueError('当前御主礼装没有匹配的本地资料，请先选择御主礼装。')
    if master.get('enabled') is not True:raise ValueError('请先在御主礼装设置中启用所选礼装。')
    if master.get('source_sha256') and master['source_sha256']!=record['source_sha256']:
        raise ValueError('御主礼装资料版本已变化，请重新核对并保存礼装选择。')
    candidates=[s for s in record['skills'] if s.get('display_order')==number]
    if number not in (1,2,3) or len(candidates)!=1:raise ValueError('御主技能列表位置缺失或不唯一。')
    return candidates[0]


def build_master_action(plan,turn_index,record,number,target=None,out=None,inc=None,index=None):
    skill=selected_master_skill(plan,record,number);mode=target_mode(skill)
    positions=planned_positions(plan,turn_index,index)
    front=[positions.get(i) for i in (1,2,3) if positions.get(i)]
    back=[positions.get(i) for i in (4,5,6) if positions.get(i)]
    if mode=='swap':
        if out not in front or inc not in back:raise ValueError('请选择当前推算前排的换出者和后排的换入者。')
        core=dict(kind='swap',out_ref=out,in_ref=inc,master_skill=number)
    else:
        if mode=='unknown':raise ValueError('本地资料的目标规则尚未支持；请保留为特殊选项草稿。')
        if mode=='ally' and target not in front:raise ValueError('请明确选择当前推算前排的一位从者。')
        if mode=='enemy' and target not in ('enemy1','enemy2','enemy3'):raise ValueError('请明确选择敌方目标。')
        if mode=='none' and target is not None:raise ValueError('本技能无需单体目标，请勿指定从者。')
        core=dict(kind='skill',actor_ref='master',skill=number,target_ref=target)
    actions=plan['turns'][turn_index]['regular_actions']
    old=actions[index] if index is not None else None
    # An unchanged edit must not enrich the frozen baseline with new metadata.
    if old and all(old.get(k)==v for k,v in core.items()):return deepcopy(old)
    action=deepcopy(old) if old else dict(action_id=uuid.uuid4().hex)
    for key in ('actor_ref','skill','target_ref','out_ref','in_ref','master_skill'):action.pop(key,None)
    action.update(core)
    action['master_skill_ref']=dict(mystic_code_id=record['id'],region=record['region'],
        skill_id=skill['skill_id'],display_order=number,name=skill['name'],source_sha256=record['source_sha256'])
    candidate=deepcopy(plan)
    if index is None:candidate['turns'][turn_index]['regular_actions'].append(action)
    else:candidate['turns'][turn_index]['regular_actions'][index]=action
    validate(candidate)
    for n in range(turn_index,len(candidate['turns'])):planned_positions(candidate,n)
    return action


def preview_master_change(plan,record,enabled,level=None):
    """Return an atomic candidate and explicit removals; never mutate the input."""
    old=plan.get('mystic_code') or {}
    candidate=deepcopy(plan);conflicts=[]
    swaps=[s for s in (record or {}).get('skills',[]) if target_mode(s)=='swap']
    for section in ('turns','inactive_turns'):
        for turn in candidate.get(section,[]):
            for key in ('regular_actions','sl_actions'):
                actions=turn.get(key)
                if actions is None:continue
                kept=[]
                for i,action in enumerate(actions):
                    if action.get('kind')!='swap' and action.get('actor_ref')!='master':
                        kept.append(action);continue
                    location='%sT%d %s第%d步'%('暂存 ' if section=='inactive_turns' else '',turn['turn'],'SL ' if key=='sl_actions' else '',i+1)
                    if enabled is not True or not record:
                        raise ValueError(location+'已有御主技能或换人；不能停用或清除礼装，请先调整对应步骤。')
                    ref=action.get('master_skill_ref') or {}
                    bound_id=ref.get('mystic_code_id',old.get('id'))
                    bound_region=ref.get('region',old.get('region',record['region']))
                    changed=(bound_id,bound_region)!=(record['id'],record['region'])
                    if action.get('kind')=='swap':
                        if len(swaps)!=1:
                            raise ValueError(location+'需要换人，但所选礼装没有唯一的本地换人技能。')
                        if changed:
                            skill=swaps[0];action['master_skill']=skill['display_order']
                            binding=deepcopy(ref)
                            binding.update(mystic_code_id=record['id'],region=record['region'],skill_id=skill['skill_id'],
                                display_order=skill['display_order'],name=skill['name'],source_sha256=record['source_sha256'])
                            action['master_skill_ref']=binding
                    elif changed:
                        conflicts.append(location+'：御主技能%s · %s（目标：%s）'%(action.get('skill','?'),
                            ref.get('name') or old.get('display_name') or '旧礼装技能',action.get('target_ref') or '无单体目标'))
                        continue
                    kept.append(action)
                turn[key]=kept
    if record:candidate=choose_master(candidate,record,enabled,level)
    else:candidate['mystic_code']=dict(id=None,display_name='',enabled=enabled,level=None,bbc_ref=None)
    validate(candidate)
    return candidate,conflicts


def validate_master_change(plan,record,enabled):
    """Legacy/manual callers cannot silently discard incompatible master skills."""
    _,conflicts=preview_master_change(plan,record,enabled)
    if conflicts:
        raise ValueError('旧衣服的普通御主技能不能按编号替换，请核对：\n'+'\n'.join(conflicts))


class MasterSkillPanel(ttk.LabelFrame):
    def __init__(self,parent,workbench):
        super(MasterSkillPanel,self).__init__(parent,text='御主礼装技能',padding=6)
        self.workbench=workbench;self.editor=workbench.editor
        path=self.editor.root/'catalog/atlas-local.json'
        records=json.loads(path.read_text(encoding='utf-8')).get('mystic_codes',[]) if path.is_file() else []
        self.records={r['id']:r for r in records};self.buttons={}

    def record(self):return self.records.get((self.editor.plan.get('mystic_code') or {}).get('id'))

    def refresh(self):
        for widget in self.winfo_children():widget.destroy()
        self.buttons={};w=self.workbench;e=self.editor;record=self.record();master=e.plan.get('mystic_code') or {}
        images=w.equipment_data['master_images'];url=images.get(str(master.get('id')),{}).get('male')
        ttk.Button(self,text=(master.get('display_name') or '选择御主礼装')+'\nLv%s'%(master.get('level') or '?'),
            image=w.photo(url,(52,66)),compound='left',command=w.master_code).grid(row=0,column=0,rowspan=2,sticky='nsw',padx=(0,12))
        labels={'swap':'前排 ↔ 后排','ally':'选择我方单体','enemy':'选择敌方单体','none':'无需单体目标','unknown':'目标规则待支持'}
        errors=[]
        for number in (1,2,3):
            skill=next((s for s in (record or {}).get('skills',[]) if s.get('display_order')==number),None)
            state='normal'
            try:selected_master_skill(e.plan,record,number)
            except ValueError as exc:state='disabled';errors.append(str(exc))
            mode=target_mode(skill) if skill else 'unknown'
            if mode=='unknown':state='disabled'
            level=master.get('level');cd=(skill or {}).get('cool_down') or []
            cool='资料冷却 %sT'%cd[level-1] if type(level) is int and 0<level<=len(cd) else '资料冷却：等级待确认'
            text='%d · %s\n%s · %s'%(number,(skill or {}).get('name','技能待配置'),labels[mode],cool)
            button=tk.Button(self,text=text,image=w.photo((skill or {}).get('icon_url') or (skill or {}).get('icon'),(40,40)),
                compound='left',wraplength=200,bg='#ffffff',relief='groove',state=state,command=lambda n=number:self.open(n))
            button.grid(row=0,column=number,sticky='nsew',padx=3);self.columnconfigure(number,weight=1);self.buttons[number]=button
        message=errors[0] if errors else '点击技能选择目标并追加；换人后从者技能按推算前排更新。普通御主技能执行尚未支持。'
        ttk.Label(self,text=message,wraplength=780).grid(row=2,column=0,columnspan=4,sticky='w',pady=(5,0))

    def open_swap(self):
        record=self.record()
        skill=next((s for s in (record or {}).get('skills',[]) if target_mode(s)=='swap'),None)
        if not skill:self.editor.error(ValueError('当前礼装没有换人技能，请先选择支持换人的御主礼装。'));return
        return self.open(skill['display_order'])

    def open(self,number,index=None):
        e=self.editor;w=self.workbench;record=self.record()
        try:
            e.commit();skill=selected_master_skill(e.plan,record,number);mode=target_mode(skill)
            if mode=='unknown':raise ValueError('本技能目标规则尚未支持。')
            positions=planned_positions(e.plan,e.index,index)
        except (ValueError,KeyError) as exc:e.error(exc);return
        old=e.plan['turns'][e.index]['regular_actions'][index] if index is not None else {}
        bound=old.get('master_skill_ref') or {}
        if bound and (bound.get('mystic_code_id'),bound.get('skill_id'),bound.get('source_sha256'))!=(record['id'],skill['skill_id'],record['source_sha256']):
            e.error(ValueError('该动作绑定的礼装/技能资料与当前选择不同，请核对后移除并重新添加。'));return
        win,frame=e.dialog('御主技能 · %s'%skill['name'])
        ttk.Label(frame,text='%s · 技能%d · %s'%(record['name'],number,skill['name']),
            image=w.photo(skill.get('icon_url') or skill.get('icon'),(48,48)),compound='left',wraplength=620).pack(anchor='w')
        ttk.Label(frame,text=skill.get('detail') or '本地效果说明缺失',wraplength=620).pack(anchor='w',pady=8)
        members={m['party_member_id']:m for m in e.plan['party']}
        target=tk.StringVar(value=old.get('target_ref') or '');out=tk.StringVar(value=old.get('out_ref') or '');inc=tk.StringVar(value=old.get('in_ref') or '')
        selected=tk.StringVar()
        win._master_fields=(target,out,inc,selected)
        def row(label,slots,var):
            box=ttk.LabelFrame(frame,text=label,padding=6);box.pack(fill='x',pady=5)
            for col,slot in enumerate(slots):
                mid=positions.get(slot)
                if mid not in members:continue
                member=members[mid]
                ttk.Radiobutton(box,text='%d号位 · %s'%(slot,member['display_name'] or mid),
                    image=w.face(member,(52,58)),compound='top',variable=var,value=mid,command=show).grid(row=0,column=col,padx=8,sticky='nw')
        def show():
            if mode=='swap':
                pos=dict(positions)
                if out.get() in pos.values() and inc.get() in pos.values():
                    a=next(k for k,v in pos.items() if v==out.get());b=next(k for k,v in pos.items() if v==inc.get())
                    pos[a],pos[b]=pos[b],pos[a]
                selected.set('换人后推算前排：'+' / '.join(members[pos[n]]['display_name'] or pos[n] for n in (1,2,3) if n in pos))
            else:selected.set('已选目标：'+(members.get(target.get(),{}).get('display_name') or target.get() or ('无需单体目标' if mode=='none' else '待选择')))
        if mode=='swap':
            row('换出：此动作之前的推算前排',(1,2,3),out)
            row('换入：此动作之前的推算后排',(4,5,6),inc)
        elif mode=='ally':row('选择此动作之前的推算前排目标',(1,2,3),target)
        elif mode=='enemy':
            box=ttk.Frame(frame);box.pack(fill='x',pady=8)
            for n in (1,2,3):ttk.Radiobutton(box,text='敌方%d'%n,variable=target,value='enemy%d'%n,command=show).pack(side='left',padx=12)
        else:ttk.Label(frame,text='本地资料显示无需单体目标；保存为无指定目标。').pack(anchor='w')
        ttk.Label(frame,textvariable=selected,wraplength=650).pack(anchor='w',pady=7);show()
        ttk.Label(frame,text='这里编辑的是剧本要求和推算阵容；冷却、在场与换人成功仍须实际执行时核验。',wraplength=650).pack(anchor='w',pady=4)
        def apply():
            try:
                action=build_master_action(e.plan,e.index,record,number,target.get() or None,out.get(),inc.get(),index)
                if e.plan.get('chaldea_import'):action.pop('source_target_status',None)
                e.store_item('regular_actions',index,action);win.destroy()
                selected_index=index if index is not None else len(e.plan['turns'][e.index]['regular_actions'])-1
                w.timeline.selection_set(selected_index);w.timeline.see(selected_index)
                e.status.set('御主技能已写入剧本；从者技能已按动作后的推算前排刷新，可撤销。')
            except (ValueError,KeyError) as exc:e.error(exc)
        ttk.Button(frame,text='保存御主动作' if index is not None else '追加御主技能',command=apply).pack(pady=8)
        return dict(window=win,target=target,out=out,inc=inc,apply=apply,positions=positions)
