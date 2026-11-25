"""Atlas deck selection for the existing plan groups; no screen-slot inference."""
from collections import Counter
from copy import deepcopy
import tkinter as tk
from tkinter import ttk
from plan_builders import planned_front
from turn_plan import make_group

COLORS={'Q':('#237745','Quick Q'),'A':('#2369b3','Arts A'),'B':('#b82e3b','Buster B'),'N':('#6b568e','宝具 N')}


def automatic_gate(sequence):
    normal=[c for c in sequence if c['card_kind']=='normal']
    owners={c['owner_ref'] for c in normal}
    if len(owners)!=1:
        raise ValueError('自动门槛需要同一位从者的普通卡；跨从者或纯宝具组合请使用独立门槛。')
    return normal[0]['owner_ref'],''.join(c['color'] for c in normal)


class CardPicker:
    def __init__(self,workbench,index=None,value=None):
        self.w=workbench;self.e=workbench.editor;self.index=index;self.original=deepcopy(value)
        self.e.commit();self.win,frame=self.e.dialog('选择指令卡 · 宝具与五张配卡')
        self.members={m['party_member_id']:m for m in self.e.plan['party']}
        self.seq=deepcopy(value['attack_sequence']) if value else []
        self.initial=deepcopy(self.seq);self.selected=[];self.tiles={};self.rows={};self.definitions={}
        self.auto=tk.BooleanVar(value=value is None)
        self.gate=tk.StringVar(value=value['gate_order'] if value else '')
        self.owner=tk.StringVar(value=value['owner_ref'] if value else next(iter(self.members)))
        self.summary=tk.StringVar();self.rules=tk.StringVar();self.notice=tk.StringVar()
        ttk.Label(frame,text='选择指令卡',font=('Microsoft YaHei UI',16,'bold')).pack(anchor='w')
        ttk.Label(frame,text='点选排列 1st → 2nd → 3rd；再次点击已选普通卡切换 ★ 要求暴击。右键移除。').pack(anchor='w',pady=4)
        grid=ttk.Frame(frame);grid.pack(fill='x')
        ttk.Label(grid,text='当前推算前排 / 本地配卡').grid(row=0,column=0,sticky='w')
        ttk.Label(grid,text='宝具 N').grid(row=0,column=1)
        ttk.Label(grid,text='普通指令卡（五张）').grid(row=0,column=2,columnspan=5)
        try:front=[m for m in planned_front(self.e.plan,self.e.index) if m in self.members]
        except ValueError as exc:front=[];self.notice.set(str(exc))
        for row,mid in enumerate(front,1):
            member=self.members[mid];record=workbench.record(member)
            ttk.Label(grid,text='%d号位\n%s'%(row,member['display_name'] or mid),wraplength=130).grid(row=row,column=0,sticky='w',padx=(0,6))
            cards=(record or {}).get('cards',[])
            valid=len(cards)==5 and all(c in 'QAB' for c in cards)
            np_colors={{'1':'A','2':'B','3':'Q','arts':'A','buster':'B','quick':'Q'}.get(str(n.get('card'))) for n in (record or {}).get('noble_phantasms',[])}-{None}
            np_color=next(iter(np_colors)) if len(np_colors)==1 else 'N'
            self.rows[mid]=list(cards)
            for slot,color in enumerate([np_color]+(cards if valid else ['?']*5)):
                key=(mid,slot);self.definitions[key]=dict(owner_ref=mid,card_kind='np' if slot==0 else 'normal')
                if slot:self.definitions[key].update(color=color,require_critical=False)
                bg,label=COLORS.get(color,('#777777','资料待确认'))
                if slot==0:label='宝具 N'+(' · '+np_color if np_color!='N' else '')
                box=ttk.Frame(grid);box.grid(row=row,column=slot+1,padx=3,pady=3)
                b=tk.Button(box,text=label,image=workbench.face(member,(32,34)),compound='top',
                    width=75,height=54,bg=bg,fg='white',activebackground=bg,activeforeground='white',
                    relief='flat',highlightthickness=3,highlightbackground='#dddddd',
                    command=lambda k=key:self.pick(k),state='normal' if (slot==0 and record and record.get('noble_phantasms')) or (slot and valid) else 'disabled')
                b.pack();b.bind('<Button-3>',lambda event,k=key:self.remove(k))
                mark=ttk.Label(box,text='',anchor='center',width=12);mark.pack()
                self.tiles[key]=(b,mark)
        ttk.Label(frame,textvariable=self.notice,foreground='#a25d00',wraplength=650).pack(anchor='w')
        options=ttk.Frame(frame);options.pack(fill='x',pady=5)
        ttk.Checkbutton(options,text='由所选普通卡自动生成门槛（不含宝具）',variable=self.auto,command=self.redraw).pack(anchor='w')
        gate_row=ttk.Frame(options);gate_row.pack(fill='x')
        ttk.Label(gate_row,text='独立门槛').pack(side='left')
        self.owner_box=ttk.Combobox(gate_row,values=list(self.members),textvariable=self.owner,width=12,state='readonly');self.owner_box.pack(side='left',padx=4)
        self.gate_box=ttk.Entry(gate_row,textvariable=self.gate,width=9);self.gate_box.pack(side='left')
        ttk.Label(gate_row,text='Q / A / B；保留旧计划门槛时使用').pack(side='left',padx=4)
        ttk.Label(frame,textvariable=self.summary,wraplength=670,font=('Microsoft YaHei UI',10,'bold')).pack(anchor='w',pady=6)
        ttk.Label(frame,textvariable=self.rules,wraplength=670,foreground='#34546d',justify='left').pack(anchor='w')
        tools=ttk.Frame(frame);tools.pack(fill='x',pady=7)
        ttk.Button(tools,text='撤销最后一张',command=self.pop).pack(side='left')
        ttk.Button(tools,text='清空选择',command=self.clear).pack(side='left',padx=4)
        ttk.Button(tools,text='取消',command=self.win.destroy).pack(side='right')
        ttk.Button(tools,text='保存本组' if value else '追加为下一优先级方案',command=self.apply).pack(side='right',padx=4)
        ttk.Label(frame,text='配卡来自03本地Atlas；五张是角色固有配卡，不是本回合已发到的五张卡。',foreground='#666666').pack(anchor='w')
        self.gate.trace_add('write',lambda *args:self.describe());self.owner.trace_add('write',lambda *args:self.describe())
        # Bind old semantic cards to distinct display tiles without adding screen IDs.
        for c in self.seq:
            key=next((k for k,d in self.definitions.items() if k not in self.selected and d['owner_ref']==c['owner_ref'] and
                d['card_kind']==c['card_kind'] and (c['card_kind']=='np' or d['color']==c['color'])),None)
            self.selected.append(key)
        self.redraw()

    def pick(self,key):
        if key in self.selected:
            i=self.selected.index(key);card=self.seq[i]
            if card['card_kind']=='normal':card['require_critical']=not card.get('require_critical');self.redraw()
            return
        if len(self.seq)>=3:self.notice.set('已选三张；右键移除或撤销最后一张后再选。');return
        if self.tiles[key][0].cget('state')=='disabled':return
        self.selected.append(key);self.seq.append(deepcopy(self.definitions[key]));self.notice.set('');self.redraw()

    def remove(self,key):
        if key in self.selected:
            i=self.selected.index(key);self.selected.pop(i);self.seq.pop(i);self.redraw()

    def pop(self):
        if self.seq:self.seq.pop();self.selected.pop();self.redraw()

    def clear(self):self.seq=[];self.selected=[];self.notice.set('');self.redraw()

    def redraw(self):
        for key,(button,label) in self.tiles.items():
            if key in self.selected:
                i=self.selected.index(key);c=self.seq[i];crit=c.get('require_critical')
                color='#cf243c' if crit else '#1685ec'
                marker=(' ★暴击' if crit else ' ?暴击待确认' if c['card_kind']=='normal' and crit is None else '')
                label.config(text=['1st','2nd','3rd'][i]+marker,foreground=color)
                button.config(highlightbackground=color,highlightcolor=color,relief='sunken')
            else:label.config(text='');button.config(highlightbackground='#dddddd',highlightcolor='#dddddd',relief='flat')
        if self.auto.get():
            try:owner,gate=automatic_gate(self.seq);self.owner.set(owner);self.gate.set(gate)
            except ValueError:self.gate.set('')
        self.owner_box.config(state='disabled' if self.auto.get() else 'readonly')
        self.gate_box.config(state='disabled' if self.auto.get() else 'normal')
        if self.seq==self.initial and any(k is None for k in self.selected):
            self.notice.set('旧方案有卡未对应到当前本地前排配卡；原样保留，可清空后重新点选。')
        self.describe()

    def describe(self):
        def name(mid):return self.members.get(mid,{}).get('display_name') or mid
        self.summary.set(' → '.join('%d. %s %s%s'%(i+1,name(c['owner_ref']),'N' if c['card_kind']=='np' else c['color'],
            ' ★要求暴击' if c.get('require_critical') else '（暴击不限）' if c['card_kind']=='normal' and c.get('require_critical') is False else '（暴击待确认）' if c['card_kind']=='normal' else '') for i,c in enumerate(self.seq)) or '尚未选择攻击顺序')
        required=['第%d张%s'%(i+1,c['color']) for i,c in enumerate(self.seq) if c.get('require_critical') is True]
        gates=Counter(self.gate.get().upper());counts='、'.join('%s×%d'%(k,v) for k,v in gates.items()) or '待配置'
        retry=self.e.plan.get('recovery',{}).get('missing_cards')
        missing='缺卡则撤退重进关卡' if retry=='retreat_and_restart_quest' else '缺卡处理待确认'
        sl=self.e.plan['turns'][self.e.index].get('sl_actions')
        self.rules.set('① 出卡前：检查 %s 的 %s；%s。识别未知则暂停核对。\n② 按上方顺序攻击：%s。%s\n原有Break等结果要求、其他候选组优先级及SL顺序仍生效。'%(
            name(self.owner.get()),counts,missing,('只检查'+'、'.join(required)+'的实际暴击；明确未暴击则按原重试规则进入SL') if required else '本组不要求实际暴击',
            'SL顺序已配置，实际执行仍受预检约束。' if sl else '当前未配置SL技能，请在SL技能页补齐重试方案；不会自动添加技能。'))

    def apply(self):
        try:
            unchanged=self.original is not None and self.seq==self.initial and self.owner.get()==self.original['owner_ref'] and self.gate.get()==self.original['gate_order']
            if unchanged:group=deepcopy(self.original)
            else:
                if len(self.seq)!=3:raise ValueError('请选择完整三个攻击位置。')
                if any(k is None for k in self.selected):raise ValueError('存在未对应本地配卡的旧卡；请先清空并重新选择，或取消保持原方案。')
                if self.auto.get():owner,gate=automatic_gate(self.seq)
                else:owner,gate=self.owner.get(),self.gate.get()
                group=make_group(owner,gate)
                if self.original:
                    old=deepcopy(self.original);old.update(group);old['group_id']=self.original['group_id'];group=old
                group['attack_sequence']=deepcopy(self.seq)
            self.e.store_item('groups',self.index,group);self.win.destroy()
        except ValueError as exc:self.e.error(exc)
