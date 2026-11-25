"""Image-led authoring UI embedded in the existing PlanEditor, no game inputs."""
from copy import deepcopy
import tkinter as tk
from tkinter import ttk, messagebox
from PIL import Image, ImageTk
from plan_builders import planned_front, skill_action
from turn_plan import make_group
from visual_model import read_catalog, set_servant, video_sample, execution_preview
from atlas_catalog import search_records, describe_record
from loadout import choose_skill, selected_skill, skill_summary, choose_master
import json
from display_assets import TkImages
from party_loadout import equipment_catalog, support_summary
from loadout_dialogs import choose_servant, choose_equipment, support_dialog
from master_skill_panel import MasterSkillPanel, validate_master_change, preview_master_change


class VisualWorkbench(ttk.Frame):
    def __init__(self, master, editor):
        super(VisualWorkbench,self).__init__(master,padding=8)
        self.editor=editor; self.catalog=read_catalog(editor.root); self.images={}
        self.asset_images=TkImages(self,editor.root)
        self.equipment_data=equipment_catalog(editor.root)
        self.equips={r['id']:r for r in self.equipment_data['craft_essences']}
        viewport=tk.Canvas(self,highlightthickness=0)
        horizontal=ttk.Scrollbar(self,orient='horizontal',command=viewport.xview)
        horizontal.pack(side='bottom',fill='x')
        viewport.config(xscrollcommand=horizontal.set)
        scroll=ttk.Scrollbar(self,orient='vertical',command=viewport.yview)
        scroll.pack(side='right',fill='y');viewport.pack(fill='both',expand=True)
        viewport.config(yscrollcommand=scroll.set)
        content=ttk.Frame(viewport);window=viewport.create_window((0,0),window=content,anchor='nw')
        content.bind('<Configure>',lambda event:viewport.config(scrollregion=viewport.bbox('all')))
        viewport.bind('<Configure>',lambda event:viewport.itemconfigure(window,width=max(event.width,850)))
        self.viewport=viewport
        def wheel(event):
            widget=self.winfo_containing(event.x_root,event.y_root)
            while widget is not None and widget is not self:widget=getattr(widget,'master',None)
            if widget is self:viewport.yview_scroll(-int(event.delta/120),'units')
        self.winfo_toplevel().bind('<MouseWheel>',wheel,add='+')
        enemy_bar=ttk.Frame(content);enemy_bar.pack(fill='x',pady=(0,6))
        ttk.Button(enemy_bar,text='敌方卡片 / 单选目标',command=lambda:editor.select_tab('敌方目标')).pack(side='left')
        self.enemy_summary=tk.StringVar();ttk.Label(enemy_bar,textvariable=self.enemy_summary,foreground='#007c83',wraplength=650).pack(side='left',padx=8)
        templates=ttk.Frame(content);templates.pack(fill='x',pady=(0,5))
        ttk.Button(templates,text='载入02六人模板',command=self.party_template).pack(side='left')
        ttk.Label(templates,text='六人编队 · 1–3前排 / 4–6后排 · 助战礼装独立设置').pack(side='left',padx=8)
        toolbar=ttk.Frame(content);toolbar.pack(fill='x')
        ttk.Button(toolbar,text='载入视频阵容草稿',command=self.sample).pack(side='left')
        ttk.Button(toolbar,text='添加宝具 / 指令卡组',command=self.cards).pack(side='left',padx=5)
        ttk.Button(toolbar,text='完整执行预览',command=self.preview).pack(side='left')
        ttk.Button(toolbar,text='御主礼装',command=self.master_code).pack(side='left',padx=5)
        ttk.Button(toolbar,text='输入剧本 / Automata交接',command=lambda:editor.notebook.select(editor.script_panel)).pack(side='left',padx=5)
        ttk.Label(content,text='点击头像选从者；点击技能图标，再选择目标。所有操作只修改剧本。').pack(anchor='w',pady=4)
        options=ttk.Frame(content);options.pack(fill='x',pady=3)
        ttk.Button(options,text='助战条件',command=lambda:support_dialog(self)).pack(side='left')
        from support_vision_panel import open_support_vision
        ttk.Button(options,text='助战识图检查',command=lambda:open_support_vision(self)).pack(side='left',padx=3)
        ttk.Button(options,text='图片状态 / 重试',command=self.image_status).pack(side='left',padx=4)
        ttk.Button(options,text='调整初始站位',command=editor.edit_party).pack(side='left',padx=5)
        self.offline=tk.BooleanVar(value=not self.asset_images.store.online)
        ttk.Checkbutton(options,text='图片离线模式',variable=self.offline,command=lambda:setattr(self.asset_images.store,'online',not self.offline.get())).pack(side='left')
        self.loadout_status=tk.StringVar();ttk.Label(options,textvariable=self.loadout_status,wraplength=580).pack(side='left',padx=8)
        self.large_art=tk.BooleanVar(value=False)
        ttk.Checkbutton(templates,text='大图编队',variable=self.large_art,command=self.refresh).pack(side='right')
        self.party_box=ttk.Frame(content);self.party_box.pack(fill='x')
        self.front_status=tk.StringVar()
        ttk.Label(content,textvariable=self.front_status,wraplength=850).pack(anchor='w',pady=(6,0))
        self.skills_box=ttk.Frame(content);self.skills_box.pack(fill='x',pady=4)
        self.master_skills=MasterSkillPanel(content,self);self.master_skills.pack(fill='x',pady=(4,8))
        lower=ttk.Frame(content);lower.pack(fill='both',expand=True)
        self.timeline=tk.Listbox(lower,height=5,exportselection=False)
        self.timeline.pack(side='left',fill='both',expand=True)
        controls=ttk.Frame(lower);controls.pack(side='right',fill='y',padx=4)
        actions=[('修改 / 目标',self.edit),('上移',lambda:self.move(-1)),('下移',lambda:self.move(1)),('删除',self.remove),
                 ('换人…',self.master_skills.open_swap),
                 ('复制一步',lambda:editor.copy_item('regular_actions',True) if self.select() is not None else None),
                 ('撤销修改',lambda:editor.undo(-1))]
        for i,(label,fn) in enumerate(actions):
            ttk.Button(controls,text=label,command=fn).grid(row=i//2,column=i%2,sticky='ew',padx=1,pady=1)
        lower.pack_configure(before=self.party_box)
        self.hint=tk.StringVar();ttk.Label(content,textvariable=self.hint,wraplength=850).pack(anchor='w',pady=4)

    def image_status(self):
        e=self.editor;win,frame=e.dialog('图片缓存状态 · 展示素材')
        win.geometry('850x540')
        ttk.Label(frame,text='当前访问过的图片；未映射占位符不会猜用其他素材。失败不会自动循环请求。').pack(anchor='w')
        listing=ttk.Treeview(frame,columns=('status',),show='tree headings',height=15)
        listing.heading('#0',text='图像来源 / 名称');listing.heading('status',text='状态 / 失败原因')
        listing.column('#0',width=360);listing.column('status',width=400)
        scrollbar=ttk.Scrollbar(frame,command=listing.yview);scrollbar.pack(side='right',fill='y')
        listing.config(yscrollcommand=scrollbar.set);listing.pack(fill='both',expand=True)
        keys=[]
        def refresh():
            listing.delete(*listing.get_children());keys[:]=list(self.asset_images.store.states)
            for i,key in enumerate(keys):listing.insert('','end',iid=str(i),text=str(key[0] or '未选图像'),values=(self.asset_images.store.states[key],))
        def retry():
            for item in listing.selection():
                key,size=keys[int(item)];self.asset_images.retry(key,size,refresh=True)
            refresh()
        ttk.Button(frame,text='刷新状态',command=refresh).pack(side='left',pady=5)
        ttk.Button(frame,text='重试选中图片',command=retry).pack(side='right',pady=5)
        refresh()

    def photo(self, relative, size):
        return self.asset_images.photo(relative,size)

    def record(self, member):
        ref=member.get('data_ref') or {};record=self.catalog.get(ref.get('svt_id'))
        return record if record and record['region']==ref.get('region') else None

    def face(self, member, size=(58,64)):
        r=self.record(member)
        asc=(member.get('data_ref') or {}).get('display_ascension','1')
        return self.photo((r.get('face_urls',{}).get(asc) or r['faces'].get(asc)) if r else None,size)

    def refresh(self):
        e=self.editor
        from enemy_targets import selection_for
        ext=e.plan.get('enemy_targets');s=selection_for(e.plan,e.plan['turns'][e.index]['turn_id'],'attack')
        name=next((v.get('display_name') or v['enemy_id'] for v in (ext or {}).get('enemies',[]) if s and v['enemy_id']==s.get('enemy_ref')),'待选择')
        self.enemy_summary.set('计划敌人 %d · 本回合攻击：%s · 现场待验证'%(len(ext['enemies']),name) if isinstance(ext,dict) else '旧计划目标策略保留 · 现场待验证')
        scroll_position=self.viewport.yview()[0]
        for box in (self.party_box,self.skills_box):
            for w in box.winfo_children():w.destroy()
        members={m['party_member_id']:m for m in e.plan['party']}
        for col in range(6):self.party_box.columnconfigure(col,weight=0,uniform='')
        for i,m in enumerate(sorted(e.plan['party'],key=lambda p:p.get('initial_slot') or 99)):
            support=m.get('is_support') is True;record=self.record(m) or {};ref=m.get('data_ref') or {}
            accent='#fff0bb' if support else '#edf2f8'
            card=tk.Frame(self.party_box,bg=accent,highlightthickness=2,
                          highlightbackground='#d5a52e' if support else '#bbc8d7')
            card.grid(row=0,column=i,sticky='nsew',padx=2,pady=3)
            label='%s %s%s'%('前排' if (m.get('initial_slot') or 9)<=3 else '后排',m.get('initial_slot') or '?',' · 助战' if support else '')
            tk.Label(card,text=label,bg=accent,font=('Microsoft YaHei UI',10,'bold')).pack(fill='x')
            asc=ref.get('display_ascension','1');portrait=record.get('portrait_urls',{}).get(asc)
            size=(112,188) if self.large_art.get() else (72,96)
            art=self.photo(portrait,size) if portrait else self.face(m,size)
            tk.Button(card,text=m['display_name'] or '选择从者',image=art,compound='top',
                      wraplength=122,width=128,bg='#ffffff',relief='flat',
                      command=lambda mid=m['party_member_id']:self.choose(mid)).pack(fill='x',padx=2)
            ce=m.get('craft_essence') or {};ce_record=self.equips.get(ce.get('id'),{})
            ce_name=ce.get('display_name') or '设置概念礼装'
            tk.Label(card,text='助战礼装' if support else '概念礼装',bg=accent).pack(fill='x',pady=(3,0))
            tk.Button(card,text=ce_name+'\n等级%s · %s'%(ce.get('level') or '未设',
                {True:'满破',False:'未满破',None:'满破未设'}[ce.get('mlb')]),
                image=self.photo(ce_record.get('face_url'),(52,52) if self.large_art.get() else (32,32)),compound='top',width=128,wraplength=124,
                bg='#ffffff',relief='flat',command=lambda mid=m['party_member_id']:choose_equipment(self,mid)).pack(fill='x',padx=2,pady=2)
            combat='不限' if support and (e.plan.get('support_conditions') or {}).get('ascension',{}).get('mode')=='any' else (ref.get('combat_ascension') or '待确认')
            tk.Label(card,text='灵基：展示%s / 实战%s'%(ref.get('display_ascension','?'),combat),
                     bg=accent,font=('Microsoft YaHei UI',8),wraplength=128).pack(fill='x',pady=3)
            self.party_box.columnconfigure(i,weight=1,uniform='party')
        self.front_status.set('从者技能 · 本回合已排动作后的推算前排（上方六人卡片保留初始编队）')
        try: front=planned_front(e.plan,e.index)
        except ValueError as exc:
            front=[];ttk.Label(self.skills_box,text=str(exc)).pack()
        for col,mid in enumerate(front):
            if mid not in members:continue
            m=members[mid];r=self.record(m)
            box=ttk.LabelFrame(self.skills_box,text='%d号位 · %s'%(col+1,m['display_name'] or mid),padding=4)
            box.grid(row=0,column=col,sticky='nsew',padx=2);self.skills_box.columnconfigure(col,weight=1)
            skills=[]
            for number in range(1,4):
                variants=[s for s in r['skills'] if s['number']==number] if r else []
                selected,level,stale=selected_skill(m,r,number) if r else (None,None,False)
                if selected:
                    chosen=dict(selected);chosen['name']+=' Lv%s%s'%(level if level is not None else '?',' 待复核' if stale else '')
                    skills.append(chosen)
                else:
                    skills.append(variants[0] if len(variants)==1 else dict(number=number,
                        name='%d个候选版本'%len(variants) if variants else '技能 %d'%number))
            for j,s in enumerate(skills):
                icon=self.photo(s.get('icon_url') or s.get('icon'),(37,37))
                tk.Button(box,text='%d %s'%(s['number'],s['name']),image=icon,
                          compound='top',wraplength=65,width=68 if icon else 12,bg='#ffffff',relief='groove',
                          command=lambda a=mid,n=s['number']:self.target(a,n)).grid(row=j//3,column=j%3,sticky='nsew',padx=1)
                box.columnconfigure(j%3,weight=1)
        master=e.plan.get('mystic_code') or {}
        self.master_skills.refresh()
        supports=[m for m in e.plan['party'] if m.get('is_support') is True]
        self.loadout_status.set('助战 %d 人%s · 御主：%s Lv%s'%(len(supports),'（草稿）' if len(supports)!=1 else '',master.get('display_name') or '待确认',master.get('level') or '?'))
        self.timeline.delete(0,'end')
        actions=e.plan['turns'][e.index]['regular_actions']
        for i,a in enumerate(actions or [],1):self.timeline.insert('end','%02d  %s'%(i,e.describe_action(a)))
        self.hint.set('T%d：%d 个技能/换人，%d 个攻击组。SL / Break 在对应页配置。执行位置：尚未开始。' %
                      (e.index+1,len(actions or []),len(e.plan['turns'][e.index]['groups'])))
        # Rebuilding portraits temporarily shrinks the canvas and clamps its view.
        # Restore the user's place after the new geometry has settled.
        self.update_idletasks();self.viewport.yview_moveto(scroll_position)

    def sample(self):
        e=self.editor
        if not e.may_discard():return
        e.run_panel.reset_document()
        e.plan=video_sample(self.catalog);e.path=None;e.index=0;e.title_var.set(e.plan['title']);e.refresh_turns()
        e.status.set('已载入视频六人阵容和已确认配卡组。技能待录入；助战、灵基及目标需校对。')

    def party_template(self):
        from party_template import build
        e=self.editor
        if not e.may_discard():return
        e.run_panel.reset_document()
        e.plan=build(e.root);e.path=None;e.index=0;e.title_var.set(e.plan['title']);e.refresh_turns()
        e.status.set('已载入02的T1与六人编队；UI05模板：五宝、10/10/10、仅好友、至少70级、天堂之孔满破。请另存。')

    def choose(self,mid):
        self.picker=choose_servant(self,mid)
        return self.picker

    def target(self,actor,number):
        e=self.editor;e.commit();win,frame=e.dialog('技能 %d · 选择目标'%number)
        target=tk.StringVar(value='')
        ttk.Radiobutton(frame,text='无指定目标 / 群体技能',variable=target,value='').grid(row=0,column=0,columnspan=3,sticky='w')
        for i,m in enumerate(e.plan['party']):
            ttk.Radiobutton(frame,text=m['display_name'] or m['party_member_id'],image=self.face(m,(44,48)),compound='top',variable=target,value=m['party_member_id']).grid(row=1+i//3,column=i%3,padx=8,pady=5)
        for i in range(1,4):ttk.Radiobutton(frame,text='敌方 %d'%i,variable=target,value='enemy%d'%i).grid(row=3,column=i-1)
        member=next((m for m in e.plan['party'] if m['party_member_id']==actor),None)
        record=self.record(member) if member else None
        selected_version=tk.StringVar(value='待确认');selected_level=tk.StringVar(value='待确认')
        versions={'待确认':None}
        if record:
            for s in record['skills']:
                if s['number']==number:versions['%s · %s · 强化标记%s'%(s['skill_id'],s['name'],s.get('strength_status'))]=s['skill_id']
            old=member.get('skill_config',{}).get(str(number),{})
            selected_version.set(next((k for k,v in versions.items() if v==old.get('skill_id')),'待确认'))
            selected_level.set(str(old['level']) if old.get('level') else '待确认')
            options=ttk.Frame(frame);options.grid(row=4,column=0,columnspan=3,sticky='ew',pady=4)
            ttk.Label(options,text='实际技能版本').grid(row=0,column=0,sticky='w')
            ttk.Combobox(options,textvariable=selected_version,values=list(versions),state='readonly',width=55).grid(row=0,column=1,sticky='w')
            ttk.Label(options,text='技能等级').grid(row=1,column=0,sticky='w')
            ttk.Combobox(options,textvariable=selected_level,values=['待确认']+[str(i) for i in range(1,11)],state='readonly',width=8).grid(row=1,column=1,sticky='w')
            info=tk.Text(frame,width=76,height=6,wrap='word');info.grid(row=5,column=0,columnspan=3,sticky='ew')
            info.insert('end',describe_record(record,number));info.config(state='disabled')
            scrollbar=ttk.Scrollbar(frame,command=info.yview);scrollbar.grid(row=5,column=3,sticky='ns');info.config(yscrollcommand=scrollbar.set)
        def configure():
            if record:
                level=None if selected_level.get()=='待确认' else int(selected_level.get())
                e.plan=choose_skill(e.plan,actor,record,number,versions[selected_version.get()],level)
        def apply():
            configure()
            e.store_item('regular_actions',None,skill_action(actor,number,target.get() or None));win.destroy()
        def save_choice():configure();e.show_turn();win.destroy()
        if record:ttk.Button(frame,text='只保存版本 / 等级',command=save_choice).grid(row=6,column=0,pady=8)
        ttk.Button(frame,text='追加到动作列表',command=apply).grid(row=6,column=1,columnspan=2,pady=8)

    def select(self):
        picked=self.timeline.curselection()
        if not picked:return None
        box=self.editor.lists['regular_actions'];box.selection_clear(0,'end');box.selection_set(picked[0]);return picked[0]

    def edit(self):
        if self.select() is not None:self.editor.edit_selected('regular_actions')

    def move(self,direction):
        index=self.select()
        if index is not None:
            self.editor.move_item('regular_actions',direction)
            self.timeline.selection_set(max(0,min(index+direction,self.timeline.size()-1)))

    def remove(self):
        if self.select() is not None:self.editor.delete_item('regular_actions')

    def cards(self,index=None,value=None):
        from card_picker import CardPicker
        self.card_picker=CardPicker(self,index,value)
        return self.card_picker

    def master_code(self):
        records=list(self.master_skills.records.values())
        if records:return self.choose_master_code(records)
        return self.manual_master_code()

    def choose_master_code(self,records):
        e=self.editor;e.commit();win,frame=e.dialog('御主礼装 · 本地资料库')
        portrait=ttk.Label(frame);portrait.pack(anchor='w')
        old=e.plan.get('mystic_code',{});values={'待确认 / 清除选择':None}
        values.update({'%s · %s'%(r['id'],r['name']):r for r in records})
        selected=tk.StringVar(value=next((k for k,v in values.items() if v and v['id']==old.get('id')),'待确认 / 清除选择'))
        ttk.Label(frame,text='选择礼装；资料ID不会直接作为BBC编号').pack(anchor='w')
        ttk.Combobox(frame,textvariable=selected,values=list(values),state='readonly',width=65).pack(fill='x')
        options=ttk.Frame(frame);options.pack(fill='x',pady=5)
        enabled=tk.BooleanVar(value=old.get('enabled',False));ttk.Checkbutton(options,text='启用御主礼装',variable=enabled).pack(side='left')
        level=tk.StringVar(value=str(old['level']) if old.get('level') else '待确认')
        ttk.Label(options,text='等级').pack(side='left');level_box=ttk.Combobox(options,textvariable=level,state='readonly',width=10);level_box.pack(side='left')
        body=ttk.Frame(frame);body.pack(fill='both',expand=True)
        info=tk.Text(body,width=78,height=17,wrap='word');info.pack(side='left',fill='both',expand=True)
        scrollbar=ttk.Scrollbar(body,command=info.yview);scrollbar.pack(side='right',fill='y');info.config(yscrollcommand=scrollbar.set)
        def show(*args):
            r=values[selected.get()]
            url=self.equipment_data['master_images'].get(str(r['id']),{}).get('male') if r else None
            portrait.config(image=self.photo(url,(72,72)),text='御主礼装 · 男式展示图',compound='left')
            levels=['待确认']+[str(i) for i in range(1,(r['max_level'] if r else 10)+1)]
            level_box.config(values=levels)
            if level.get() not in levels:level.set('待确认')
            text='礼装待确认' if not r else r['name']+'\n'+r['detail']+'\n\n'
            if r:
                for s in r['skills']:
                    cd=s.get('cool_down') or [];lv=None if level.get()=='待确认' else int(level.get())
                    text+='列表第%d项 · %s\n%s\n资料冷却：%s\n\n'%(s['display_order'],s['name'],s.get('detail',''),cd[lv-1] if lv and len(cd)>=lv else '/'.join(map(str,cd)))
                text+='来源：'+r['source_url']+'\nAtlas 原始技能num为0；列表顺序仅供展示，BBC编码未映射。'
            info.config(state='normal');info.delete('1.0','end');info.insert('end',text);info.config(state='disabled')
        selected.trace_add('write',show);level.trace_add('write',show)
        def apply():
            record=values[selected.get()]
            try:
                candidate,conflicts=preview_master_change(e.plan,record,enabled.get(),None if level.get()=='待确认' else int(level.get()))
                if conflicts and not messagebox.askyesno('切换礼装 · 核对普通御主技能',
                        '以下旧礼装技能的效果不能自动替换：\n\n'+'\n'.join(conflicts)+
                        '\n\n是否移除以上步骤并切换礼装？兼容换人及其他动作保留。可用撤销恢复。\n选择“否”保留原配置。',
                        parent=win,default='no'):return
                e.plan=candidate
                e.show_turn();win.destroy()
            except ValueError as exc:e.error(exc)
        ttk.Button(frame,text='保存御主礼装',command=apply).pack(pady=6);show()

    def manual_master_code(self):
        e=self.editor;e.commit();win,frame=e.dialog('御主礼装（名称与来源 ID）')
        old=e.plan.get('mystic_code',{})
        name=tk.StringVar(value=old.get('display_name',''));ident=tk.StringVar(value=str(old.get('id') or ''))
        enabled=tk.BooleanVar(value=old.get('enabled',True))
        ttk.Checkbutton(frame,text='启用御主礼装',variable=enabled).pack(anchor='w')
        ttk.Label(frame,text='名称（可留空待确认）').pack();ttk.Entry(frame,textvariable=name).pack()
        ttk.Label(frame,text='Atlas 礼装 ID（未知留空，不是 BBC 编码）').pack();ttk.Entry(frame,textvariable=ident).pack()
        def apply():
            try:code=int(ident.get()) if ident.get() else None
            except ValueError:e.error(ValueError('ID 必须为数字或留空'));return
            try:validate_master_change(e.plan,None,enabled.get())
            except ValueError as exc:e.error(exc);return
            e.plan['mystic_code']=dict(id=code,display_name=name.get(),enabled=enabled.get());e.show_turn();win.destroy()
        ttk.Button(frame,text='保存礼装',command=apply).pack(pady=8)

    def preview(self):
        e=self.editor;e.commit();win,frame=e.dialog('完整剧本 · 执行预览')
        box=tk.Text(frame,width=100,height=28,wrap='word');box.pack(fill='both',expand=True)
        box.insert('end',execution_preview(e.plan,self.catalog));box.config(state='disabled')
        ttk.Button(frame,text='关闭',command=win.destroy).pack()
