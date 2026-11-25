"""Native forms for 02 status rules; catalog art is reference only."""
from copy import deepcopy
import json
import math
import tkinter as tk
from tkinter import ttk,messagebox
import uuid
from status_editor import blank_rule,store_rule,remove_rule,at,put,LABELS,NAMES
from status_rules import schema,VERSION,VERSION2,OPS,EVENT_PHASES,DOMAINS,diagnostics,upgrade_to_v2
from party_results import OPS as PARTY_OPS


def scroll_frame(parent):
    box=ttk.Frame(parent);box.pack(fill='both',expand=True)
    canvas=tk.Canvas(box,highlightthickness=0);bar=ttk.Scrollbar(box,command=canvas.yview);bar.pack(side='right',fill='y')
    canvas.config(yscrollcommand=bar.set,yscrollincrement=22);canvas.pack(side='left',fill='both',expand=True)
    body=ttk.Frame(canvas,padding=8);item=canvas.create_window((0,0),window=body,anchor='nw')
    body.bind('<Configure>',lambda e:canvas.config(scrollregion=canvas.bbox('all')))
    canvas.bind('<Configure>',lambda e:canvas.itemconfigure(item,width=max(560,e.width)))
    return body


def label(value):
    if value is None:return '待确认'
    if type(value) is bool:return '是' if value else '否'
    return str(value)+(' · '+NAMES[value] if value in NAMES else '')


class Fields:
    """Only changed fields are written, retaining null/missing/unknown metadata."""
    def __init__(self,parent,data,spec,root,choices=None,prefix=()):
        self.fields={};self.widgets={};self.initial={};self.specs={};self.maps={};self.data=data
        self.root=root;self.choices=choices or {}
        self.draw(parent,data,spec,prefix)

    def resolved(self,spec):return self.root['$defs'][spec['$ref'].split('/')[-1]] if '$ref' in spec else spec

    def draw(self,parent,data,spec,prefix):
        spec=self.resolved(spec)
        for key,raw in spec.get('properties',{}).items():
            if key in ('children','condition_id','rule_id'):continue
            s=self.resolved(raw);path=prefix+(key,);typ=s.get('type');types=typ if isinstance(typ,list) else [typ]
            value=at(data,path)
            if 'object' in types and s.get('properties'):
                group=ttk.LabelFrame(parent,text=LABELS.get(key,key),padding=5);group.pack(fill='x',pady=4)
                self.draw(group,data,s,path);continue
            row=ttk.Frame(parent);row.pack(fill='x',pady=3)
            ttk.Label(row,text=LABELS.get(key,key),width=24).pack(side='left')
            enums=self.choices.get(path,s.get('enum'))
            if enums is None and 'boolean' in types:enums=[None,True,False]
            if enums is not None:
                pairs=enums if isinstance(enums,dict) else {label(v):v for v in enums}
                pairs=dict(pairs)
                if value not in pairs.values():pairs[label(value)]=value
                text=next(k for k,v in pairs.items() if v==value);self.maps[path]=pairs
                var=tk.StringVar(value=text);w=ttk.Combobox(row,textvariable=var,values=list(pairs),state='readonly',width=38)
            else:
                text=('' if value is None else ', '.join(value) if 'array' in types and all(isinstance(v,str) for v in value) and value else '[]' if value==[] else str(value))
                var=tk.StringVar(value=text);w=ttk.Entry(row,textvariable=var,width=44)
                if 'object' in types or ('array' in types and self.resolved(s.get('items',{})).get('type')=='object'):
                    w.config(state='readonly')
            w.pack(side='left',fill='x',expand=True);self.fields[path]=var;self.widgets[path]=w;self.initial[path]=var.get();self.specs[path]=s
            if 'array' in types:ttk.Label(parent,text='留空=待确认；[] = 明确空；引用用逗号分隔。对象列表暂只读保留。',foreground='#777777').pack(anchor='w')

    def apply(self,data):
        for path,var in self.fields.items():
            text=var.get()
            if text==self.initial[path]:continue
            s=self.specs[path];typ=s.get('type');types=typ if isinstance(typ,list) else [typ]
            if path in self.maps:value=self.maps[path][text]
            elif not text.strip():value=None
            elif 'integer' in types:
                try:value=int(text)
                except ValueError:raise ValueError('.'.join(path)+'：请输入整数或留空待确认')
            elif 'number' in types:
                try:value=float(text)
                except ValueError:raise ValueError('.'.join(path)+'：请输入有限数值')
                if not math.isfinite(value):raise ValueError('数值须有限')
            elif 'array' in types:value=[] if text.strip()=='[]' else [x.strip() for x in text.replace('，',',').split(',') if x.strip()]
            else:value=text.strip()
            put(data,path,value)
        return data


class StatusRulesPanel(ttk.Frame):
    def __init__(self,parent,editor):
        super(StatusRulesPanel,self).__init__(parent,padding=8);self.editor=editor
        bar=ttk.Frame(self);bar.pack(fill='x')
        for text,fn in [('添加状态规则',lambda:self.edit()),('编辑所选',self.edit_selected),('删除所选',self.delete),
                        ('明确升级v2',self.upgrade),('核对绑定并另存',lambda:editor.save(bind_enemy=True)),
                        ('确认已审阅导入',self.confirm),('撤销',lambda:editor.undo(-1))]:
            ttk.Button(bar,text=text,command=fn).pack(side='left',padx=2)
        self.info=tk.StringVar();ttk.Label(self,textvariable=self.info,wraplength=880,foreground='#456579').pack(anchor='w',pady=5)
        self.list=tk.Listbox(self,height=6,exportselection=False);self.list.pack(fill='x');self.list.bind('<Double-Button-1>',lambda e:self.edit_selected())
        ttk.Label(self,text='共享诊断：双击定位到规则字段；配置完整 / 执行支持 / 现场事实分别核验。').pack(anchor='w',pady=5)
        self.table=ttk.Treeview(self,columns=('path','message'),show='headings',height=8)
        self.table.heading('path',text='正式字段位置');self.table.heading('message',text='原因')
        self.table.column('path',width=370);self.table.column('message',width=450)
        bar=ttk.Scrollbar(self,command=self.table.yview);bar.pack(side='right',fill='y');self.table.config(yscrollcommand=bar.set)
        self.table.pack(fill='both',expand=True);self.table.bind('<Double-Button-1>',self.locate)

    def reload(self):
        p=self.editor.plan;ext=p.get('status_rules');self.list.delete(0,'end')
        for i,r in enumerate((ext or {}).get('rules',[])):
            cp=r.get('checkpoint') or {};self.list.insert('end','%d. %s | %s | %s | %s'%(i+1,r.get('intent') or r.get('rule_id'),label(r.get('enabled')),cp.get('event',{}).get('kind') if cp.get('event') else '事件待确认',cp.get('turn_id') or '回合待确认'))
        self.info.set('状态合同：%s；未确认案例 / 草稿可保存。Buff资料图标不证明现场状态；新规则执行仍unsupported。'%((ext or {}).get('schema_version') or '未启用（查看不添加字段）'))
        self.rows=sum((diagnostics(p,layer) for layer in ('structure','configuration','executor_support')),[])
        self.table.delete(*self.table.get_children())
        for i,d in enumerate(self.rows):self.table.insert('','end',iid=str(i),values=(d['path'],d['code']+' · '+d['message']))

    def changed(self,p,text):
        self.editor.plan=p;self.editor.show_turn();self.editor.status.set(text+'；可撤销，现场及执行能力仍待验收。')

    def edit_selected(self):
        selected=self.list.curselection()
        if selected:return self.edit(selected[0])

    def edit(self,index=None,path=None):
        self.editor.commit()
        ext=self.editor.plan.get('status_rules')
        if ext is None and 'status_rules' in self.editor.plan:self.editor.error(ValueError('原status_rules为待确认，不能覆盖'));return
        return RuleDialog(self,index,path)

    def delete(self):
        selected=self.list.curselection()
        if not selected:return
        try:
            candidate=remove_rule(self.editor.plan,selected[0])
            if messagebox.askyesno('删除规则','仅删除此未引用规则？可撤销。',parent=self.winfo_toplevel()):self.changed(candidate,'规则已删除')
        except ValueError as exc:self.editor.error(exc)

    def upgrade(self):
        try:
            self.editor.commit();candidate=upgrade_to_v2(self.editor.plan)
            if candidate==self.editor.plan:self.editor.status.set('当前已是v2；未修改。');return
            if messagebox.askyesno('明确升级状态合同','将当前草稿v1显式升级v2，保留所有规则。需重新审阅、绑定和导入确认；取消保持v1。',parent=self.winfo_toplevel()):self.changed(candidate,'已明确升级v2，尚未重新绑定或确认')
        except ValueError as exc:self.editor.error(exc)

    def confirm(self):
        try:
            self.editor.commit()
            if not (self.editor.plan.get('script_input') or {}).get('requires_user_confirmation'):raise ValueError('当前没有待确认的导入草稿')
            if messagebox.askyesno('确认导入审阅','已核对当前完整导入内容、未知项及执行阻塞？将绑定并另存当前版本后记录人工审阅，不放行执行。',parent=self.winfo_toplevel()):return self.editor.save(bind_enemy=True,confirm_import=True)
        except ValueError as exc:self.editor.error(exc)

    def locate(self,event=None):
        selected=self.table.selection()
        if not selected:return
        d=self.rows[int(selected[0])]
        index=next((i for i,r in enumerate((self.editor.plan.get('status_rules') or {}).get('rules',[])) if r.get('rule_id')==d.get('rule_id')),None)
        if index is not None:return self.edit(index,d['path'])


class RuleDialog:
    def __init__(self,panel,index=None,path=None):
        self.panel=panel;self.e=panel.editor;self.index=index
        self.rule=deepcopy(self.e.plan['status_rules']['rules'][index]) if index is not None else blank_rule(self.e.plan,self.e.index)
        self.win,frame=self.e.dialog('状态规则 · 事件 / 条件 / 独立恢复');self.win.geometry('940x640')
        self.version=(self.e.plan.get('status_rules') or {}).get('schema_version',VERSION)
        self.schema=schema(self.version);self.forms=[];self.node_form=None;self.node=None
        ttk.Label(frame,text='编辑规则草稿 · 留空待确认；取消不改计划。未知字段/复杂节点保留，正式保存仍走共享校验。',wraplength=850,foreground='#34566d').pack(anchor='w')
        self.tabs=ttk.Notebook(frame);self.tabs.pack(fill='both',expand=True,pady=5)
        self.pages={}
        for title in ('事件与对象','条件树','证据与时限','分支与恢复'):
            tab=ttk.Frame(self.tabs);self.tabs.add(tab,text=title);self.pages[title]=scroll_frame(tab)
        p=self.e.plan
        members={'待确认':None};members.update({m['party_member_id']+' · '+(m.get('display_name') or '未命名'):m['party_member_id'] for m in p['party']})
        enemies={r['enemy_id']+' · '+(r.get('display_name') or '占位'):r['enemy_id'] for r in (p.get('enemy_targets') or {}).get('enemies',[])}
        targets=dict(members);targets.update(enemies)
        turns={'待确认':None};turns.update({'T%d · Wave%s'%(t['turn'],t['wave']):t['turn_id'] for t in p['turns']})
        actions={'待确认':None};actions.update({a['action_id']:a['action_id'] for t in p['turns'] for k in ('regular_actions','sl_actions') for a in (t.get(k) or [])})
        choices={('checkpoint','turn_id'):turns,('checkpoint','event','kind'):[None]+list(EVENT_PHASES),
            ('checkpoint','event','action_ref'):actions,('target','role_ref'):targets,
            ('checkpoint','event','victim_ref'):members,('checkpoint','event','actor_enemy_ref'):dict({'待确认':None},**enemies)}
        props=self.schema['$defs']['rule']['properties']
        self.forms.append(Fields(self.pages['事件与对象'],self.rule,dict(properties={k:props[k] for k in ('enabled','intent','checkpoint','target')}),self.schema,choices))
        ttk.Button(self.pages['事件与对象'],text='按已选事件填入对应结算阶段',command=self.event_phase).pack(anchor='w',pady=5)
        self.forms.append(Fields(self.pages['证据与时限'],self.rule,dict(properties={'requirements':props['requirements']}),self.schema))
        recovery_choices={('recovery','domain'):[None]+sorted(DOMAINS),('branches','pass'):['continue','pause','stop',None],
            ('branches','fail'):['configured_sl','pause','stop',None],('branches','unknown'):['pause',None],
            ('recovery','perturbation','kind'):[None,'configured_actions','retry_card_group','repeat_event']}
        self.forms.append(Fields(self.pages['分支与恢复'],self.rule,dict(properties={k:props[k] for k in ('branches','recovery')}),self.schema,recovery_choices))
        ttk.Label(self.pages['分支与恢复'],text='窗口状态只保存配置；填写verified也不代表实机验收。独立预算不继承缺卡无限重进或旧卡组SL。',wraplength=780,foreground='#9b6000').pack(anchor='w',pady=7)
        body=self.pages['条件树'];tools=ttk.Frame(body);tools.pack(fill='x')
        for title,fn in [('添加子条件',self.add_child),('移除所选子树',self.remove_node),('应用节点',self.apply_node),('查03状态资料',self.catalog)]:ttk.Button(tools,text=title,command=fn).pack(side='left',padx=3)
        self.tree=ttk.Treeview(body,show='tree',height=5,selectmode='browse');self.tree.pack(fill='x',pady=5)
        self.node_body=ttk.Frame(body);self.node_body.pack(fill='x');self.nodes={}
        self.tree.bind('<<TreeviewSelect>>',self.select_node)
        self.refresh_tree()
        footer=ttk.Frame(frame);footer.pack(fill='x')
        ttk.Button(footer,text='取消',command=self.win.destroy).pack(side='right')
        ttk.Button(footer,text='保存规则到草稿',command=self.apply).pack(side='right',padx=5)
        ttk.Label(footer,text=self.rule['rule_id']).pack(side='left')
        if path:
            tab='分支与恢复' if '.recovery' in path or '.branches' in path else '证据与时限' if '.requirements' in path else '条件树' if '.condition' in path else '事件与对象'
            self.tabs.select(list(self.pages).index(tab))
            for form in self.forms:
                for key,w in form.widgets.items():
                    if path.endswith('.'+'.'.join(key)):w.focus_set()

    def event_phase(self):
        form=self.forms[0];temp=form.apply(deepcopy(self.rule));phase=EVENT_PHASES.get(at(temp,('checkpoint','event','kind')))
        form.fields[('checkpoint','phase')].set(phase or '')

    def refresh_tree(self,selected='root'):
        self.tree.delete(*self.tree.get_children());self.nodes={}
        def visit(node,parent,key):
            self.nodes[key]=node
            self.tree.insert(parent,'end',iid=key,text=label((node or {}).get('op')),open=True)
            for i,c in enumerate((node or {}).get('children') or []):visit(c,key,key+'/'+str(i))
        visit(self.rule.get('condition'),'','root');self.node_form=None;self.node=None
        self.tree.selection_set(selected if selected in self.nodes else 'root');self.select_node()

    def select_node(self,event=None):
        selected=self.tree.selection()
        if not selected:return
        if self.node_form:
            try:self.apply_node()
            except ValueError as exc:self.e.error(exc);return
        self.node=self.nodes[selected[0]]
        for w in self.node_body.winfo_children():w.destroy()
        allowed=OPS|(PARTY_OPS if self.version==VERSION2 else set())
        if self.node is not None and self.node.get('op') is not None and self.node.get('op') not in allowed:
            ttk.Label(self.node_body,text='未知条件节点只读保留：'+json.dumps(self.node,ensure_ascii=False),wraplength=790,foreground='#a26800').pack();self.node_form=None;return
        if self.node is None:
            ttk.Label(self.node_body,text='原条件为null，保持待确认；添加子条件可明确创建all框架。').pack();self.node_form=None;return
        specs=deepcopy(self.schema['$defs']['condition']);specs['properties']['op']={'enum':[None]+sorted(allowed)}
        members={'待确认':None};members.update({m['party_member_id']+' · '+(m.get('display_name') or '未命名'):m['party_member_id'] for m in self.e.plan['party']})
        self.node_form=Fields(self.node_body,self.node,specs,self.schema,{('member_ref',):members,
            ('slot_policy',):{'待确认':None,'pending · 待确认':'pending','any · 明确不限槽':'any','exact · 指定':'exact'}})

    def apply_node(self):
        if self.node_form and self.node is not None:self.node_form.apply(self.node)

    def add_child(self):
        self.apply_node()
        if self.node is None:
            self.rule['condition']=dict(condition_id='condition-'+uuid.uuid4().hex,op='all',children=[]);self.refresh_tree();return
        if self.node.get('op') not in ('all','any'):self.e.error(ValueError('先将所选节点明确设置为all或any，再添加子条件；不丢弃旧叶字段。'));return
        children=self.node.setdefault('children',[])
        if children is None:self.node['children']=children=[]
        children.append(dict(condition_id='condition-'+uuid.uuid4().hex,op=None));self.refresh_tree()

    def remove_node(self):
        selected=self.tree.selection()
        if not selected or selected[0]=='root':self.e.error(ValueError('根节点保留；可编辑其类型或子条件。'));return
        key=selected[0];parent,pos=key.rsplit('/',1)
        if messagebox.askyesno('移除条件子树','移除此子树及其全部内容？取消不改，可取消整个规则编辑。',parent=self.win):
            self.node_form=None;del self.nodes[parent]['children'][int(pos)];self.refresh_tree(parent)

    def catalog(self):
        self.apply_node()
        if self.node is None:return
        return BuffPicker(self)

    def apply(self):
        try:
            self.apply_node();rule=deepcopy(self.rule)
            for form in self.forms:form.apply(rule)
            self.panel.changed(store_rule(self.e.plan,rule,self.index),'状态规则已保存到草稿');self.win.destroy()
        except (ValueError,KeyError) as exc:self.e.error(exc)


class BuffPicker:
    def __init__(self,dialog):
        from buff_catalog import BuffCatalog
        self.dialog=dialog;self.e=dialog.e;self.node=dialog.node;self.records=[];self.image=None
        self.win,frame=self.e.dialog('03状态资料 · 静态精确ID / 共图候选');self.win.geometry('760x520')
        self.catalog=BuffCatalog();self.win.bind('<Destroy>',lambda event:self.catalog.close() if event.widget==self.win else None)
        bar=ttk.Frame(frame);bar.pack(fill='x');self.query=tk.StringVar();self.region=tk.StringVar(value='JP')
        ttk.Entry(bar,textvariable=self.query,width=27).pack(side='left')
        ttk.Combobox(bar,textvariable=self.region,values=['JP','CN','NA','TW','KR'],state='readonly',width=5).pack(side='left')
        ttk.Button(bar,text='搜索本地资料',command=self.search).pack(side='left',padx=4)
        self.rows=tk.Listbox(frame,height=9,exportselection=False);self.rows.pack(fill='both',expand=True);self.rows.bind('<<ListboxSelect>>',self.preview)
        self.art=ttk.Label(frame);self.art.pack();self.info=tk.StringVar()
        ttk.Label(frame,textvariable=self.info,wraplength=700).pack(fill='x')
        tools=ttk.Frame(frame);tools.pack(fill='x',pady=5)
        ttk.Button(tools,text='使用精确资料ID',command=lambda:self.apply(False)).pack(side='left')
        ttk.Button(tools,text='保留该图全部候选',command=lambda:self.apply(True)).pack(side='left',padx=5)
        ttk.Button(tools,text='取消',command=self.win.destroy).pack(side='right');self.search()

    def search(self):
        result=self.catalog.search(self.query.get(),self.region.get(),limit=100);self.records=result['records'];self.rows.delete(0,'end')
        for r in self.records:self.rows.insert('end','%s #%s · %s · %s'%(r['region'],r['buff_id'],r['display_name'],r['buff_type']))
        self.info.set('本地命中%d；显示前100。静态资料和共图候选，不是当前Buff实例/识别事实。'%result['total'])

    def current(self):
        selected=self.rows.curselection();return self.records[selected[0]] if selected else None

    def preview(self,event=None):
        r=self.current()
        if not r:return
        asset=self.catalog.icon_asset(r.get('icon_url'));self.image=None
        if asset:
            from PIL import Image,ImageTk
            with Image.open(asset['path']) as art:self.image=ImageTk.PhotoImage(art.resize((40,40)),master=self.win)
        self.art.config(image=self.image or '',text='' if self.image else '本地资料图缺失 · 文字可选')
        self.info.set('%s · %s\n来源Atlas快照 %s；不证明当前存在、层数或唯一实例。'%(r['display_name'],r.get('detail_native') or '',r['source']['atlas_snapshot_sha256']))

    def apply(self,candidates):
        r=self.current()
        if not r:return
        def ref(row):return dict(provider='atlasacademy',region=row['region'],definition_id=row['buff_id'],catalog_revision=row['source']['atlas_snapshot_sha256'])
        state=deepcopy(self.node.get('state') or {})
        if candidates:
            rows=self.catalog.for_icon(r['region'],r['icon_url'])['candidates']
            state.update(kind='candidate',definition_id=None,candidates=[ref(row) for row in rows],provider='atlasacademy',region=r['region'],catalog_revision=r['source']['atlas_snapshot_sha256'])
        else:state.update(ref(r),kind='definition',candidates=[])
        self.node['state']=state;self.dialog.node_form=None;self.dialog.select_node();self.win.destroy();self.dialog.win.grab_set()
