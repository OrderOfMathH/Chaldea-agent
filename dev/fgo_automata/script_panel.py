"""Script input/review calculator panel, embedded in the original editor."""
import json
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog

from script_input import EXAMPLE, analyze, apply_review, report_text
from execution_handoff import build_request, preflight, write_request, offline_review
from execution_contract import contract_text
from visual_model import execution_preview, read_master_catalog


class ScriptPanel(ttk.Frame):
    def __init__(self, parent, editor):
        super(ScriptPanel, self).__init__(parent, padding=10)
        self.editor = editor
        self.review = None
        toolbar = ttk.Frame(self); toolbar.pack(fill='x')
        for label, command in [('输入示例', self.example), ('打开文字 / JSON', self.open),
                               ('识别并预览', self.analyze), ('应用到编排', self.apply),
                               ('交给 Automata', self.handoff)]:
            button = ttk.Button(toolbar, text=label, command=command); button.pack(side='left', padx=3)
            if label == '应用到编排':
                self.apply_button = button; button.config(state='disabled')
        ttk.Label(self, text='可输入受控文字，或粘贴 Chaldea 分享URL / 编码 / JSON。分享应用将替换当前草稿，请先保存原配置。', wraplength=850).pack(anchor='w', pady=6)
        ttk.Button(self, text='Chaldea 计算 / 采用源卡序 / 补充条件',
                   command=lambda:editor.select_tab('Chaldea 计算与导入')).pack(anchor='w', pady=(0,5))
        panes = ttk.Panedwindow(self, orient='horizontal'); panes.pack(fill='both', expand=True)
        left = ttk.Frame(panes); right = ttk.Frame(panes); panes.add(left, weight=1); panes.add(right, weight=1)
        ttk.Label(left, text='剧本输入（只识别明确语句；不执行输入中的代码或命令）').pack(anchor='w')
        self.input = tk.Text(left, width=45, height=20, wrap='word', undo=True)
        self.input.pack(side='left', fill='both', expand=True)
        scroll = ttk.Scrollbar(left, command=self.input.yview); scroll.pack(side='right', fill='y'); self.input.config(yscrollcommand=scroll.set)
        ttk.Label(right, text='识别、待确认项与执行预览').pack(anchor='w')
        self.output = tk.Text(right, width=55, height=20, wrap='word', state='disabled')
        self.output.pack(side='left', fill='both', expand=True)
        scroll = ttk.Scrollbar(right, command=self.output.yview); scroll.pack(side='right', fill='y'); self.output.config(yscrollcommand=scroll.set)
        self.input.bind('<<Modified>>', self.modified)
        self.status = tk.StringVar(value='Chaldea 分享先导入为草稿；到“Chaldea 计算与导入”逐回合采用源卡序，补齐配卡、暴击、SL 与结果要求。图片暂不识别。')
        ttk.Label(self, textvariable=self.status, wraplength=850).pack(anchor='w', pady=6)

    def modified(self, event=None):
        if self.input.edit_modified():
            self.review = None; self.apply_button.config(state='disabled')
            self.input.edit_modified(False)

    def write(self, text):
        self.output.config(state='normal'); self.output.delete('1.0', 'end')
        self.output.insert('end', text); self.output.config(state='disabled')

    def example(self):
        self.input.delete('1.0', 'end'); self.input.insert('end', '// 以下仅是格式示例，请按真实打法修改\n'+EXAMPLE)
        self.modified(); self.status.set('已放入格式示例，尚未应用或交接。')

    def open(self):
        path = filedialog.askopenfilename(parent=self.winfo_toplevel(), filetypes=[('文字与剧本', '*.txt *.json'), ('所有文件', '*')])
        if path:
            try:
                text = Path(path).read_text(encoding='utf-8-sig')
                self.input.delete('1.0', 'end'); self.input.insert('end', text); self.modified()
            except (OSError, UnicodeError) as exc:
                self.editor.error(exc)

    def analyze(self):
        try:
            self.input.edit_modified(False)
            self.editor.commit()
            self.review = analyze(self.input.get('1.0', 'end-1c'), self.editor.visual.catalog, self.editor.plan,
                                  read_master_catalog(self.editor.root))
            preview = execution_preview(self.review['plan'], self.editor.visual.catalog) if self.review['plan'] else ''
            self.write(report_text(self.review)+'\n\n逐回合预览：\n'+preview)
            self.apply_button.config(state='normal' if self.review['can_apply'] else 'disabled')
            self.status.set('请核对右侧内容。未知字段可作为草稿保存，未识别内容须先修正。')
        except (ValueError, KeyError, TypeError) as exc:
            self.review = None; self.apply_button.config(state='disabled'); self.write(str(exc))

    def apply(self):
        try:
            if self.review is None:
                raise ValueError('请先识别当前文字')
            self.editor.commit()
            # Compare the actual text as well as the modified-event guard.
            if self.input.get('1.0', 'end-1c') != self.review['source']:
                raise ValueError('文字已改变，请重新识别')
            self.editor.plan = apply_review(self.review, self.editor.plan)
            self.editor.index = min(self.editor.index, len(self.editor.plan['turns'])-1)
            self.editor.title_var.set(self.editor.plan['title']); self.editor.refresh_turns()
            self.status.set('已应用到原可视化编排；Chaldea 分享可到“Chaldea 计算与导入”采用源卡序并补齐条件。')
            self.review = None; self.apply_button.config(state='disabled')
        except (ValueError, KeyError) as exc:
            self.editor.error(exc)

    def handoff(self):
        try:
            self.editor.commit()
            if self.review is not None or self.input.get('1.0', 'end-1c').strip():
                applied = self.editor.plan.get('script_input', {})
                import hashlib
                current = hashlib.sha256(self.input.get('1.0', 'end-1c').encode('utf-8')).hexdigest()
                if applied.get('source_sha256') != current:
                    raise ValueError('输入尚未应用，请先识别并应用，再交接当前剧本')
            request = build_request(self.editor.plan)
            path = write_request(request, self.editor.root / 'outbox')
            self.write('已生成 Automata 交接请求：\n'+str(path)+'\n\n'+
                       json.dumps(preflight(request, None, self.editor.index), ensure_ascii=False, indent=2)+
                       '\n\n'+contract_text(offline_review(request, self.editor.index))+
                       '\n\n通用战斗适配尚未验收，当前交接不会发送游戏动作。应用启停工具仍在技能操作台。')
            self.status.set('交接包含完整剧本快照及哈希；等待实时观测与执行适配验收。')
        except (ValueError, KeyError, OSError) as exc:
            self.editor.error(exc)
