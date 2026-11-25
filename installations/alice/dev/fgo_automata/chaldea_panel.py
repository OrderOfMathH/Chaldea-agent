"""Chaldea calculation entry and explicit review of its imported plan."""
import subprocess
import webbrowser
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog

from chaldea_workflow import source_summary, adopt_attack
from script_input import import_confirmation_valid
from status_panel import scroll_frame


CRITICAL_POLICIES = {'待确认': 'unknown', '按源模拟暴击设为要求': 'require_source',
                     '普通卡均不要求暴击': 'ignore'}


class ChaldeaPanel(ttk.Frame):
    def __init__(self, parent, editor):
        super(ChaldeaPanel, self).__init__(parent)
        self.editor = editor
        body = scroll_frame(self)
        ttk.Label(body, text='Chaldea 计算 → 导入 → 补充执行条件',
                  font=('Microsoft YaHei UI', 14, 'bold')).pack(anchor='w')
        ttk.Label(body, text='伤害、NP 回收和 Buff 模拟在原 Chaldea 计算器中完成。分享不含完整伤害 / NP 结果；这里保留队伍、动作与额外执行条件。',
                  wraplength=780).pack(anchor='w', pady=6)
        opening = ttk.Frame(body); opening.pack(fill='x', pady=4)
        ttk.Button(opening, text='打开 Chaldea 网页计算器', command=self.open_web).pack(side='left')
        ttk.Button(opening, text='选择本地 Chaldea 程序…', command=self.open_local).pack(side='left', padx=5)
        ttk.Button(opening, text='粘贴 / 打开分享并预览', command=self.open_input).pack(side='left')
        self.share_quest_button = ttk.Button(body, text='查看分享关卡', command=self.open_share_quest)
        self.share_quest_button.pack(anchor='w', pady=4)
        ttk.Label(body, text='在 Chaldea 保存并导出含动作的分享数据；在“剧本输入与识别”页识别、预览并应用，再返回本页。',
                  wraplength=780).pack(anchor='w', pady=4)
        summary_box = ttk.Frame(body); summary_box.pack(fill='x', pady=5)
        self.summary = tk.Text(summary_box, height=8, width=70, wrap='word', state='disabled')
        summary_scroll = ttk.Scrollbar(summary_box, command=self.summary.yview); summary_scroll.pack(side='right', fill='y')
        self.summary.config(yscrollcommand=summary_scroll.set); self.summary.pack(fill='x', expand=True)
        attack = ttk.LabelFrame(body, text='采用当前回合的源攻击顺序', padding=8); attack.pack(fill='x')
        self.sequence = tk.StringVar()
        ttk.Label(attack, textvariable=self.sequence, wraplength=750).pack(anchor='w')
        row = ttk.Frame(attack); row.pack(fill='x', pady=5)
        ttk.Label(row, text='配卡门槛角色').pack(side='left')
        self.owner = tk.StringVar()
        self.owner_box = ttk.Combobox(row, textvariable=self.owner, state='readonly', width=29)
        self.owner_box.pack(side='left', padx=5)
        ttk.Label(row, text='所需普通卡').pack(side='left')
        self.gate = tk.StringVar()
        ttk.Entry(row, textvariable=self.gate, width=9).pack(side='left', padx=5)
        ttk.Label(row, text='例如 QAB / AA').pack(side='left')
        row = ttk.Frame(attack); row.pack(fill='x', pady=4)
        ttk.Label(row, text='实际暴击要求').pack(side='left')
        self.critical = tk.StringVar(value='待确认')
        ttk.Combobox(row, textvariable=self.critical, values=list(CRITICAL_POLICIES),
                     state='readonly', width=27).pack(side='left', padx=5)
        self.adopt_button = ttk.Button(row, text='追加为下一优先级卡组', command=self.adopt)
        self.adopt_button.pack(side='left')
        self.color_warning = tk.StringVar()
        ttk.Label(attack, textvariable=self.color_warning, wraplength=750,
                  foreground='#995300').pack(anchor='w', pady=(2,4))
        ttk.Label(attack, text='源模拟的 critical 不会自动变成实战要求。门槛是进攻前所需配卡；宝具不计入门槛。',
                  wraplength=750, foreground='#666666').pack(anchor='w')
        extras = ttk.LabelFrame(body, text='补齐 Chaldea 分享之外的条件', padding=7); extras.pack(fill='x', pady=8)
        for i, (label, tab) in enumerate([('技能与目标', '技能顺序'), ('多组指令卡 / 优先级', '指令卡与宝具'),
                ('SL 技能顺序', 'SL 技能'), ('Break / 退场与补位', '结果要求'),
                ('状态条件与恢复', '状态条件'), ('缺卡撤退重进', '缺卡撤退重进')]):
            ttk.Button(extras, text=label, command=lambda name=tab:editor.select_tab(name)).grid(
                row=i//3, column=i%3, sticky='ew', padx=3, pady=3)
        for i in range(3): extras.columnconfigure(i, weight=1)
        final = ttk.Frame(body); final.pack(fill='x', pady=5)
        ttk.Button(final, text='保存并确认已核对当前导入剧本', command=self.confirm).pack(side='left')
        ttk.Button(final, text='交给 Automata', command=self.handoff).pack(side='left', padx=5)
        self.status = tk.StringVar()
        ttk.Label(body, textvariable=self.status, wraplength=780, foreground='#805400').pack(anchor='w', pady=5)

    def open_web(self):
        try:
            if not webbrowser.open('https://chaldea.center/laplace', new=2):
                raise OSError('未能打开浏览器，请检查默认浏览器设置。')
            self.status.set('已请求打开原 Chaldea 计算器；算好后导出分享，再回到本页导入。')
        except OSError as exc:
            self.editor.error(exc)

    def open_local(self):
        path = filedialog.askopenfilename(parent=self.winfo_toplevel(), title='选择已安装的 Chaldea 程序',
                                          filetypes=[('Windows 程序', '*.exe')])
        if not path: return
        try:
            program = Path(path).resolve()
            subprocess.Popen([str(program)], cwd=str(program.parent))
            self.status.set('已请求打开所选 Chaldea 程序；请在其中计算并导出分享。')
        except OSError as exc:
            self.editor.error(exc)

    def open_input(self):
        self.editor.select_tab('剧本输入与识别')
        self.editor.script_panel.input.focus_set()

    def open_share_quest(self):
        quest = ((self.editor.plan.get('chaldea_import') or {}).get('source') or {}).get('quest')
        self.editor.quest_panel.open_source_quest(quest)
        self.editor.select_tab('关卡与状态资料')

    def reload(self):
        plan = self.editor.plan
        self.summary.config(state='normal'); self.summary.delete('1.0', 'end')
        self.summary.insert('end', source_summary(plan)); self.summary.config(state='disabled')
        quest = ((plan.get('chaldea_import') or {}).get('source') or {}).get('quest')
        self.share_quest_button.config(state='normal' if isinstance(quest,dict) and quest else 'disabled')
        self.members = {label: mid for mid, label in self.editor.member_names().items()}
        self.owner_box.config(values=['请选择门槛角色'] + list(self.members))
        if self.owner.get() not in self.members: self.owner.set('请选择门槛角色')
        turn = plan['turns'][self.editor.index]
        names = self.editor.member_names()
        cards = turn.get('imported_attack_sequence')
        if cards:
            parts = ['%d. %s %s' % (i+1, names.get(c['owner_ref'], c['owner_ref']),
                     '宝具' if c['card_kind']=='np' else c.get('color') or '卡色待确认')
                     for i, c in enumerate(cards)]
            self.sequence.set('T%d：%s' % (turn['turn'], ' → '.join(parts)))
        else:
            self.sequence.set('T%d 没有尚待采用的源攻击顺序；已采用的卡组可在“指令卡与宝具”中编辑。' % turn['turn'])
        conflicts = ['第%d张：源色 %s / Atlas 默认 %s' %
                     (i+1, c.get('color') or '未知', c.get('atlas_default_color') or '未知')
                     for i,c in enumerate(cards or []) if c.get('color_status')=='source_atlas_conflict_or_unknown']
        self.color_warning.set(('卡色需核对：'+'；'.join(conflicts)+'。采用保留明确源色，不会改成 Atlas 默认色；实战卡色仍需识别。') if conflicts else '')
        self.adopt_button.config(state='normal' if cards else 'disabled')
        self.status.set('当前导入版本已记录人工核对；仍需满足配置、观测与执行检查。' if import_confirmation_valid(plan)
                        else '导入后请核对队伍、装备、Wave、技能目标、卡组、SL 与结果条件，再保存并确认。')

    def adopt(self):
        try:
            self.editor.commit()
            if self.owner.get() not in self.members: raise ValueError('请明确选择配卡门槛角色。')
            self.editor.plan = adopt_attack(self.editor.plan, self.editor.index,
                self.members[self.owner.get()], self.gate.get().strip().upper(), CRITICAL_POLICIES[self.critical.get()])
            self.editor.show_turn()
            self.status.set('已追加源攻击为下一优先级卡组；旧组保留。请继续核对逐卡暴击与其他条件。')
        except (ValueError, KeyError) as exc:
            self.editor.error(exc)

    def confirm(self):
        bind = 'enemy_targets' in self.editor.plan or 'status_rules' in self.editor.plan
        if self.editor.save(bind_enemy=bind, confirm_import=True): self.reload()

    def handoff(self):
        self.editor.script_panel.handoff()
        self.editor.select_tab('剧本输入与识别')
