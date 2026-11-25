"""Loadout dialogs hosted by the existing workbench."""
from copy import deepcopy
import tkinter as tk
from tkinter import ttk, messagebox
from catalog_picker import CatalogPicker
from visual_model import set_servant
from turn_plan import validate
from party_loadout import FIELDS, EXTRA_FIELDS, ID_FIELDS, MIN_FIELDS, MODES, set_equipment, support_summary


def choose_servant(workbench,mid):
    e=workbench.editor;e.commit();member=next(m for m in e.plan['party'] if m['party_member_id']==mid)
    old=member.get('data_ref') or {};support=tk.StringVar(value={True:'助战',False:'自有',None:'待确认'}[member.get('is_support')])
    combat=tk.StringVar(value=str(old.get('combat_ascension') or '待确认'))
    def footer(frame,picker):
        ttk.Label(frame,text='成员 '+mid+' · 标记').pack(side='left')
        ttk.Combobox(frame,textvariable=support,values=['待确认','自有','助战'],state='readonly',width=8).pack(side='left',padx=5)
        ttk.Label(frame,text='实战灵基').pack(side='left')
        ttk.Combobox(frame,textvariable=combat,values=['待确认','1','2','3','4'],state='readonly',width=8).pack(side='left',padx=5)
        ttk.Label(frame,text='更换从者会清除技能版本；动作保留并提示复核。').pack(side='left')
        if member.get('loadout_review_required') or member.get('craft_essence_review_required'):
            def review():
                from visual_model import execution_preview
                review_win,body=e.dialog('复核此成员的动作与装备引用')
                text=tk.Text(body,width=85,height=22,wrap='word');text.pack(fill='both',expand=True)
                text.insert('end',execution_preview(e.plan,workbench.catalog));text.config(state='disabled')
                def acknowledge():
                    current=next(m for m in e.plan['party'] if m['party_member_id']==mid)
                    current.pop('loadout_review_required',None);current.pop('craft_essence_review_required',None)
                    review_win.destroy();picker.win.grab_set()
                ttk.Button(body,text='已逐项核对该成员引用',command=acknowledge).pack()
            ttk.Button(frame,text='复核引用',command=review).pack(side='right')
    def apply(picker):
        try:
            result=set_servant(e.plan,mid,picker.current,picker.asc.get(),{'助战':True,'自有':False,'待确认':None}[support.get()])
            updated=next(m for m in result['party'] if m['party_member_id']==mid)
            updated['data_ref']['combat_ascension']=None if combat.get()=='待确认' else combat.get()
            validate(result);e.plan=result;e.show_turn();picker.win.destroy()
            if updated.get('loadout_review_required'):e.status.set('从者已变更；原动作仍保留，请逐项复核该成员的技能、卡组与SL。')
        except ValueError as exc:e.error(exc)
    picker=CatalogPicker(workbench,'选择从者 · 本地资料库',workbench.catalog,selected=old.get('svt_id'),on_apply=apply,footer=footer)
    picker.asc.set(old.get('display_ascension','1'))
    def selected(record):
        combat.set(str(old.get('combat_ascension') or '待确认') if record['svt_id']==old.get('svt_id') else '待确认')
    picker.on_select=selected
    return picker


def choose_equipment(workbench,mid):
    e=workbench.editor;e.commit();member=next(m for m in e.plan['party'] if m['party_member_id']==mid)
    old=member.get('craft_essence') or {};level=tk.StringVar(value=str(old.get('level') or '待确认'))
    mlb=tk.StringVar(value={True:'是',False:'否',None:'待确认'}[old.get('mlb')])
    def footer(frame,picker):
        ttk.Label(frame,text='%s · 礼装等级'%mid).pack(side='left')
        ttk.Entry(frame,textvariable=level,width=8).pack(side='left',padx=4)
        ttk.Label(frame,text='满破').pack(side='left')
        ttk.Combobox(frame,textvariable=mlb,values=['待确认','否','是'],state='readonly',width=8).pack(side='left',padx=4)
        ttk.Label(frame,text='留空 / 待确认不等于1级；仅编辑一个礼装槽。').pack(side='left')
        def clear():
            e.plan=set_equipment(e.plan,mid,None,None,None)
            if member.get('is_support') is True:
                e.plan.setdefault('support_conditions',{}).update(craft_essence_id=dict(mode='unknown',value=None),mlb=dict(mode='unknown',value=None))
            e.show_turn();picker.win.destroy()
        ttk.Button(frame,text='清除本槽礼装',command=clear).pack(side='right')
    def apply(picker):
        try:
            lv=None if level.get().strip() in ('','待确认') else int(level.get())
            e.plan=set_equipment(e.plan,mid,picker.current,lv,{'待确认':None,'是':True,'否':False}[mlb.get()])
            if member.get('is_support') is True:
                e.plan.setdefault('support_conditions',{}).update(craft_essence_id=dict(mode='eq',value=picker.current['id']),
                    mlb=dict(mode='unknown' if mlb.get()=='待确认' else 'eq',value={'待确认':None,'是':True,'否':False}[mlb.get()]))
            e.show_turn();picker.win.destroy()
        except ValueError as exc:e.error(exc)
    picker=CatalogPicker(workbench,'从者概念礼装 · 账号拥有状态未核对',workbench.equips,kind='equip',selected=old.get('id'),on_apply=apply,footer=footer)
    source=member.get('source_chaldea') or {}
    if any(source.get(k) for k in ('equip2','equip3')) or member.get('craft_essences'):
        ttk.Label(picker.extra,text='源计划含多礼装槽：本窗口仅编辑独立单槽；其他源槽完整保留、尚未映射。',foreground='#9b4e00').pack(side='bottom')
    def changed(record):
        same=record['id']==old.get('id');level.set(str(old.get('level') or '待确认') if same else '待确认')
        mlb.set({True:'是',False:'否',None:'待确认'}[old.get('mlb')] if same else '待确认')
    picker.on_select=changed
    return picker


def support_dialog(workbench):
    from party_loadout import sync_support_equipment
    e=workbench.editor;e.commit();win,frame=e.dialog('助战条件 · 严格匹配')
    win.geometry('850x720');win.minsize(720,640)
    ttk.Label(frame,text='这些条件用于要求执行器筛选助战；本地从者选择器只过滤资料候选。').pack(anchor='w')
    row=ttk.Frame(frame);row.pack(fill='x',pady=6)
    candidates={'未指定（草稿）':None}
    candidates.update({'%s · %s'%(m['party_member_id'],m['display_name'] or '未选从者'):m['party_member_id'] for m in e.plan['party']})
    selected=[m['party_member_id'] for m in e.plan['party'] if m.get('is_support') is True]
    member=tk.StringVar(value=next((k for k,v in candidates.items() if len(selected)==1 and v==selected[0]),'未指定（草稿）'))
    ttk.Label(row,text='明确助战成员').pack(side='left');ttk.Combobox(row,textvariable=member,values=list(candidates),width=42,state='readonly').pack(side='left')
    old=deepcopy(e.plan.get('support_conditions') or {});rows={}
    any_slot=e.plan.get('support_ce_slot')
    if any_slot is not None:
        from support_policy import validate_ce_slot
        validate_ce_slot(any_slot)
        old.update(craft_essence_id=dict(mode='eq',value=any_slot['id']),mlb=dict(mode='eq',value=any_slot['mlb']))
    ce_slot=tk.StringVar(value='任意礼装位' if any_slot is not None else '主礼装位')
    tabs=ttk.Notebook(frame);tabs.pack(fill='x')
    common=ttk.Frame(tabs,padding=10);table=ttk.Frame(tabs);additional=ttk.Frame(tabs)
    tabs.add(common,text='常用助战要求');tabs.add(table,text='全部字段');tabs.add(additional,text='冠位礼装槽 / 追加技能')
    enabled=tk.BooleanVar(value=any(k in old for k,_,_ in EXTRA_FIELDS))
    ttk.Checkbutton(additional,text='启用附加要求（关闭后不检查槽2/3、冠位与追加技能）',variable=enabled).grid(row=0,column=0,columnspan=4,sticky='w')
    choices={
        'servant_id':{'%s · %s'%(r['svt_id'],r['name']):r['svt_id'] for r in workbench.catalog.values()},
        'class_name':{c:c for c in sorted(set(r['class_name'] for r in workbench.catalog.values()))},
        'craft_essence_id':{'%s · %s'%(r['id'],r['name']):r['id'] for r in workbench.equips.values()},
        'mlb':{'是':True,'否':False},'relation':{'好友':'friend','关注':'follow','非好友':'non_friend'}}
    choices.update(grand={'是':True,'否':False},ce_slot2_id=choices['craft_essence_id'],ce_slot3_id=choices['craft_essence_id'],
                   ce_slot2_mlb=choices['mlb'],ce_slot3_mlb=choices['mlb'])
    reverse={v:k for k,v in MODES.items()}
    for index,(key,label,limit) in enumerate(FIELDS+EXTRA_FIELDS):
        parent=table if index<len(FIELDS) else additional
        index=index if parent is table else index-len(FIELDS)+1
        condition=old.get(key,dict(mode='unknown'));mode=tk.StringVar(value=reverse[condition['mode']]);value=condition.get('value')
        options=choices.get(key)
        text=next((k for k,v in options.items() if v==value),'') if options else (str(value) if value is not None else '')
        val=tk.StringVar(value=text);rows[key]=(mode,val)
        ttk.Label(parent,text=label,width=15).grid(row=index,column=0,sticky='w',pady=3)
        modes=['待确认','不限','指定']+(['至少'] if key in MIN_FIELDS else [])
        box=ttk.Combobox(parent,textvariable=mode,values=modes,state='readonly',width=8);box.grid(row=index,column=1,padx=5)
        if options:
            entry=ttk.Combobox(parent,textvariable=val,values=list(options),width=46)
        else:entry=ttk.Entry(parent,textvariable=val,width=47)
        entry.grid(row=index,column=2,sticky='ew')
        if limit:ttk.Label(parent,text='1–%s'%limit).grid(row=index,column=3,padx=5)
        def state(*a,m=mode,w=entry):w.config(state='normal' if m.get() in ('指定','至少') else 'disabled')
        mode.trace_add('write',state);state()
    table.columnconfigure(2,weight=1);additional.columnconfigure(2,weight=1)
    # The compact BBC-style view shares the same variables as the full editor.
    # Changing either view updates one automata-plan-1 policy, not a parallel model.
    quick_relation=tk.StringVar();quick_mlb=tk.StringVar()
    def choose_relation(*args):
        value={'仅好友':'好友','仅关注':'关注','仅非好友':'非好友'}.get(quick_relation.get())
        rows['relation'][0].set('指定' if value else quick_relation.get())
        rows['relation'][1].set(value or '')
    def choose_mlb(*args):
        value={'必须满破':'是','必须未满破':'否'}.get(quick_mlb.get())
        rows['mlb'][0].set('指定' if value else quick_mlb.get());rows['mlb'][1].set(value or '')
    common_bar=ttk.Frame(common);common_bar.pack(fill='x',pady=3)
    ttk.Label(common_bar,text='好友要求').pack(side='left')
    relation_box=ttk.Combobox(common_bar,textvariable=quick_relation,
        values=['不限','仅好友','仅关注','仅非好友','待确认'],state='readonly',width=12)
    relation_box.pack(side='left',padx=8);relation_box.bind('<<ComboboxSelected>>',choose_relation)
    ttk.Label(common_bar,text='礼装要求').pack(side='left',padx=(20,0))
    mlb_box=ttk.Combobox(common_bar,textvariable=quick_mlb,
        values=['不限','必须满破','必须未满破','待确认'],state='readonly',width=14)
    mlb_box.pack(side='left',padx=8);mlb_box.bind('<<ComboboxSelected>>',choose_mlb)
    numbers=ttk.Frame(common);numbers.pack(fill='x',pady=8)
    for i,(key,label) in enumerate([('np_level','宝具等级'),('servant_level','从者等级'),
                                   ('skill1','主技能1'),('skill2','主技能2'),('skill3','主技能3')]):
        line=0 if i<2 else 1;col=i if i<2 else i-2
        box=ttk.Frame(numbers);box.grid(row=line,column=col,sticky='w',padx=(0,12),pady=6)
        ttk.Label(box,text=label).pack(side='left')
        mode,var=rows[key]
        ttk.Combobox(box,textvariable=mode,values=['待确认','不限','指定','至少'],state='readonly',width=6).pack(side='left',padx=3)
        entry=ttk.Entry(box,textvariable=var,width=4);entry.pack(side='left')
        def quick_state(*args,m=mode,w=entry):w.config(state='normal' if m.get() in ('指定','至少') else 'disabled')
        mode.trace_add('write',quick_state);quick_state()
    equipment=ttk.LabelFrame(common,text='助战概念礼装',padding=8);equipment.pack(fill='x',pady=4)
    position=ttk.Frame(equipment);position.pack(fill='x',pady=(0,5))
    ttk.Label(position,text='礼装位置').pack(side='left')
    ttk.Combobox(position,textvariable=ce_slot,values=['主礼装位','任意礼装位'],state='readonly',width=14).pack(side='left',padx=8)
    ttk.Label(position,text='任意礼装位要求同一槽位的指定礼装已满破').pack(side='left')
    equip_picture=ttk.Label(equipment);equip_picture.pack(side='left',padx=(0,10))
    equip_name=tk.StringVar();ttk.Label(equipment,textvariable=equip_name,wraplength=420).pack(anchor='w',pady=6)
    def pick_support_ce():
        selected=choices['craft_essence_id'].get(rows['craft_essence_id'][1].get())
        def apply_ce(picker):
            record=picker.current
            rows['craft_essence_id'][0].set('指定')
            rows['craft_essence_id'][1].set('%s · %s'%(record['id'],record['name']))
            picker.win.destroy();win.grab_set()
        picker=CatalogPicker(workbench,'选择助战礼装',workbench.equips,kind='equip',selected=selected,on_apply=apply_ce)
        picker.win.bind('<Destroy>',lambda ev:win.grab_set() if ev.widget is picker.win and win.winfo_exists() else None,add='+')
    ttk.Button(equipment,text='选择助战礼装（图片 / 名称）',command=pick_support_ce).pack(anchor='w')
    ttk.Label(common,text='从者 + 礼装逐项核对；宝具至少5不接受四宝。\n追加技能0表示未提出要求，不会写成实际等级0。',wraplength=720).pack(anchor='w',pady=5)
    def refresh_common(*args):
        mode,val=rows['relation'];quick_relation.set({'好友':'仅好友','关注':'仅关注','非好友':'仅非好友'}.get(val.get(),'待确认') if mode.get()=='指定' else mode.get())
        mode,val=rows['mlb'];quick_mlb.set({'是':'必须满破','否':'必须未满破'}.get(val.get(),'待确认') if mode.get()=='指定' else mode.get())
        mode,val=rows['craft_essence_id'];identifier=choices['craft_essence_id'].get(val.get())
        if identifier is None and val.get().isdigit():identifier=int(val.get())
        record=workbench.equips.get(identifier,{}) if mode.get()=='指定' else {}
        photo=workbench.photo(record.get('face_url'),(76,76));equip_picture.config(image=photo);equip_picture.image=photo
        equip_name.set(('天堂之孔 / 魔性菩萨' if record and identifier==9402100 else record.get('name','未指定礼装'))+'\n'+quick_mlb.get()+' · 礼装等级由编队槽单独设置')
    for key in ('relation','mlb','craft_essence_id'):
        for var in rows[key]:var.trace_add('write',refresh_common)
    refresh_common()
    shortcuts=ttk.Frame(frame);shortcuts.pack(fill='x',pady=3)
    def set_rules(values):
        for key,mode,value in values:
            rows[key][0].set(mode);rows[key][1].set(str(value))
    ttk.Button(shortcuts,text='必须五宝',command=lambda:set_rules([('np_level','至少',5)])).pack(side='left')
    ttk.Button(shortcuts,text='主动10/10/10',command=lambda:set_rules([('skill%d'%i,'至少',10) for i in range(1,4)])).pack(side='left',padx=4)
    ttk.Button(shortcuts,text='仅好友 + 满破',command=lambda:set_rules([('relation','指定','好友'),('mlb','指定','是')])).pack(side='left')
    summary=tk.Text(frame,height=9,wrap='word');summary.pack(fill='both',expand=True,pady=8)
    def candidate():
        result=deepcopy(e.plan);conditions=deepcopy(old)
        for key,(mode,var) in rows.items():
            if key in dict((k,l) for k,l,_ in EXTRA_FIELDS) and not enabled.get():
                conditions.pop(key,None);continue
            m=MODES[mode.get()];value=None
            if m in ('eq','min'):
                options=choices.get(key);text=var.get().strip()
                if options:
                    if text in options:value=options[text]
                    elif key in ID_FIELDS and text.isdigit() and int(text) in options.values():value=int(text)
                    else:raise ValueError('请从资料候选中选择：'+dict((k,l) for k,l,_ in FIELDS+EXTRA_FIELDS)[key])
                else:value=int(text)
            conditions[key]=dict(mode=m,value=value)
        result['support_conditions']=conditions
        if ce_slot.get()=='任意礼装位':
            identity=conditions['craft_essence_id'];mlb=conditions['mlb']
            if identity['mode']!='eq' or mlb!=dict(mode='eq',value=True):
                raise ValueError('任意礼装位请指定礼装，并选择必须满破')
            result['support_ce_slot']=dict(mode='any',id=identity['value'],mlb=True)
            for key in ('craft_essence_id','mlb'):conditions[key]=dict(mode='any',value=None)
        else:result.pop('support_ce_slot',None)
        for m in result['party']:m['is_support']=m['party_member_id']==candidates[member.get()] if candidates[member.get()] else None
        result=sync_support_equipment(result,workbench.equips)
        validate(result);return result
    def preview():
        try:text=support_summary(candidate(),workbench.catalog,workbench.equips)
        except ValueError as exc:text='尚未保存：'+str(exc)
        summary.config(state='normal');summary.delete('1.0','end');summary.insert('end',text);summary.config(state='disabled')
    def apply():
        try:e.plan=candidate();e.show_turn();win.destroy()
        except ValueError as exc:e.error(exc)
    buttons=ttk.Frame(frame);buttons.pack(fill='x')
    ttk.Button(buttons,text='预览条件摘要',command=preview).pack(side='left')
    ttk.Button(buttons,text='保存助战条件',command=apply).pack(side='right')
    ttk.Label(frame,text='所有要求逐项同时满足；五宝不接受四宝或未知。截图候选不等于已自动借用。').pack(anchor='w')
    for mode,value in rows.values():
        mode.trace_add('write',lambda *args:preview())
        value.trace_add('write',lambda *args:preview())
    member.trace_add('write',lambda *args:preview())
    enabled.trace_add('write',lambda *args:preview())
    ce_slot.trace_add('write',lambda *args:preview())
    preview()
    return dict(window=win,rows=rows,member=member,extra_enabled=enabled,ce_slot=ce_slot,preview=preview,apply=apply)
