"""N-turn editor shared by standalone Tk and the existing BBC extension host."""
from copy import deepcopy
import json
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import uuid
from editor_document import History, duplicate, edit_turns, check_turn_references, issues

from turn_plan import (new_plan, resize_turns, make_group, validate, missing_fields,
                       load_plan, save_plan, save_reviewed_plan)


class PlanEditor(ttk.Frame):
    def __init__(self, master, root, plan=None):
        super(PlanEditor, self).__init__(master, padding=12)
        self.root = Path(root)
        if plan is None:
            from enemy_targets import new_enemy_draft
            self.plan=new_enemy_draft(new_plan(),1,'initial')
        else:self.plan=deepcopy(plan)
        self.path = None
        self.index = 0
        self.loading = False
        self.saved = json.dumps(self.plan, sort_keys=True, ensure_ascii=False)
        self.history=History(self.plan);self.history_loading=False;self.clipboard=None
        self.pack(fill='both', expand=True)
        documents=ttk.Frame(self);documents.pack(fill='x',pady=(0,6))
        for label,command in [('新建剧本',self.new_document),('打开',self.open),('保存',self.save),
                              ('有珠T1副本',self.open_alice),('重载/版本差异',self.reload_saved),
                              ('撤销',lambda:self.undo(-1)),('重做',lambda:self.undo(1)),
                              ('校验',self.check),('检查与开始',lambda:self.select_tab('检查与开始'))]:
            ttk.Button(documents,text=label,command=command).pack(side='left',padx=2)
        ttk.Label(documents,text='图形编辑 → 保存版本 → 真实预检',foreground='#456278').pack(side='left',padx=10)
        bar = ttk.Frame(self); bar.pack(fill='x')
        self.title_var = tk.StringVar(value=self.plan.get('title', '新剧本'))
        ttk.Label(bar, text='剧本名称').pack(side='left')
        ttk.Entry(bar, textvariable=self.title_var, width=25).pack(side='left', padx=6)
        self.count_var = tk.StringVar(value=str(len(self.plan['turns'])))
        ttk.Label(bar, text='总回合数').pack(side='left')
        tk.Spinbox(bar, from_=1, to=9999, textvariable=self.count_var, width=6).pack(side='left', padx=6)
        for label, command in [('应用回合数', self.resize), ('阵容身份', self.edit_party)]:
            ttk.Button(bar, text=label, command=command).pack(side='left', padx=3)
        ttk.Label(self, text='每回合独立配置；缩短回合数会保留尾部配置，增加后可恢复。',
                  foreground='#555555').pack(anchor='w', pady=(8, 2))
        ttk.Label(self, text='编辑 / 保存 / 任务审阅；现场、输入与恢复接受状态以原01/06服务为准。',
                  foreground='#8b4600').pack(anchor='w', pady=(0, 8))
        body = ttk.Frame(self); body.pack(fill='both', expand=True)
        side = ttk.Frame(body); side.pack(side='left', fill='y', padx=(0, 12))
        turn_buttons=ttk.Frame(side);turn_buttons.pack(side='bottom',fill='x')
        for n,(label,op) in enumerate([('插入回合','insert'),('复制回合','duplicate'),('移除回合','delete'),('上移回合','up'),('下移回合','down')]):
            ttk.Button(turn_buttons,text=label,command=lambda action=op:self.turn_operation(action)).grid(row=n,column=0,sticky='ew',pady=2)
        self.turn_list = tk.Listbox(side, width=17, exportselection=False)
        self.turn_list.pack(side='left', fill='y', expand=True)
        scroll = ttk.Scrollbar(side, command=self.turn_list.yview)
        scroll.pack(side='right', fill='y'); self.turn_list.config(yscrollcommand=scroll.set)
        self.turn_list.bind('<<ListboxSelect>>', self.select_turn)
        right = ttk.Frame(body); right.pack(side='left', fill='both', expand=True)
        meta = ttk.Frame(right); meta.pack(fill='x', pady=(0, 8))
        self.turn_label = ttk.Label(meta, font=('', 13, 'bold')); self.turn_label.pack(side='left')
        ttk.Label(meta, text='    对应 Wave').pack(side='left')
        self.wave_var = tk.StringVar()
        ttk.Entry(meta, textvariable=self.wave_var, width=5).pack(side='left')
        self.page_var=tk.StringVar(value='可视化编排')
        page_choice=ttk.Combobox(meta,textvariable=self.page_var,state='readonly',width=18);page_choice.pack(side='right')
        page_choice.bind('<<ComboboxSelected>>',lambda event:self.select_tab(self.page_var.get()))
        notebook = ttk.Notebook(right); notebook.pack(fill='both', expand=True)
        self.visual = None
        if (self.root / 'catalog' / 'sample.json').is_file():
            from visual_workbench import VisualWorkbench
            self.visual = VisualWorkbench(notebook, self)
            notebook.add(self.visual, text='可视化编排')
        self.notebook = notebook
        from enemy_panel import EnemyTargetPanel
        self.enemy_panel=EnemyTargetPanel(notebook,self);notebook.add(self.enemy_panel,text='敌方目标')
        from status_panel import StatusRulesPanel
        self.status_panel=StatusRulesPanel(notebook,self);notebook.add(self.status_panel,text='状态条件')
        self.script_panel = None
        if self.visual is not None:
            from script_panel import ScriptPanel
            self.script_panel = ScriptPanel(notebook, self)
            notebook.add(self.script_panel, text='剧本输入与识别')
            from chaldea_panel import ChaldeaPanel
            self.chaldea_panel = ChaldeaPanel(notebook, self)
            notebook.add(self.chaldea_panel, text='Chaldea 计算与导入')
        from quest_panel import QuestPanel
        self.quest_panel = QuestPanel(notebook, self)
        notebook.add(self.quest_panel, text='关卡与状态资料')
        quick = ttk.Frame(notebook, padding=12); notebook.add(quick, text='技能操作台')
        ttk.Label(quick, text='按你的点击顺序追加技能；按钮对应配置推算站位，尚未读取游戏身份。').pack(anchor='w')
        self.quick_target = tk.StringVar(value='无指定目标')
        self.quick_target_box = ttk.Combobox(quick, textvariable=self.quick_target, state='readonly', width=48)
        ttk.Label(quick, text='下一个技能的目标（有目标技能请先选；无目标请保持默认）').pack(anchor='w', pady=(12, 2))
        self.quick_target_box.pack(anchor='w')
        self.quick_grid = ttk.Frame(quick); self.quick_grid.pack(fill='x', pady=12)
        self.quick_summary = tk.StringVar()
        ttk.Label(quick, textvariable=self.quick_summary, wraplength=650).pack(anchor='w', pady=8)
        ttk.Label(quick, text='完整动作列表可在“技能顺序”中修改目标、上移、下移和删除。').pack(anchor='w')
        ttk.Button(quick, text='连接 / 打开日服 / 重启应用（恢复待验收）', command=self.open_lifecycle).pack(anchor='w', pady=12)
        self.lists = {}
        self.list_tabs={}
        for key, label in [('regular_actions', '技能顺序'), ('groups', '指令卡与宝具'), ('sl_actions', 'SL 技能')]:
            frame = ttk.Frame(notebook, padding=12); notebook.add(frame, text=label)
            self.list_tabs[key]=frame
            help_text = ('按顺序施放常规技能，可指定目标或换人。' if key == 'regular_actions' else
                         '每组独立设置配卡门槛、完整三位置出卡（含宝具）及逐卡暴击要求。' if key == 'groups' else
                         '按玩家顺序选择 SL 技能；先试完可用组，再使用下一技能。一次技能使用计一次 SL。')
            ttk.Label(frame, text=help_text, wraplength=690).pack(anchor='w', pady=(0, 8))
            box = tk.Listbox(frame, exportselection=False, height=14)
            box.pack(fill='both', expand=True); self.lists[key] = box
            horizontal = ttk.Scrollbar(frame, orient='horizontal', command=box.xview)
            horizontal.pack(fill='x'); box.config(xscrollcommand=horizontal.set)
            controls = ttk.Frame(frame); controls.pack(fill='x', pady=8)
            for text_, fn in [('添加', lambda k=key: self.edit_item(k)),
                              ('修改', lambda k=key: self.edit_selected(k)),
                              ('删除', lambda k=key: self.delete_item(k)),
                              ('上移', lambda k=key: self.move_item(k, -1)),
                              ('下移', lambda k=key: self.move_item(k, 1))]:
                ttk.Button(controls, text=text_, command=fn).pack(side='left', padx=3)
            if key != 'groups':
                ttk.Button(controls, text='明确无技能', command=lambda k=key: self.clear_actions(k)).pack(side='left', padx=3)
            for label,fn in [('复制',lambda k=key:self.copy_item(k)),('粘贴',lambda k=key:self.paste_item(k)),
                             ('复制一项',lambda k=key:self.copy_item(k,True))]:
                ttk.Button(controls,text=label,command=fn).pack(side='left',padx=2)
        result = ttk.Frame(notebook, padding=14); notebook.add(result, text='结果要求')
        ttk.Label(result, text='伤害过线检查：要求 Break 后继续，确认未 Break 则按配置 SL').pack(anchor='w')
        self.break_var = tk.StringVar()
        ttk.Combobox(result, textvariable=self.break_var, values=['待确认', '不要求', '要求'], state='readonly').pack(anchor='w', pady=8)
        ttk.Label(result, text='需要 Break 的敌方目标（与实际观测分开）').pack(anchor='w')
        self.enemy_var = tk.StringVar()
        self.legacy_enemy_box=ttk.Combobox(result, textvariable=self.enemy_var, values=['待确认', 'enemy1', 'enemy2', 'enemy3'], state='readonly')
        self.legacy_enemy_box.pack(anchor='w', pady=8)
        ttk.Button(result,text='卡片单选 · Break / 状态对象',command=lambda:self.enemy_context('break_check')).pack(anchor='w')
        ttk.Label(result, text='Break 检查方式').pack(anchor='w')
        self.break_method_var = tk.StringVar()
        ttk.Combobox(result, textvariable=self.break_method_var,
            values=['血条变化（原方式）', 'Break图标或血条变化'], state='readonly').pack(anchor='w', pady=8)
        ttk.Label(result, text='已要求暴击但未暴击，或攻击结束未达成所需 Break：进入 SL 流程。\n'
                  '攻击与 Extra 结束后再检查；图标暂未出现不等于没过线。结果未知：暂停核对。\n'
                  '缺少所需配卡，或可用组合与 SL 技能耗尽：撤退重新开局。', wraplength=680).pack(anchor='w', pady=16)
        ttk.Button(result,text='添加退场 + 后排实际补位待确认条件',command=self.enemy_panel.retirement).pack(anchor='w')
        ttk.Button(result,text='编辑状态 / 事件 / 独立恢复条件',command=lambda:self.select_tab('状态条件')).pack(anchor='w',pady=4)
        self.party_result_status=tk.StringVar();ttk.Label(result,textvariable=self.party_result_status,wraplength=730,foreground='#8b4600').pack(anchor='w',pady=6)
        self.status = tk.StringVar(value='可从 3 回合改为 4、6、10 等任意正整数回合。')
        ttk.Label(self, textvariable=self.status, wraplength=940).pack(anchor='w', pady=(10, 0))
        from reentry_panel import ReentryPanel
        self.reentry_panel = ReentryPanel(notebook,self)
        notebook.add(self.reentry_panel,text='缺卡撤退重进')
        from editor_run_panel import RulesPanel, RunPanel
        self.rules_panel=RulesPanel(notebook,self);notebook.add(self.rules_panel,text='规则与范围')
        self.run_panel=RunPanel(notebook,self);notebook.add(self.run_panel,text='检查与开始')
        page_choice.config(values=[notebook.tab(t,'text') for t in notebook.tabs()])
        notebook.bind('<<NotebookTabChanged>>',lambda event:self.page_var.set(notebook.tab(notebook.select(),'text')))
        self.refresh_turns()

    def select_tab(self,name):
        if name.startswith('敌方配置') or name.startswith('敌方目标'):name='敌方目标'
        for tab in self.notebook.tabs():
            if self.notebook.tab(tab,'text')==name:self.notebook.select(tab);return

    def enemy_context(self,purpose,ref=None):
        self.select_tab('敌方目标')
        for label,context in self.enemy_panel.options.items():
            if context[0]==purpose and (ref is None or context[2]==ref):self.enemy_panel.current.set(label);break
        self.enemy_panel.reload()

    def new_document(self):
        if not self.may_discard():return
        win,frame=self.dialog('新建通用剧本')
        title=tk.StringVar(value='离线练习剧本');count=tk.StringVar(value='2');members=tk.StringVar(value='6')
        for label,var in [('剧本名称',title),('回合数',count)]:
            row=ttk.Frame(frame);row.pack(fill='x',pady=7)
            ttk.Label(row,text=label,width=12).pack(side='left');ttk.Entry(row,textvariable=var,width=30).pack(side='left')
        row=ttk.Frame(frame);row.pack(fill='x',pady=7);ttk.Label(row,text='编队人数',width=12).pack(side='left')
        ttk.Combobox(row,textvariable=members,values=['1','2','3','4','5','6'],state='readonly',width=8).pack(side='left')
        ttk.Label(frame,text='创建空白编队与独立回合。示例不代表已确认的实战打法。').pack(pady=8)
        def apply():
            try:
                number=int(count.get())
                if not 1<=number<=9999:raise ValueError('回合数须为1–9999')
                from enemy_targets import new_enemy_draft
                self.plan=new_enemy_draft(new_plan(number),1,'initial');self.plan['party']=self.plan['party'][:int(members.get())]
                self.plan['title']=title.get().strip() or '新剧本'
                self.path=None;self.index=0;self.title_var.set(self.plan['title'])
                self.saved=json.dumps(self.plan,sort_keys=True,ensure_ascii=False)
                self.history=History(self.plan);self.run_panel.first.set('1');self.run_panel.last.set(str(number))
                self.run_panel.reset_document()
                self.refresh_turns();win.destroy();self.status.set('空白剧本已创建；点击角色、技能与卡面编排，然后另存。')
            except ValueError as exc:self.error(exc)
        ttk.Button(frame,text='创建空白剧本',command=apply).pack(pady=8)
        return dict(window=win,title=title,count=count,members=members,apply=apply)

    def undo(self,delta):
        try:
            if delta<0:self.commit()
            item=self.history.step(delta)
            if item is None:self.status.set('没有可%s的修改。'%('撤销' if delta<0 else '重做'));return
            self.history_loading=True;self.plan,self.index=item
            self.index=min(self.index,len(self.plan['turns'])-1);self.title_var.set(self.plan['title']);self.refresh_turns()
            self.status.set('已%s；尚未覆盖保存文件。'%('撤销' if delta<0 else '重做'))
        except (ValueError,KeyError) as exc:self.error(exc)
        finally:self.history_loading=False

    def turn_operation(self,operation):
        try:
            self.commit();destination=None
            if operation in ('up','down'):destination=self.index+(-1 if operation=='up' else 1);operation='move'
            self.plan,self.index=edit_turns(self.plan,self.index,operation,destination)
            self.refresh_turns();self.status.set('回合已调整；Wave保留，身份/换人推算已重新校验。可撤销。')
        except (ValueError,KeyError) as exc:self.error(exc)

    def copy_item(self,key,append=False):
        index=self.selected(key)
        if index is None:self.status.set('先选择要复制的动作或卡组。');return
        self.commit();self.clipboard=(key,deepcopy(self.plan['turns'][self.index][key][index]))
        if append:self.paste_item(key)
        else:self.status.set('已复制；切换回合后在对应列表粘贴。')

    def paste_item(self,key):
        if not self.clipboard or self.clipboard[0]!=key:self.status.set('剪贴板没有此类型的动作或卡组。');return
        self.commit();self.store_item(key,None,duplicate(self.clipboard[1]))
        self.status.set('已粘贴为独立动作/卡组，可撤销；真实身份与物理卡仍需执行时核验。')

    def error(self, exc):
        messagebox.showerror('配置未保存', str(exc), parent=self.winfo_toplevel())

    def commit(self):
        turn = self.plan['turns'][self.index]
        if not (turn.get('wave_confirmed') is False and self.wave_var.get() == '待确认'):
            wave = int(self.wave_var.get())
            if wave < 1:
                raise ValueError('Wave 必须是正整数')
            turn['wave'] = wave
            if 'wave_confirmed' in turn:
                turn['wave_confirmed'] = True
        result=deepcopy(turn['result_requirements'])
        result.update(require_break={'待确认': None, '不要求': False, '要求': True}[self.break_var.get()],
                      break_target=None if self.enemy_var.get() == '待确认' else self.enemy_var.get())
        turn['result_requirements']=result
        if self.break_method_var.get() == 'Break图标或血条变化':
            turn['result_requirements']['break_detection'] = 'icon_or_bar'
        elif 'break_detection' in result:result['break_detection']='bar_count'
        self.plan['title'] = self.title_var.get()
        validate(self.plan)
        if not self.history_loading:self.history.record(self.plan,self.index)

    def refresh_turns(self):
        self.loading = True
        self.turn_list.delete(0, 'end')
        for turn in self.plan['turns']:
            self.turn_list.insert('end', 'T%d · Wave %s' % (turn['turn'],
                '待确认' if turn.get('wave_confirmed') is False else turn['wave']))
        self.turn_list.selection_set(self.index); self.turn_list.see(self.index)
        self.count_var.set(str(len(self.plan['turns'])))
        self.show_turn()
        if hasattr(self,'reentry_panel'):self.reentry_panel.reload()
        self.loading = False

    def select_turn(self, event=None):
        if self.loading or not self.turn_list.curselection():
            return
        index = self.turn_list.curselection()[0]
        if index == self.index:
            return
        try:
            self.commit()
            self.index = index
            self.show_turn()
        except (ValueError, KeyError) as exc:
            self.turn_list.selection_clear(0, 'end'); self.turn_list.selection_set(self.index)
            self.error(exc)

    def member_names(self):
        return {p['party_member_id']: '%s · %s' % (p['party_member_id'], p['display_name'] or '身份待填写') for p in self.plan['party']}

    def describe_action(self, action):
        names = self.member_names(); names['master'] = '御主'
        ref=action.get('master_skill_ref') or {}
        if action['kind'] == 'swap':
            prefix='御主技能%d · %s · '%(action['master_skill'],ref['name']) if ref.get('name') else ''
            return prefix+'换人：%s → %s' % (names[action['out_ref']], names[action['in_ref']])
        target = action.get('target_ref')
        unconfirmed = ('source_target_status' in action and not target and
                       action.get('target_status')!='local_catalog_no_single_target' and
                       not action['source_target_status'].startswith('资料显示无需'))
        actor=names[action['actor_ref']]+(' · '+ref['name'] if action['actor_ref']=='master' and ref.get('name') else '')
        from enemy_targets import selection_for
        s=selection_for(self.plan,self.plan['turns'][self.index]['turn_id'],'skill',action_ref=action.get('action_id'))
        if s:
            label=next((r.get('display_name') or r['enemy_id'] for r in self.plan['enemy_targets']['enemies'] if r['enemy_id']==s.get('enemy_ref')),'待确认')
            return '%s 技能%d → %s（计划敌方；%s）'%(actor,action['skill'],'全体' if s.get('effect_scope')=='all' else label,s.get('interaction') or '选人方式待确认')
        text='%s 技能%d → %s' % (actor, action['skill'],
            '目标待确认' if unconfirmed else names.get(target, target or '无指定目标'))
        if action.get('editor_special_option'):text+=' · 选项：'+action['editor_special_option']
        return text

    def show_turn(self):
        turn = self.plan['turns'][self.index]
        self.turn_label.config(text='第 %d 回合' % turn['turn'])
        self.wave_var.set('待确认' if turn.get('wave_confirmed') is False else str(turn['wave']))
        self.break_var.set({None: '待确认', False: '不要求', True: '要求'}[turn['result_requirements']['require_break']])
        self.enemy_var.set(turn['result_requirements']['break_target'] or '待确认')
        self.break_method_var.set('Break图标或血条变化' if
            turn['result_requirements'].get('break_detection') == 'icon_or_bar' else '血条变化（原方式）')
        names = self.member_names()
        for key, box in self.lists.items():
            box.delete(0, 'end')
            values = turn.get(key)
            if values is None:
                box.insert('end', '待确认：添加技能，或明确选择“无技能”')
                continue
            for i, value in enumerate(values, 1):
                if key == 'groups':
                    seq = ' → '.join('%s %s%s' % (names[c['owner_ref']], c.get('color', '宝具'),
                         '★' if c.get('require_critical') else '?' if c.get('require_critical') is None and c['card_kind'] == 'normal' else '')
                                     for c in value['attack_sequence']) or '完整出卡待配置'
                    text = '%s [%s] | %s' % (names[value['owner_ref']], value['gate_order'], seq)
                else:
                    text = self.describe_action(value)
                box.insert('end', '%d. %s' % (i, text))
        self.refresh_quick()
        if self.visual is not None:
            self.visual.refresh()
        if hasattr(self,'rules_panel'):self.rules_panel.reload()
        if hasattr(self,'enemy_panel'):self.enemy_panel.reload()
        if hasattr(self,'status_panel'):self.status_panel.reload()
        if hasattr(self,'chaldea_panel'):self.chaldea_panel.reload()
        if hasattr(self,'quest_panel'):self.quest_panel.reload()
        if hasattr(self,'party_result_status'):
            rules=[r for r in (self.plan.get('status_rules') or {}).get('rules',[]) if (r.get('checkpoint') or {}).get('turn_id')==turn['turn_id']]
            self.party_result_status.set('当前回合状态/退场规则：%s；编辑入口仅生成待审草稿，执行仍unsupported。'%(', '.join(str(r.get('rule_id')) for r in rules) or '无'))
        new_break=any(s.get('purpose')=='break_check' and s.get('turn_id')==turn['turn_id'] for s in (self.plan.get('enemy_targets') or {}).get('selections',[]))
        self.legacy_enemy_box.config(state='disabled' if new_break else 'readonly')
        if not self.history_loading:self.history.record(self.plan,self.index)

    def refresh_quick(self):
        from plan_builders import planned_front
        names = self.member_names()
        self.quick_targets = {'无指定目标': None}
        self.quick_targets.update({v: k for k, v in names.items()})
        self.quick_targets.update({'敌方 %d' % i: 'enemy%d' % i for i in range(1, 4)})
        self.quick_target_box.config(values=list(self.quick_targets))
        if self.quick_target.get() not in self.quick_targets:
            self.quick_target.set('无指定目标')
        for widget in self.quick_grid.winfo_children(): widget.destroy()
        try:
            front = planned_front(self.plan, self.index)
        except ValueError as exc:
            self.quick_summary.set(str(exc)); return
        for row, actor in enumerate(front):
            ttk.Label(self.quick_grid, text='%d 号位\n%s' % (row+1, names.get(actor, '身份待配置')),
                      wraplength=190, width=26).grid(row=row, column=0, padx=4, pady=8)
            for number in range(1, 4):
                ttk.Button(self.quick_grid, text='技能 %d' % number,
                           state='normal' if actor else 'disabled',
                           command=lambda a=actor, n=number: self.quick_skill(a, n)).grid(row=row, column=number, padx=4)
            ttk.Button(self.quick_grid, text='宝具 + 红 + 红…', state='normal' if actor else 'disabled',
                       command=lambda a=actor: self.quick_attack(a)).grid(row=row, column=4, padx=4)
        actions = self.plan['turns'][self.index]['regular_actions'] or []
        self.quick_summary.set('已排 %d 步（最近三步）：\n%s' % (len(actions), '\n'.join(
            '%d. %s' % (i+1, self.describe_action(a)) for i, a in enumerate(actions) if i >= len(actions)-3)))

    def quick_skill(self, actor, number):
        from plan_builders import skill_action
        try:
            self.commit()
            self.store_item('regular_actions', None,
                            skill_action(actor, number, self.quick_targets[self.quick_target.get()]))
            self.status.set('已追加技能，可继续点击；保存剧本不会释放技能。')
        except (ValueError, KeyError) as exc:
            self.error(exc)

    def quick_attack(self, actor):
        from plan_builders import np_bb_group
        self.commit()
        self.edit_group(None, np_bb_group(actor))

    def open_lifecycle(self):
        from lifecycle_panel import install
        install(self.winfo_toplevel(), self.root)

    def resize(self):
        try:
            count = int(self.count_var.get())
            self.commit()
            if count!=len(self.plan['turns']):check_turn_references(self.plan)
            resize_turns(self.plan, count)
            self.index = min(self.index, count - 1)
            self.refresh_turns()
            self.status.set('当前 %d 回合；保留 %d 个暂不启用的尾部回合。' % (count, len(self.plan['inactive_turns'])))
        except (ValueError, KeyError) as exc:
            self.error(exc)

    def dialog(self, title):
        win = tk.Toplevel(self); win.title(title); win.transient(self.winfo_toplevel())
        win.grab_set()
        frame = ttk.Frame(win, padding=16); frame.pack(fill='both', expand=True)
        def center():
            if not win.winfo_exists(): return
            win.update_idletasks()
            parent = self.winfo_toplevel()
            width, height = win.winfo_width(), win.winfo_height()
            x = parent.winfo_rootx() + (parent.winfo_width() - width) // 2
            y = parent.winfo_rooty() + (parent.winfo_height() - height) // 2
            x = max(0, min(x, win.winfo_screenwidth() - width - 16))
            y = max(0, min(y, win.winfo_screenheight() - height - 70))
            win.geometry('+%d+%d' % (x, y))
        # Geometry requests are not reflected in winfo_width until the window maps.
        ticket = win.after(60, center)
        def cancel_center(event):
            if event.widget == win:
                try: win.after_cancel(ticket)
                except tk.TclError: pass
        win.bind('<Destroy>', cancel_center)
        return win, frame

    def choice(self, frame, label, options, value):
        row = ttk.Frame(frame); row.pack(fill='x', pady=4)
        ttk.Label(row, text=label, width=18).pack(side='left')
        var = tk.StringVar(value=value)
        ttk.Combobox(row, values=options, textvariable=var, state='readonly', width=32).pack(side='left')
        return var

    def edit_party(self):
        self.commit()
        win, frame = self.dialog('阵容身份与初始站位')
        ttk.Label(frame, text='身份保持固定；初始站位与战斗中实际位置分开。可留空保存为待确认。').pack()
        rows = []
        party = deepcopy(self.plan['party'])
        for p in party:
            row = ttk.Frame(frame); row.pack(fill='x', pady=5)
            ttk.Label(row, text=p['party_member_id'], width=18).pack(side='left')
            name = tk.StringVar(value=p['display_name']); slot = tk.StringVar(value=str(p.get('initial_slot') or '待确认'))
            ttk.Entry(row, textvariable=name, width=24).pack(side='left')
            ttk.Combobox(row, textvariable=slot, values=['待确认', '1', '2', '3', '4', '5', '6'], width=8, state='readonly').pack(side='left')
            rows.append((p, name, slot))
        def apply():
            candidate = deepcopy(self.plan)
            for p, name, slot in rows:
                if p['display_name'] != name.get().strip():
                    p.pop('data_ref', None)
                    p.pop('skill_config', None)
                    p['recognition_ref'] = None
                p.update(display_name=name.get().strip(), initial_slot=None if slot.get() == '待确认' else int(slot.get()))
            candidate['party'] = party
            try:
                validate(candidate); self.plan = candidate; self.show_turn(); win.destroy()
            except ValueError as exc:
                self.error(exc)
        ttk.Button(frame, text='保存阵容', command=apply).pack(pady=8)
        if len(party) < 6:
            def add():
                used = {p['party_member_id'] for p in party}
                key = next('member%d' % i for i in range(1, 8) if 'member%d' % i not in used)
                # Commit typed existing fields before reopening the expanded editor.
                apply()
                if not win.winfo_exists():
                    self.plan['party'].append(dict(party_member_id=key, display_name='', initial_slot=None))
                    self.edit_party()
            ttk.Button(frame, text='添加阵容成员', command=add).pack()

    def selected(self, key):
        selected = self.lists[key].curselection()
        values = self.plan['turns'][self.index].get(key)
        return selected[0] if selected and values else None

    def edit_selected(self, key):
        index = self.selected(key)
        if index is not None:
            self.edit_item(key, index)

    def store_item(self, key, index, value):
        candidate = deepcopy(self.plan)
        turn = candidate['turns'][self.index]
        if turn.get(key) is None:
            turn[key] = []
        if index is None:
            turn[key].append(value)
        else:
            turn[key][index] = value
        validate(candidate); self.plan = candidate
        self.show_turn()

    def edit_item(self, key, index=None):
        self.commit()
        value = deepcopy(self.plan['turns'][self.index][key][index]) if index is not None else None
        if key == 'groups':
            return self.edit_group(index, value)
        if key=='regular_actions' and value and self.visual is not None and (
                value.get('actor_ref')=='master' or (value.get('kind')=='swap' and value.get('master_skill'))):
            return self.visual.master_skills.open(value.get('master_skill',value.get('skill')),index)
        win, frame = self.dialog('SL 技能' if key == 'sl_actions' else '技能 / 换人')
        names = self.member_names(); names['master'] = '御主'
        inverse = {v: k for k, v in names.items()}
        default = next(iter(names))
        kind = self.choice(frame, '动作类型', ['技能'] if key == 'sl_actions' else ['技能', '换人'],
                           '换人' if value and value['kind'] == 'swap' else '技能')
        actor = self.choice(frame, '技能使用者', list(names.values()), names[(value or {}).get('actor_ref', default)])
        skill = self.choice(frame, '技能编号', ['1', '2', '3'], str((value or {}).get('skill', 1)))
        targets = dict(names); targets.pop('master'); targets.update({None: '无指定目标', 'enemy1': '敌方 1', 'enemy2': '敌方 2', 'enemy3': '敌方 3'})
        from enemy_targets import selection_for
        intent=selection_for(self.plan,self.plan['turns'][self.index]['turn_id'],'skill',action_ref=(value or {}).get('action_id'))
        if intent:targets[None]='由敌方合同独立设置（敌方目标页）'
        target_pending = bool(self.plan.get('chaldea_import') and value and value.get('source_target_status') and value.get('target_ref') is None and
                              not value['source_target_status'].startswith('资料显示无需') and not intent)
        pending_label = '待确认，请选择目标'
        target = self.choice(frame, '技能目标', ([pending_label] if target_pending else []) + list(targets.values()),
                             pending_label if target_pending else targets[(value or {}).get('target_ref')])
        special=tk.StringVar(value=(value or {}).get('editor_special_option',''))
        row=ttk.Frame(frame);row.pack(fill='x',pady=4)
        ttk.Label(row,text='特殊选项（未支持草稿）',width=23).pack(side='left');ttk.Entry(row,textvariable=special,width=35).pack(side='left')
        party_names = list(self.member_names().values())
        out = self.choice(frame, '换出身份（换人用）', party_names, names[(value or {}).get('out_ref', default)])
        inc = self.choice(frame, '换入身份（换人用）', party_names, names[(value or {}).get('in_ref', default)])
        ttk.Label(frame, text='换人使用身份记录；技能的特殊选项和真实调用编码仍需适配。').pack(pady=8)
        def apply():
            if kind.get()=='技能' and target.get()==pending_label:
                self.error(ValueError('请明确选择技能目标；无需选人时选择“无指定目标”。'));return
            action = deepcopy(value) if value else dict(action_id=uuid.uuid4().hex)
            for field in ('actor_ref','skill','target_ref','out_ref','in_ref','editor_special_option'):action.pop(field,None)
            if self.plan.get('chaldea_import'):action.pop('source_target_status',None)
            if kind.get() == '换人':
                action.update(kind='swap', out_ref=inverse[out.get()], in_ref=inverse[inc.get()])
            else:
                action.update(kind='skill', actor_ref=inverse[actor.get()], skill=int(skill.get()),
                              target_ref=next(k for k, v in targets.items() if v == target.get()))
                if special.get().strip():action['editor_special_option']=special.get().strip()
            try:
                self.store_item(key, index, action); win.destroy()
            except ValueError as exc:
                self.error(exc)
        ttk.Button(frame, text='保存动作', command=apply).pack(pady=8)

    def edit_group(self, index, value):
        if self.visual is not None and any(self.visual.record(m) for m in self.plan['party']):
            return self.visual.cards(index,value)
        return self.edit_group_fields(index,value)

    def edit_group_fields(self, index, value):
        win, frame = self.dialog('配卡组：门槛与完整攻击顺序')
        names = self.member_names(); inverse = {v: k for k, v in names.items()}
        first = next(iter(names))
        owner = self.choice(frame, '配卡主手', list(names.values()), names[value['owner_ref'] if value else first])
        gate = tk.StringVar(value=value['gate_order'] if value else '')
        row = ttk.Frame(frame); row.pack(fill='x', pady=6)
        ttk.Label(row, text='本组所需普通卡', width=18).pack(side='left')
        ttk.Entry(row, textvariable=gate, width=16).pack(side='left')
        ttk.Label(row, text='例如 QAB、BAA、AA').pack(side='left', padx=8)
        ttk.Label(frame, text='以下是实际攻击顺序，宝具占一个位置；AA 门槛不会自动补成三张。').pack(pady=8)
        cards = []
        seq = value['attack_sequence'] if value else []
        for i in range(3):
            old = seq[i] if i < len(seq) else None
            box = ttk.LabelFrame(frame, text='第 %d 个攻击位置' % (i + 1), padding=6); box.pack(fill='x', pady=4)
            who = self.choice(box, '使用者', list(names.values()), names[old['owner_ref'] if old else first])
            typ = self.choice(box, '指令卡 / 宝具', ['待配置', 'Q', 'A', 'B', '宝具'],
                              ('宝具' if old['card_kind'] == 'np' else old['color']) if old else '待配置')
            crit = self.choice(box, '要求暴击', ['待确认', '不要求', '要求'],
                               {None: '待确认', False: '不要求', True: '要求'}[old.get('require_critical')] if old else '不要求')
            cards.append((who, typ, crit))
        def apply():
            try:
                group = make_group(inverse[owner.get()], gate.get())
                if value:
                    preserved=deepcopy(value);preserved.update(group);preserved['group_id']=value['group_id'];group=preserved
                group['attack_sequence']=[]
                blank = False
                for who, typ, crit in cards:
                    if typ.get() == '待配置':
                        blank = True
                        continue
                    if blank:
                        raise ValueError('攻击顺序不能跳过前面的空位置')
                    old=seq[len(group['attack_sequence'])] if len(seq)>len(group['attack_sequence']) else {}
                    card=deepcopy(old);card.update(owner_ref=inverse[who.get()], card_kind='np' if typ.get() == '宝具' else 'normal')
                    if card['card_kind'] == 'normal':
                        card.update(color=typ.get(), require_critical={'待确认': None, '不要求': False, '要求': True}[crit.get()])
                    else:
                        card.pop('color',None);card.pop('require_critical',None)
                    group['attack_sequence'].append(card)
                self.store_item('groups', index, group); win.destroy()
            except (ValueError, KeyError) as exc:
                self.error(exc)
        ttk.Button(frame, text='保存本组', command=apply).pack(pady=10)

    def delete_item(self, key):
        index = self.selected(key)
        if index is not None:
            self.commit(); self.plan['turns'][self.index][key].pop(index); self.show_turn()

    def move_item(self, key, delta):
        index = self.selected(key)
        values = self.plan['turns'][self.index].get(key) or []
        if index is not None and 0 <= index + delta < len(values):
            self.commit(); values[index], values[index + delta] = values[index + delta], values[index]
            self.show_turn(); self.lists[key].selection_set(index + delta)

    def clear_actions(self, key):
        if self.plan['turns'][self.index].get(key):
            if not messagebox.askyesno('清空当前回合技能', '将删除当前页的技能列表，确定设为无技能？', parent=self.winfo_toplevel()):
                return
        self.commit(); self.plan['turns'][self.index][key] = []; self.show_turn()

    def save(self,bind_enemy=False,confirm_import=False):
        try:
            self.commit()
            path = filedialog.asksaveasfilename(parent=self.winfo_toplevel(), title='保存多回合剧本',
                    initialdir=str(self.root / 'plans'), initialfile=Path(self.path).name if self.path else '我的剧本.json',
                    defaultextension='.json', filetypes=[('剧本 JSON', '*.json')])
            if not path:
                return False
            baseline=(self.root/'plans/alice-max-t1-test-1.0.json').resolve()
            if Path(path).resolve()==baseline:
                raise ValueError('原版有珠满值T1是冻结基准，请另存其他文件名。')
            candidate=deepcopy(self.plan)
            if self.saved!=json.dumps(candidate,sort_keys=True,ensure_ascii=False):
                candidate['revision']=candidate.get('revision',1)+1
            if bind_enemy:
                from status_rules import bind_plan as bind_state
                from enemy_targets import bind_plan as bind_targets
                bind_plan=bind_state if 'status_rules' in candidate else bind_targets
                candidate=bind_plan(candidate)
            if confirm_import:
                from script_input import confirm_imported_draft
                candidate=confirm_imported_draft(candidate)
            save_reviewed_plan(candidate, path);self.plan=candidate; self.path = path
            self.saved = json.dumps(self.plan, sort_keys=True, ensure_ascii=False)
            self.history.record(self.plan,self.index)
            self.enemy_panel.reload()
            self.status_panel.reload()
            self.status.set('已保存 %d 回合：%s；配置/执行/现场提示 %d。' % (len(self.plan['turns']), path, len(issues(self.plan))))
            return True
        except (ValueError, KeyError, OSError) as exc:
            self.error(exc)
            return False

    def may_discard(self):
        try:
            self.commit()
        except (ValueError, KeyError) as exc:
            self.error(exc); return False
        if self.saved == json.dumps(self.plan, sort_keys=True, ensure_ascii=False):
            return True
        answer = messagebox.askyesnocancel('未保存的修改', '是否先保存当前剧本？', parent=self.winfo_toplevel())
        return False if answer is None else (self.save() if answer else True)

    def open(self):
        if not self.may_discard():
            return
        path = filedialog.askopenfilename(parent=self.winfo_toplevel(), filetypes=[('剧本 JSON', '*.json')])
        if not path:
            return
        try:
            plan = load_plan(path)
            self.plan = plan; self.path = path; self.index = 0
            self.title_var.set(plan.get('title', plan['plan_id']))
            self.saved = json.dumps(plan, sort_keys=True, ensure_ascii=False)
            self.history=History(plan)
            self.run_panel.reset_document()
            self.run_panel.first.set(str(plan.get('execution_scope',{}).get('first_turn',1)))
            self.run_panel.last.set(str(plan.get('execution_scope',{}).get('last_turn',len(plan['turns']))))
            self.refresh_turns(); self.status.set('已载入；旧草案中的待确认字段继续保留。')
        except (ValueError, KeyError, TypeError, OSError) as exc:
            self.error(exc)

    def open_alice(self):
        self.load_document(self.root/'plans/alice-max-t1-independent-test-20261029.json')

    def load_document(self,path):
        if not self.may_discard():return
        try:
            plan=load_plan(path);self.plan=plan;self.path=str(Path(path).resolve());self.index=0
            self.title_var.set(plan.get('title',plan['plan_id']));self.saved=json.dumps(plan,sort_keys=True,ensure_ascii=False)
            self.history=History(plan);self.refresh_turns()
            self.run_panel.first.set(str(plan.get('execution_scope',{}).get('first_turn',1)))
            self.run_panel.last.set(str(plan.get('execution_scope',{}).get('last_turn',len(plan['turns']))))
            self.select_tab('检查与开始');self.run_panel.show_plan()
        except (ValueError,OSError,KeyError) as exc:self.error(exc)

    def reload_saved(self):
        if not self.path:return
        try:
            from editor_task_view import differences
            disk=load_plan(self.path);changes=differences(self.plan,disk)
            win=tk.Toplevel(self);win.title('保存版本差异 · 当前任务快照不变')
            text=tk.Text(win,width=100,height=25,wrap='word');text.pack(fill='both',expand=True)
            text.insert('end',json.dumps(changes,ensure_ascii=False,indent=2) if changes else '磁盘与编辑版本相同。')
            text.config(state='disabled')
            ttk.Button(win,text='载入磁盘版本',command=lambda:(self.load_document(self.path),win.destroy())).pack(pady=8)
        except (ValueError,OSError) as exc:self.error(exc)

    def check(self):
        self.select_tab('检查与开始');self.run_panel.inspect()


def install(menu, root):
    old = getattr(menu, '_automata_plan_window', None)
    if old is not None and old.winfo_exists():
        old.lift(); return
    win = tk.Toplevel(menu.bb); menu._automata_plan_window = win
    win.title('FGO Automata · 多回合剧本'); win.geometry('1080x720'); win.minsize(920, 600)
    editor = PlanEditor(win, root)
    def close():
        if editor.may_discard():
            editor.run_panel.pause_on_close()
            menu._automata_plan_window = None; win.destroy()
    win.protocol('WM_DELETE_WINDOW', close)
    return editor


if __name__ == '__main__':
    import sys
    root = tk.Tk(); root.title('FGO Automata · 多回合剧本'); root.geometry('1080x720'); root.minsize(920, 600)
    folder = Path(__file__).parent
    initial = load_plan(folder / 'plans' / 'video-roster-t1.json') if '--sample' in sys.argv else None
    if '--plan' in sys.argv:
        initial = load_plan(Path(sys.argv[sys.argv.index('--plan')+1]))
    editor = PlanEditor(root, folder, initial)
    if '--plan' in sys.argv:
        editor.path=str(Path(sys.argv[sys.argv.index('--plan')+1]).resolve())
        editor.run_panel.last.set(str(initial.get('execution_scope',{}).get('last_turn',len(initial['turns']))))
    if '--calculator' in sys.argv and editor.script_panel is not None:
        root.title('FGO Automata · 剧本计算器')
        editor.notebook.select(editor.chaldea_panel)
    if '--enemies' in sys.argv:editor.select_tab('敌方目标')
    if '--status' in sys.argv:editor.select_tab('状态条件')
    if '--run' in sys.argv:editor.select_tab('检查与开始');editor.run_panel.show_plan()
    def close_editor():
        if editor.may_discard():editor.run_panel.pause_on_close();root.destroy()
    root.protocol('WM_DELETE_WINDOW',close_editor)
    root.mainloop()
