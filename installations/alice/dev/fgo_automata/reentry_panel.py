"""Existing editor's bounded reentry settings and no-device preview."""
from copy import deepcopy
import json
import tkinter as tk
from tkinter import ttk, filedialog

from quest_reentry import settings, contract


def parse_limit(value):
    return None if value.strip()=='不限' else int(value)


def display_limit(value):
    return '不限' if value is None else str(value)


class ReentryPanel(ttk.Frame):
    def __init__(self,parent,editor):
        super().__init__(parent,padding=12);self.editor=editor
        ttk.Label(self,text='缺卡撤退重进 · 保留起始助战条件',font=('',12,'bold')).pack(anchor='w')
        ttk.Label(self,text='先确认五卡与所有配卡组不满足，再逐步撤退、进入同一关卡。\n'
            '起始助战条件独立冻结；未识别/找不到不放宽，不使用同回合SL。',wraplength=670).pack(anchor='w',pady=8)
        self.enabled=tk.BooleanVar(value=False)
        ttk.Checkbutton(self,text='将重进策略加入剧本（设备执行仍待适配验收）',variable=self.enabled).pack(anchor='w')
        self.quest=tk.StringVar();self.limit=tk.StringVar();self.refreshes=tk.StringVar();self.timeout=tk.StringVar()
        for label,var in [('同一关卡标识 / 已确认名称',self.quest),('重进次数（1–100或填“不限”）',self.limit),
                ('助战刷新次数（0–20或填“不限”）',self.refreshes),('超时秒数（不限刷新时每次成功刷新重计）',self.timeout)]:
            line=ttk.Frame(self);line.pack(fill='x',pady=2)
            ttk.Label(line,text=label,width=39).pack(side='left')
            ttk.Entry(line,textvariable=var,width=28).pack(side='left')
        bar=ttk.Frame(self);bar.pack(fill='x',pady=8)
        for text,command in [('应用重进设置',self.apply),('读取当前剧本设置',self.reload),
                             ('预览起始助战快照',self.preview),('导出04重进测试配置',self.export)]:
            ttk.Button(bar,text=text,command=command).pack(side='left',padx=2)
        ttk.Label(self,text='助战条件在“可视化编排 → 助战条件”编辑。待确认不会变成不限。\n'
            '填写后先点击“应用重进设置”，再保存或导出。\n'
            '此页不会操作模拟器；04需单独验收菜单撤退、同关卡、助战筛选和新战斗。',wraplength=670).pack(anchor='w')
        self.output=tk.Text(self,height=12,wrap='word',state='disabled');self.output.pack(fill='both',expand=True,pady=8)
        self.reload()

    def show(self,value):
        self.output.config(state='normal');self.output.delete('1.0','end')
        self.output.insert('end',json.dumps(value,ensure_ascii=False,indent=2));self.output.config(state='disabled')

    def reload(self):
        value=settings(self.editor.plan);self.enabled.set(value['enabled']);self.quest.set(value['quest_identity'])
        self.limit.set(display_limit(value['max_reentries']));self.refreshes.set(display_limit(value['max_support_refreshes']))
        self.timeout.set(str(value['timeout_ms']//1000));self.preview()

    def apply(self):
        try:
            self.editor.commit()
            plan=deepcopy(self.editor.plan)
            plan['quest_reentry']=dict(enabled=self.enabled.get(),quest_identity=self.quest.get().strip(),region='JP',
                max_reentries=parse_limit(self.limit.get()),max_support_refreshes=parse_limit(self.refreshes.get()),timeout_ms=int(self.timeout.get())*1000)
            settings(plan);self.editor.plan=plan;self.preview()
            self.editor.status.set('重进设置已应用到当前剧本；请保存。尚未发送撤退、助战或进本动作。')
        except (ValueError,KeyError,TypeError) as exc:self.editor.error(exc)

    def preview(self):
        self.show(contract(self.editor.plan))

    def export(self):
        try:
            from execution_handoff import build_request,write_request
            self.editor.commit()
            config=settings(self.editor.plan)
            if (self.enabled.get()!=config['enabled'] or self.quest.get().strip()!=config['quest_identity'] or
                    parse_limit(self.limit.get())!=config['max_reentries'] or
                    parse_limit(self.refreshes.get())!=config['max_support_refreshes'] or
                    int(self.timeout.get())*1000!=config['timeout_ms']):
                raise ValueError('重进输入尚未应用，请先点击“应用重进设置”')
            path=filedialog.askdirectory(parent=self.winfo_toplevel(),title='选择保存04测试快照的目录')
            if not path:return
            request=build_request(self.editor.plan)
            saved=write_request(request,path)
            self.show(dict(saved=str(saved),quest_reentry=request['quest_reentry'],device_dispatch=False,
                note='仅配置与冻结快照。主动撤退、筛选助战和进本适配器仍待04验收。'))
        except (ValueError,KeyError,TypeError,OSError) as exc:self.editor.error(exc)
