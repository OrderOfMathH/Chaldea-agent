"""Native enemy cards in the original editor; all clicks edit plan data only."""
from copy import deepcopy
import tkinter as tk
from tkinter import ttk,messagebox
from enemy_targets import new_enemy_draft,add_enemy,remove_enemy,EnemyReferenceError,diagnostics
from enemy_editor import contexts,matching,set_target,update_enemy,add_retirement_draft

INTERACTIONS={'待确认':None,'使用当前焦点':'current_focus','独立选人窗':'selection_dialog','无单体目标（全体）':'no_target'}
POLICIES={'按指定目标核验':'explicit','仅现场可靠唯一时免索敌':'game_auto_unique'}


class EnemyTargetPanel(ttk.Frame):
    def __init__(self,parent,editor):
        super(EnemyTargetPanel,self).__init__(parent,padding=10);self.editor=editor
        viewport=tk.Canvas(self,highlightthickness=0)
        horizontal=ttk.Scrollbar(self,orient='horizontal',command=viewport.xview);horizontal.pack(side='bottom',fill='x')
        vertical=ttk.Scrollbar(self,command=viewport.yview);vertical.pack(side='right',fill='y')
        viewport.config(xscrollcommand=horizontal.set,yscrollcommand=vertical.set);viewport.pack(fill='both',expand=True)
        body=ttk.Frame(viewport);window=viewport.create_window((0,0),window=body,anchor='nw');self.viewport=viewport
        body.bind('<Configure>',lambda event:viewport.config(scrollregion=viewport.bbox('all')))
        viewport.bind('<Configure>',lambda event:viewport.itemconfigure(window,width=max(800,event.width)))
        self.current=tk.StringVar();self.choice_var=tk.StringVar();self.interaction=tk.StringVar(value='待确认');self.effect=tk.StringVar(value='单体')
        bar=ttk.Frame(body);bar.pack(fill='x')
        ttk.Label(bar,text='敌方目标 · 计划配置',font=('Microsoft YaHei UI',13,'bold')).pack(side='left')
        self.init_button=ttk.Button(bar,text='启用当前草稿敌方配置',command=self.initialize);self.init_button.pack(side='right')
        self.add_button=ttk.Button(bar,text='添加敌人',command=lambda:self.edit_enemy());self.add_button.pack(side='right',padx=5)
        ttk.Label(body,text='圆圈只选择当前用途的一个敌人。现场已锁定：待验证 · 这里不读取或操作模拟器。',foreground='#647285').pack(anchor='w',pady=(5,7))
        scope=ttk.Frame(body);scope.pack(fill='x')
        ttk.Label(scope,text='正在配置').pack(side='left')
        self.context_box=ttk.Combobox(scope,textvariable=self.current,state='readonly',width=58);self.context_box.pack(side='left',padx=6)
        self.context_box.bind('<<ComboboxSelected>>',lambda event:self.reload())
        ttk.Button(scope,text='核对目标并另存',command=lambda:editor.save(bind_enemy=True)).pack(side='right')
        controls=ttk.Frame(body);controls.pack(fill='x',pady=6)
        ttk.Label(controls,text='技能范围').pack(side='left')
        self.effect_box=ttk.Combobox(controls,textvariable=self.effect,values=['单体','全体'],state='readonly',width=7);self.effect_box.pack(side='left',padx=4)
        ttk.Label(controls,text='敌方选人方式').pack(side='left')
        self.mode_box=ttk.Combobox(controls,textvariable=self.interaction,values=list(INTERACTIONS),state='readonly',width=21);self.mode_box.pack(side='left',padx=4)
        ttk.Button(controls,text='应用交互设置',command=self.apply_mode).pack(side='left')
        view=ttk.Frame(body);view.pack(fill='x',pady=4)
        ttk.Label(view,text='本回合Wave / 出现批次').pack(side='left')
        self.batch=tk.StringVar();self.batch_box=ttk.Combobox(view,textvariable=self.batch,state='readonly',width=18)
        self.batch_box.pack(side='left',padx=4);self.batch_box.bind('<<ComboboxSelected>>',lambda event:self.reload())
        self.show_other=tk.BooleanVar(value=False)
        ttk.Checkbutton(body,text='显示其他Wave / 批次及上下文待确认条目（只供编辑，不计当前）',variable=self.show_other,command=self.reload).pack(anchor='w')
        self.policy=tk.StringVar(value=next(iter(POLICIES)))
        ttk.Combobox(view,textvariable=self.policy,values=list(POLICIES),state='readonly',width=27).pack(side='left',padx=4)
        ttk.Button(view,text='应用目标策略',command=lambda:self.choose(self.choice_var.get() or None)).pack(side='left')
        ttk.Label(body,text='唯一策略仍须现场数量完整、实体可靠唯一；技能必要确认流程保留。多敌用指定目标，未知不选左一。',foreground='#647285').pack(anchor='w')
        self.plan_status=tk.StringVar();ttk.Label(body,textvariable=self.plan_status,foreground='#007c83',wraplength=880).pack(anchor='w',pady=4)
        self.cards=ttk.Frame(body);self.cards.pack(fill='x',pady=4)
        self.details=tk.StringVar();ttk.Label(body,textvariable=self.details,wraplength=900,foreground='#596579').pack(anchor='w',pady=5)
        ttk.Separator(body).pack(fill='x',pady=5)
        self.blockers=tk.Text(body,height=7,wrap='word',state='disabled',background='#f5f7fa',relief='flat')
        self.blockers.pack(fill='both',expand=True)
        footer=ttk.Frame(body);footer.pack(fill='x',pady=5)
        ttk.Button(footer,text='原预检 / 定位问题',command=editor.check).pack(side='left')
        ttk.Button(footer,text='撤销修改',command=lambda:editor.undo(-1)).pack(side='left',padx=4)
        ttk.Label(footer,text='显示的是计划；无现场HP、Break或Buff读数。').pack(side='right')

    def context(self):return self.options.get(self.current.get())

    def reload(self):
        e=self.editor;p=e.plan;self.options=dict(contexts(p,e.index));old=self.current.get()
        self.context_box.config(values=list(self.options));self.current.set(old if old in self.options else next(iter(self.options)))
        context=self.context();found=matching(p,e.index,context);s=found[0] if len(found)==1 else {}
        self.choice_var.set(s.get('enemy_ref') or '')
        self.effect.set('全体' if s.get('effect_scope')=='all' else '单体')
        self.interaction.set(next((k for k,v in INTERACTIONS.items() if v==s.get('interaction')),'待确认'))
        self.policy.set(next((k for k,v in POLICIES.items() if v==s.get('policy')),next(iter(POLICIES))))
        skill=context[0]=='skill';self.effect_box.config(state='readonly' if skill else 'disabled');self.mode_box.config(state='readonly' if skill else 'disabled')
        ext=p.get('enemy_targets');enabled=isinstance(ext,dict)
        self.init_button.config(state='disabled' if enabled else 'normal');self.add_button.config(state='normal' if enabled else 'disabled')
        for widget in self.cards.winfo_children():widget.destroy()
        rows=(ext or {}).get('enemies',[])
        wave=p['turns'][e.index]['wave']
        batches=list(dict.fromkeys(r.get('appearance_id') for r in rows if r.get('wave')==wave and r.get('appearance_id')))
        self.batch_box.config(values=batches)
        if getattr(self,'last_scope',None)!=(p['plan_id'],e.index,context):
            self.batch.set(s.get('appearance_id') if s.get('appearance_id') in batches else (batches[0] if batches else ''))
        elif self.batch.get() not in batches:self.batch.set(batches[0] if batches else '')
        self.last_scope=(p['plan_id'],e.index,context)
        active=[r for r in rows if r.get('wave')==wave and r.get('appearance_id')==self.batch.get() and self.batch.get()]
        inactive=[r for r in rows if r not in active]
        self.applicable_ids={r['enemy_id'] for r in active}
        self.layout_count=len(active)
        if not enabled:
            boss=(p.get('scenario_review') or {}).get('boss_targeting') or {}
            ttk.Label(self.cards,text='旧文件未含敌方名单。保留原唯一Boss / game_auto策略。' if boss.get('selection')=='game_auto' else '旧文件未含敌方名单；查看此页不会添加字段。').pack(pady=20)
        self.radio_buttons={}
        for i,enemy in enumerate(active+(inactive if self.show_other.get() else [])):
            applicable=enemy['enemy_id'] in self.applicable_ids
            selected=enemy['enemy_id']==self.choice_var.get();bg='#e2f5f3' if selected else '#f3f6fa'
            card=tk.Frame(self.cards,bg=bg,highlightthickness=2,highlightbackground='#119c93' if selected else '#cbd5df')
            card.grid(row=i//3,column=i%3,sticky='nsew',padx=4,pady=3);self.cards.columnconfigure(i%3,weight=1)
            ident=enemy['enemy_id'];name=enemy.get('display_name') or '未命名敌人（占位）'
            radio=tk.Radiobutton(card,text=name,variable=self.choice_var,value=ident,background=bg,activebackground=bg,
                tristatevalue='__unused_mixed__',font=('Microsoft YaHei UI',11,'bold'),anchor='w',wraplength=245,command=lambda ref=ident:self.choose(ref))
            radio.pack(fill='x',padx=5,pady=4);self.radio_buttons[ident]=radio
            if not applicable or len(active)>6 or (skill and s.get('effect_scope')=='all'):radio.config(state='disabled')
            tk.Label(card,text='本Wave / 批次（计划）' if applicable else '其他Wave / 批次或上下文待确认 · 不计当前',bg=bg,fg='#647285' if applicable else '#a26000').pack()
            record=self.record(enemy);photo=self.local_face(record)
            if photo:ttk.Label(card,image=photo).pack()
            else:tk.Label(card,text='◇\n文字占位 / 无匹配本地图',font=('Microsoft YaHei UI',10),height=3,bg=bg,fg='#8190a0').pack(fill='x')
            cls=enemy.get('display_class') or (record or {}).get('class_name') or '未设置'
            tk.Label(card,text='职阶：%s（资料/计划）\nWave %s · 出现 %s'%(cls,enemy.get('wave') or '待确认',enemy.get('appearance_id') or '待确认'),bg=bg).pack(pady=3)
            tk.Label(card,text=ident,bg=bg,fg='#778698',font=('Consolas',8),wraplength=260).pack()
            ref=enemy.get('data_ref') or {}
            tk.Label(card,text=('来源：%s %s #%s'%(ref.get('provider'),ref.get('region'),ref.get('record_id'))) if ref else '来源：手工占位 / 未绑定资料',bg=bg,fg='#647285',wraplength=260).pack()
            row=ttk.Frame(card);row.pack(fill='x',padx=4,pady=5)
            ttk.Button(row,text='编辑',command=lambda ref=ident:self.edit_enemy(ref)).pack(side='left',expand=True,fill='x')
            ttk.Button(row,text='删除',command=lambda ref=ident:self.delete_enemy(ref)).pack(side='left',expand=True,fill='x',padx=3)
        name=next((r.get('display_name') or r['enemy_id'] for r in rows if r['enemy_id']==s.get('enemy_ref')),None)
        self.plan_status.set('当前用途：%s\n计划目标：%s · 现场已锁定：待验证'%(self.current.get(),'全体效果（不改变攻击焦点意图）' if s.get('effect_scope')=='all' else name or '待选择；不默认选左一'))
        self.details.set('Wave %s / %s：配置 %d 个；其他上下文 %d 个；名单合计 %d（均不是现场数量）。\n%s\n'
            '展示顺序不是屏幕坐标或命中区；技能、攻击、Break/状态分别保存。'%(wave,self.batch.get() or '待确认',len(active),len(inactive),len(rows),
            '超出已支持的同时在场1–6布局；停止目标点选，请修复出现上下文。' if len(active)>6 else '1–6敌计划布局；现场焦点、数量和身份均待验证。'))
        from status_rules import diagnostics as state_diagnostics
        lines=diagnostics(p,'configuration')+diagnostics(p,'executor_support')+state_diagnostics(p,'executor_support')
        self.blockers.config(state='normal');self.blockers.delete('1.0','end')
        self.blockers.insert('end','\n'.join('%s · %s: %s'%(r['code'],r['path'],r['message']) for r in lines) or '未启用新合同；原计划能力与现场另行检查。')
        self.blockers.config(state='disabled')
        def wheel(event):
            self.viewport.yview_scroll(-int(event.delta/120),'units');return 'break'
        def install(widget):
            if widget.winfo_class() not in ('TCombobox','Text'):widget.bind('<MouseWheel>',wheel)
            for child in widget.winfo_children():install(child)
        install(self.cards)

    def record(self,enemy):
        ref=enemy.get('data_ref') or {};work=self.editor.visual
        if work is None or ref.get('provider')!='atlasacademy':return None
        try:r=work.catalog.get(int(ref.get('record_id')))
        except (ValueError,TypeError):return None
        return r if r and r['region']==ref.get('region') and r['source_sha256']==ref.get('revision') else None

    def local_face(self,record):
        work=self.editor.visual
        if not record or work is None:return None
        key=(record.get('face_urls',{}).get('1') or record.get('faces',{}).get('1'))
        try:
            import hashlib
            store=work.asset_images.store
            cached=store.folder/'display-cache/atlas'/(hashlib.sha256(str(key).encode('utf-8')).hexdigest()+'.png')
            if not store.path(key).is_file() and not cached.is_file():return None
        except (ValueError,TypeError):return None
        return work.photo(key,(48,54))

    def changed(self,p,message):
        self.editor.plan=p;self.editor.show_turn();self.editor.status.set(message+'；仅改计划，可撤销，尚未现场验证。')

    def initialize(self):
        e=self.editor
        try:e.commit();self.changed(new_enemy_draft(e.plan,e.plan['turns'][e.index]['wave'],'initial'),'已明确启用当前草稿的敌方名单')
        except ValueError as exc:e.error(exc)

    def choose(self,enemy_id):
        e=self.editor
        try:
            e.commit();context=self.context();replace=False
            all_effect=context[0]=='skill' and self.effect.get()=='全体'
            if not all_effect and (enemy_id not in self.applicable_ids or self.layout_count>6):raise ValueError('目标不属于当前Wave/出现批次，或该上下文超出1–6布局；请先修复，不降级选左一。')
            if context[0]=='skill':
                a=next(a for key in ('regular_actions','sl_actions') for a in (e.plan['turns'][e.index].get(key) or []) if a['action_id']==context[2])
                replace=a.get('target_ref') is not None
            elif context[0]=='break_check':replace=e.plan['turns'][e.index]['result_requirements'].get('break_target') is not None
            if replace and not messagebox.askyesno('替换此用途的旧目标','此动作/Break已有旧目标。是否仅将此用途改为所选逻辑敌人？其他目标不变。',parent=self.winfo_toplevel()):self.reload();return
            p=set_target(e.plan,e.index,context,enemy_id,INTERACTIONS[self.interaction.get()], 'all' if self.effect.get()=='全体' else 'single',replace,POLICIES[self.policy.get()])
            self.changed(p,'已设置 '+self.current.get())
        except (ValueError,KeyError,StopIteration) as exc:self.reload();e.error(exc)

    def apply_mode(self):
        if self.context()[0]!='skill':self.editor.status.set('交互设置只用于所选技能；攻击和结果使用各自固定合同。');return
        self.choose(self.choice_var.get() or None)

    def edit_enemy(self,enemy_id=None):
        e=self.editor;e.commit();old=next((r for r in (e.plan.get('enemy_targets') or {}).get('enemies',[]) if r['enemy_id']==enemy_id),{})
        win,frame=e.dialog('编辑敌人（计划）' if enemy_id else '添加敌人（计划）')
        win.geometry('570x490')
        name=tk.StringVar(value=old.get('display_name') or '');wave=tk.StringVar(value=str(old.get('wave') or e.plan['turns'][e.index]['wave']))
        appearance=tk.StringVar(value=old.get('appearance_id') if enemy_id else self.batch.get() or 'initial');cls=tk.StringVar(value=old.get('display_class') or '')
        for label,var in [('名称 / 自定义别名',name),('配置Wave（留空待确认）',wave),('出现批次（留空待确认）',appearance),('展示职阶（可选）',cls)]:
            row=ttk.Frame(frame);row.pack(fill='x',pady=6);ttk.Label(row,text=label,width=24).pack(side='left');ttk.Entry(row,textvariable=var,width=26).pack(side='left')
        count=tk.StringVar(value='1')
        if enemy_id is None:
            row=ttk.Frame(frame);row.pack(fill='x',pady=5)
            ttk.Label(row,text='新增数量（各自独立ID）',width=24).pack(side='left')
            ttk.Spinbox(row,from_=1,to=6,textvariable=count,width=6).pack(side='left')
        ref=[deepcopy(old.get('data_ref'))];status=tk.StringVar(value='已有资料引用；仅展示，不是现场身份' if ref[0] else '无匹配资料：使用文字占位，普通怪/NPC无需选从者')
        ttk.Label(frame,textvariable=status,wraplength=490).pack(pady=8)
        def pick():
            from catalog_picker import CatalogPicker
            work=e.visual
            if work is None:e.error(ValueError('本地资料库不可用；仍可保存文字占位'));return
            def apply(picker):
                r=picker.current
                if not r:return
                ref[0]=dict(provider='atlasacademy',region=r['region'],record_id=str(r['svt_id']),revision=r['source_sha256'])
                if not name.get().strip():name.set(r['name'])
                if not cls.get():cls.set(r.get('class_name') or '')
                status.set('已明确选择资料：%s #%s（静态头像，不代表游戏识别）'%(r['name'],r['svt_id']))
                picker.win.destroy();win.grab_set()
            return CatalogPicker(work,'敌人资料头像 · 普通怪可取消并使用文字占位',work.catalog,on_apply=apply)
        ttk.Button(frame,text='选择本地资料头像',command=pick).pack(pady=4)
        def clear():ref[0]=None;status.set('已清除资料引用，保存后使用文字占位')
        ttk.Button(frame,text='使用文字占位',command=clear).pack(pady=4)
        def apply():
            try:
                w=int(wave.get()) if wave.get().strip() else None
                if w is not None and w<1:raise ValueError('Wave须正整数或留空待确认')
                p=e.plan;n=int(count.get())
                if not 1<=n<=6:raise ValueError('一次新增数量须1–6，不限制跨Wave名单总数')
                for i in range(n if enemy_id is None else 1):
                    if enemy_id is None:p=add_enemy(p);ident=p['enemy_targets']['enemies'][-1]['enemy_id']
                    else:ident=enemy_id
                    label=name.get().strip()
                    if n>1:label=(label or '敌人占位')+' '+str(i+1)
                    p=update_enemy(p,ident,label,w,appearance.get().strip() or None,cls.get().strip(),ref[0])
                self.changed(p,'敌人配置已保存到当前草稿');win.destroy()
            except ValueError as exc:e.error(exc)
        ttk.Button(frame,text='保存敌人',command=apply).pack(pady=10)
        return dict(window=win,name=name,wave=wave,appearance=appearance,display_class=cls,count=count,apply=apply,pick=pick)

    def delete_enemy(self,enemy_id):
        e=self.editor
        try:
            e.commit();candidate=remove_enemy(e.plan,enemy_id)
            if not messagebox.askyesno('删除未引用敌人','仅从当前草稿删除此未引用敌人？可撤销。',parent=self.winfo_toplevel()):return
            self.changed(candidate,'已删除未引用敌人')
        except EnemyReferenceError as exc:
            win,frame=e.dialog('敌人仍被引用 · 先修复或取消')
            ttk.Label(frame,text='不会删除或改指其他敌人。请先在对应用途修复以下引用：',wraplength=650).pack()
            text=tk.Text(frame,width=82,height=10,wrap='word');text.pack();text.insert('end','\n'.join(exc.paths));text.config(state='disabled')
            ttk.Button(frame,text='取消（不改）',command=win.destroy).pack(pady=8)
        except ValueError as exc:e.error(exc)

    def retirement(self):
        e=self.editor;e.commit();win,frame=e.dialog('退场 + 实际补位 · 待确认草稿')
        names={'%s · %s'%(m['display_name'] or '未命名',m['party_member_id']):m['party_member_id'] for m in e.plan['party']}
        retire=e.choice(frame,'指定退场角色',list(names),'');enter=e.choice(frame,'指定后排上场角色',list(names),'')
        phases={'待确认':None,'Break即时结算后':'after_break_trigger','敌方行动后':'after_enemy_action','下一我方回合':'next_player_turn'}
        phase=e.choice(frame,'事件阶段',list(phases),'待确认')
        ttk.Label(frame,text='只新增当前回合的v2待审规则。精确敌方动作/原因/槽位/存活要求、恢复点/窗口/扰动/预算仍待确认；不预测实际补位。\n已有v1将显式升级副本，原规则保留；原有珠T1禁止追加。',wraplength=610).pack(pady=12)
        def apply():
            try:
                if (e.plan.get('status_rules') or {}).get('schema_version')=='automata-status-rules-1':
                    if not messagebox.askyesno('明确升级v2','退场和实际补位须将当前草稿从v1升级到v2。保留旧规则，需重新审阅/绑定；取消不改。',parent=win):return
                self.changed(add_retirement_draft(e.plan,e.index,names[retire.get()],names[enter.get()],phases[phase.get()]),'已添加退场补位待审规则');win.destroy()
            except (ValueError,KeyError) as exc:e.error(exc)
        ttk.Button(frame,text='添加当前回合待确认条件',command=apply).pack(pady=8)
        return dict(window=win,retire=retire,enter=enter,phase=phase,apply=apply)
