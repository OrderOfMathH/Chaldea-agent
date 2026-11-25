"""Unified diagnostics and real service preflight in the existing editor."""
from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess
import tkinter as tk
from tkinter import ttk, filedialog
import uuid
from editor_document import issues
from owner_selection import SCOPE_SCHEMA,RECOVERY_SCOPE_SCHEMA


class RulesPanel(ttk.Frame):
    def __init__(self,parent,editor):
        super(RulesPanel,self).__init__(parent,padding=12);self.editor=editor
        ttk.Label(self,text='每回合规则 · 原结果、SL与缺卡重进仍在对应页编辑').pack(anchor='w')
        self.values={}
        for key,label,choices in [('success','本回合成功后',['沿用原计划','下一回合','停止']),
                ('failure','确认失败后',['沿用原SL顺序','暂停核对']),
                ('unknown','结果未知',['暂停核对']),('hp_compare','HP条件（扩展草稿）',['不添加','不高于','不低于'])]:
            row=ttk.Frame(self);row.pack(fill='x',pady=5);ttk.Label(row,text=label,width=24).pack(side='left')
            var=tk.StringVar();self.values[key]=var
            ttk.Combobox(row,textvariable=var,values=choices,state='readonly',width=22).pack(side='left')
        self.hp=tk.StringVar();row=ttk.Frame(self);row.pack(fill='x',pady=5)
        ttk.Label(row,text='敌方目标 / HP数值',width=24).pack(side='left');self.target=tk.StringVar(value='enemy1')
        ttk.Combobox(row,textvariable=self.target,values=['enemy1','enemy2','enemy3'],state='readonly',width=9).pack(side='left')
        ttk.Entry(row,textvariable=self.hp,width=14).pack(side='left',padx=5)
        ttk.Label(self,text='HP与逐回合分支可保存为明确的扩展草稿；当前执行器尚未消费，预检会阻塞。\n未知一律暂停；不从空白结果推断成功或失败。',wraplength=680).pack(anchor='w',pady=8)
        ttk.Button(self,text='应用本回合规则',command=self.apply).pack(anchor='w')
        ttk.Separator(self).pack(fill='x',pady=15)
        self.scope=tk.StringVar();ttk.Label(self,textvariable=self.scope,wraplength=700).pack(anchor='w')
        ttk.Button(self,text='解除旧执行范围以编辑回合（草稿）',command=self.clear_scope).pack(anchor='w',pady=8)
        ttk.Label(self,text='开始前在“检查与开始”明确选择已保存版本及范围。\n回合重排保留Wave与身份；位置引用无法可靠映射时阻止操作。',wraplength=700).pack(anchor='w')

    def reload(self):
        turn=self.editor.plan['turns'][self.editor.index];r=turn.get('editor_rules',{})
        for key,default in [('success','沿用原计划'),('failure','沿用原SL顺序'),('unknown','暂停核对'),('hp_compare','不添加')]:self.values[key].set(r.get(key,default))
        self.hp.set(r.get('hp_value',''));self.target.set(r.get('hp_target','enemy1'))
        self.scope.set('原计划执行范围：'+str(self.editor.plan.get('execution_scope') or '尚未绑定；可编辑任意回合'))

    def apply(self):
        e=self.editor
        try:
            e.commit();r={k:v.get() for k,v in self.values.items()}
            if r['hp_compare']!='不添加':
                value=int(self.hp.get())
                if value<0:raise ValueError('HP数值不能小于0')
                r.update(hp_value=str(value),hp_target=self.target.get())
            candidate=deepcopy(e.plan)
            if r==dict(success='沿用原计划',failure='沿用原SL顺序',unknown='暂停核对',hp_compare='不添加'):
                candidate['turns'][e.index].pop('editor_rules',None)
            else:candidate['turns'][e.index]['editor_rules']=r
            e.plan=candidate;e.show_turn();e.status.set('规则已保存到草稿；扩展语义未接执行时会在检查中列出。')
        except (ValueError,KeyError) as exc:e.error(exc)

    def clear_scope(self):
        e=self.editor;e.commit();e.plan.pop('execution_scope',None);e.show_turn()
        e.status.set('已解除当前草稿范围；可撤销。原文件尚未改动。')


class RunPanel(ttk.Frame):
    def __init__(self,parent,editor):
        super(RunPanel,self).__init__(parent,padding=10);self.editor=editor;self.process=None;self.folder=None;self.report=None
        self.first=tk.StringVar(value='1');self.last=tk.StringVar(value='1')
        self.mode=tk.StringVar(value='生产预检');self.budget=None;self.last_task=None
        self.launch_scope=None;self.new_run=tk.BooleanVar(value=False)
        task_root=Path(os.environ.get('CHALDEA_TASK_ROOT') or editor.root.parent/'codex_bridge/runs/tasks')
        self.receipt_file=task_root/'ui-last-task.json'
        bar=ttk.Frame(self);bar.pack(fill='x')
        ttk.Label(bar,text='已保存版本 · 执行范围 T').pack(side='left');ttk.Entry(bar,textvariable=self.first,width=4).pack(side='left')
        ttk.Label(bar,text='至 T').pack(side='left');ttk.Entry(bar,textvariable=self.last,width=4).pack(side='left')
        for label,command in [('检查字段',self.inspect),('开始前预检',self.preflight),('开始',lambda:self.preflight('request_start')),('STOP',self.stop)]:
            ttk.Button(bar,text=label,command=command).pack(side='left',padx=3)
        self.pause_button=ttk.Button(bar,text='暂停',command=lambda:self.task_control('pause'),state='disabled');self.pause_button.pack(side='left',padx=3)
        ttk.Button(bar,text='任务状态',command=lambda:self.task_control('status')).pack(side='left',padx=3)
        ttk.Button(bar,text='恢复核对',command=lambda:self.task_control('reconcile')).pack(side='left',padx=3)
        choices=ttk.Frame(self);choices.pack(fill='x',pady=4)
        ttk.Combobox(choices,textvariable=self.mode,values=['生产预检','审阅任务','受监督试验'],state='readonly',width=15).pack(side='left')
        for label,command in [('载入试验预算JSON',self.load_budget),('重读持久任务',self.restore_task),('复制诊断',self.copy_diagnostics),('显示保存摘要',self.show_plan)]:
            ttk.Button(choices,text=label,command=command).pack(side='left',padx=3)
        owner_bar=ttk.Frame(self);owner_bar.pack(fill='x')
        ttk.Button(owner_bar,text='载入当次01连接范围',command=self.load_launch_scope).pack(side='left')
        ttk.Button(owner_bar,text='接入当前01任务',command=lambda:self.task_control('launch-owner')).pack(side='left',padx=3)
        ttk.Checkbutton(owner_bar,text='显式新run（保留旧STOP与总预算）',variable=self.new_run).pack(side='left')
        self.summary=tk.StringVar(value='先保存并预检。开始创建持久请求；生产阻塞时不启动执行或模型。')
        ttk.Label(self,textvariable=self.summary,wraplength=830).pack(anchor='w',pady=8)
        self.support_summary=tk.StringVar(value='原保存计划严格助战保持；运行态临时覆盖须读取有效任务/声明/期限。')
        ttk.Label(self,textvariable=self.support_summary,wraplength=1080,foreground='#775000').pack(anchor='w',pady=3)
        self.table=ttk.Treeview(self,columns=('layer','location','reason'),show='headings',height=8)
        for col,label,width in [('layer','层级',90),('location','位置',90),('reason','问题 / 双击定位',600)]:
            self.table.heading(col,text=label);self.table.column(col,width=width,stretch=col=='reason')
        self.table.pack(fill='x');self.table.bind('<Double-1>',self.locate)
        self.output=tk.Text(self,height=12,wrap='word',state='disabled');self.output.pack(fill='both',expand=True,pady=6)
        output_scroll=ttk.Scrollbar(self,command=self.output.yview);output_scroll.pack(side='right',fill='y')
        self.output.config(yscrollcommand=output_scroll.set)
        self.bind('<Destroy>',self.destroyed,add='+')
        self.restore_after=self.after(250,self.restore_task)
        self.heartbeat_after=self.after(1000,self.heartbeat)

    def heartbeat(self):
        if self.process is None and self.report and self.report.get('task_id'):self.task_control('status')
        self.heartbeat_after=self.after(1000,self.heartbeat)

    def load_launch_scope(self):
        path=filedialog.askopenfilename(parent=self.winfo_toplevel(),title='当次明确连接/观察范围（不是游戏输入授权）',filetypes=[('JSON','*.json')])
        if path:
            try:
                value=json.loads(Path(path).read_text(encoding='utf-8-sig'))
                if not isinstance(value,dict) or value.get('schema') not in (SCOPE_SCHEMA,RECOVERY_SCOPE_SCHEMA):raise ValueError('launch_scope_schema')
            except (ValueError,OSError) as exc:self.editor.error(exc);return
            self.launch_scope=str(Path(path).resolve());self.summary.set('已载入当次范围；开始/接入仍由原01核验，不自动连接。')

    def load_budget(self):
        path=filedialog.askopenfilename(parent=self.winfo_toplevel(),title='选择当次明确采用的试验预算（不授权游戏动作）',filetypes=[('JSON','*.json')])
        if path:
            try:self.budget=json.loads(Path(path).read_text(encoding='utf-8-sig'))
            except (ValueError,OSError) as exc:self.editor.error(exc);return
            self.summary.set('已选择试验限额；原不限政策不变，仍须01当次现场授权。')
            self.text(json.dumps(self.budget,ensure_ascii=False,indent=2))

    def show_plan(self):
        from editor_task_view import plan_summary
        self.text(plan_summary(self.editor.plan))

    def present_task(self,data):
        from editor_task_view import read_task_store,temporary_support_view,task_text,state_label,diagnostic_view,entry_receipt_view,budget_summary
        store=read_task_store(self.report['task_root'],data)
        now=None
        try:
            import importlib.util
            if not hasattr(self,'view_clock'):
                spec=importlib.util.spec_from_file_location('ui05_host_clock',self.editor.root.parent/'codex_bridge/clock_contract.py')
                self.view_clock=importlib.util.module_from_spec(spec);spec.loader.exec_module(self.view_clock)
            now=self.view_clock.read_clock()
        except (OSError,ValueError,ImportError):pass
        policy=temporary_support_view(data,store,now)
        suffix=''
        if policy.get('expires_ms') is not None:
            suffix=' 有效截止host-ms=%s，剩余=%sms（同host/boot/domain）。'%(policy['expires_ms'],policy.get('remaining_ms'))
        self.support_summary.set(policy['message']+suffix)
        navigation=entry_receipt_view(data,store)
        self.text(task_text(data,store,now));self.summary.set(state_label(data)+' · '+navigation['message']+' '+budget_summary(data))
        self.rows=[];self.table.delete(*self.table.get_children())
        for b in data.get('blockers') or []:
            if isinstance(b,str):b=dict(code=b,message=b,owner='原服务')
            b=diagnostic_view(b,policy)
            n=len(self.rows);self.rows.append(dict(index=None,tab='检查与开始',message=b.get('message','')))
            self.table.insert('','end',iid=str(n),values=(b.get('display_layer','当前服务阻塞'),b.get('path',b.get('owner','')),b.get('code','')+'：'+b.get('message','')))
        # Frozen-plan diagnostics remain visible as provenance, never mistaken
        # for this task's current relaxed support admission.
        if self.report.get('task_id')==data.get('task_id'):
            for item in self.report.get('diagnostics') or []:
                d=diagnostic_view(item,policy);path=d.get('path','');n=len(self.rows)
                self.rows.append(dict(index=None,tab='可视化编排' if path.startswith(('party','support_conditions')) else '检查与开始',message=d.get('message','')))
                self.table.insert('','end',iid=str(n),values=(d.get('display_layer','原计划审阅'),path,d.get('code','')+'：'+d.get('message','')))

    def copy_diagnostics(self):
        self.clipboard_clear();self.clipboard_append(self.summary.get()+'\n'+self.output.get('1.0','end'))

    def restore_task(self):
        if self.process is not None:return
        try:
            if self.receipt_file.exists():
                value=json.loads(self.receipt_file.read_text(encoding='utf-8'))
                self.folder=Path(value['folder']);self.report=json.loads((self.folder/'preflight.json').read_text(encoding='utf-8'))
                self.pause_button.config(state='normal');self.task_control('status')
        except (ValueError,OSError,KeyError) as exc:self.summary.set('持久任务读取失败，保持暂停，不自动开始：'+str(exc))

    def text(self,value):
        self.output.config(state='normal');self.output.delete('1.0','end');self.output.insert('end',value);self.output.config(state='disabled')

    def reset_document(self):
        if self.process is not None:self.process.terminate();self.process=None
        self.report=None;self.folder=None;self.rows=[];self.table.delete(*self.table.get_children());self.text('')
        self.support_summary.set('尚未读取有效任务；不恢复临时助战覆盖。')
        self.pause_button.config(state='disabled')
        self.summary.set('本页未绑定任务。已有请求仍保存在06任务目录，不会因切换草稿自动运行或清除。')

    def inspect(self):
        try:
            self.editor.commit();self.rows=issues(self.editor.plan);self.table.delete(*self.table.get_children())
            for n,item in enumerate(self.rows):self.table.insert('','end',iid=str(n),values=(item['layer'],'T%d'%(item['index']+1) if item['index'] is not None else '计划',item['message']))
            self.summary.set('结构可保存 · %d项配置/执行/现场提示；实时现场与模型连接单独预检。'%len(self.rows))
        except (ValueError,KeyError) as exc:self.editor.error(exc)

    def locate(self,event=None):
        selected=self.table.selection()
        if not selected:return
        item=self.rows[int(selected[0])];e=self.editor
        if item['index'] is not None:e.commit();e.index=item['index'];e.refresh_turns()
        e.select_tab(item['tab'])

    def preflight(self,intent='preflight'):
        if self.process is not None:return
        e=self.editor
        try:
            e.commit()
            if not e.path or e.saved!=json.dumps(e.plan,sort_keys=True,ensure_ascii=False):
                raise ValueError('先保存当前编辑版本，再开始前预检；不会自动使用磁盘上的旧版本。')
            from turn_plan import load_plan
            if load_plan(e.path)!=e.plan:raise ValueError('磁盘文件与当前版本不一致，请重新另存或载入。')
            first,last=int(self.first.get()),int(self.last.get())
            if not 1<=first<=last<=len(e.plan['turns']):raise ValueError('范围超出当前剧本')
            scope=e.plan.get('execution_scope')
            if scope and (first!=scope['first_turn'] or last!=scope['last_turn']):raise ValueError('所选范围与原计划execution_scope不符，请在规则页明确修改。')
            runtime=e.root.parent/'codex_bridge/.venv/Scripts/python.exe'
            if not runtime.exists():raise ValueError('06服务运行环境缺失：'+str(runtime))
            self.folder=e.root/'editor_reviews'/uuid.uuid4().hex;self.folder.mkdir(parents=True)
            if intent=='request_start':
                intent={'生产预检':'request_start','审阅任务':'review_task','受监督试验':'trial'}[self.mode.get()]
            if intent=='trial' and self.budget is None:raise ValueError('检查与开始.budget：缺当次明确试验限额；未采用的建议不能自动生效。')
            raw=Path(e.path).read_bytes()
            if json.loads(raw.decode('utf-8-sig'))!=e.plan:raise ValueError('保存版本在预检前发生变化，请重新载入。')
            snapshot=self.folder/'saved-snapshot.json';snapshot.write_bytes(raw)
            (self.folder/'source.json').write_text(json.dumps(dict(saved_path=str(Path(e.path).resolve())),ensure_ascii=False),encoding='utf-8')
            args=[str(runtime),str(e.root/'editor_service.py'),'--saved',str(snapshot),
                '--first',str(first),'--last',str(last),'--directory',str(self.folder),'--intent',intent]
            if intent=='trial':
                budget_path=self.folder/'explicit-budget.json';budget_path.write_text(json.dumps(self.budget),encoding='utf-8')
                args+=['--budget',str(budget_path)]
                if self.launch_scope:args+=['--launch-scope',self.launch_scope]
                if self.new_run.get():
                    if not self.last_task:raise ValueError('先读取上一个终态任务，才能显式新run。')
                    args+=['--run-generation',str(self.last_task.get('run_generation',0)+1),'--previous-task-id',self.last_task['task_id']]
            self.process=subprocess.Popen(args,
                stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            self.summary.set('正在调用01通用计划预检与06持久任务服务…');self.after(100,self.poll)
        except (ValueError,KeyError,OSError) as exc:e.error(exc)

    def poll(self):
        if self.process is None:return
        if self.process.poll() is None:self.after(100,self.poll);return
        _,stderr=self.process.communicate();self.process=None
        try:
            self.report=json.loads((self.folder/'preflight.json').read_text(encoding='utf-8'))
            if self.report.get('status')=='service_error':raise ValueError(self.report['error'])
            report=self.report;self.rows=[];self.table.delete(*self.table.get_children())
            for n,b in enumerate(report['blockers']):
                self.rows.append(dict(index=None,tab='检查与开始',message=b['message']))
                self.table.insert('','end',iid=str(n),values=('开始阻塞',b['owner'],b['code']+'：'+b['message']))
            for d in report.get('diagnostics',[]):
                n=len(self.rows);path=d.get('path','')
                tab='阵容身份' if path.startswith('party') else ('规则与范围' if 'scope' in path else '检查与开始')
                if tab=='阵容身份':tab='可视化编排'
                self.rows.append(dict(index=None,tab=tab,message=d.get('message',d.get('code',''))))
                self.table.insert('','end',iid=str(n),values=(d.get('layer'),path,d.get('code','')+'：'+d.get('message','')))
            binding=report['binding']
            self.summary.set('开始受阻 · 已绑定保存版本 %s / r%s · T%d–T%d · 尚未创建执行任务'%(binding['plan_id'],binding['revision'],binding['first_turn'],binding['last_turn']))
            if report.get('task_id'):
                self.new_run.set(False)
                from editor_task_view import state_label
                self.summary.set(state_label(report.get('task') or report)+' · 持久任务 '+report['task_id'])
                self.pause_button.config(state='normal')
                self.receipt_file.parent.mkdir(parents=True,exist_ok=True)
                self.receipt_file.write_text(json.dumps(dict(folder=str(self.folder.resolve()))),encoding='utf-8')
            self.text('绑定文件：%s\n计划摘要：%s\n实际调用：%s\n\n%s\n\n完整证据：%s\n编辑将形成下一保存版本，不会改变本次预检快照。'%(
                binding['saved_path'],binding['plan_sha256'],' → '.join(report['actual_calls']),
                '\n'.join('%s [%s]：%s'%(b['code'],b['owner'],b['message']) for b in report['blockers']),self.folder/'preflight.json'))
            if report.get('task_id'):self.task_control('status')
        except (ValueError,OSError,KeyError) as exc:
            self.summary.set('实际服务调用失败，未开始：'+str(exc));self.text(stderr.decode('utf-8',errors='replace')[-1800:])

    def stop(self):
        if self.folder is None:self.summary.set('尚未绑定本编辑器的服务会话；没有可停止的任务。');return
        # Original independent STOP does not wait for SQLite/model or call a device.
        import importlib.util
        spec=importlib.util.spec_from_file_location('editor_bridge_stop',self.editor.root.parent/'codex_bridge/stop.py')
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        report=self.report
        if report is None and (self.folder/'preflight.json').exists():
            report=json.loads((self.folder/'preflight.json').read_text(encoding='utf-8'))
        if not report or not report.get('task_id'):
            self.summary.set('尚无任务ID；等待开始预检返回后再对该请求STOP。');return
        # Resolve the fixed task directory without importing the modern service into the UI host.
        task_id=report['task_id']
        if len(task_id)!=32 or any(c not in '0123456789abcdef' for c in task_id):raise ValueError('invalid_task_id')
        result=module.signal_stop(Path(report['task_root'])/'tasks'/task_id)
        (self.folder/'stop-result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
        self.summary.set('独立STOP已锁存至任务 '+task_id+'；不表示已撤回在途动作或关闭游戏。')

    def task_control(self,command):
        if self.process is not None:return
        if not self.report or not self.report.get('task_id'):
            self.summary.set('尚无持久任务请求，请先保存并开始预检。');return
        e=self.editor;output=self.folder/'task-status.json'
        args=[str(e.root.parent/'codex_bridge/.venv/Scripts/python.exe'),
            str(e.root.parent/'codex_bridge/task_cli.py'),'--root',self.report['task_root'],'--output',str(output),
            command,'--task-id',self.report['task_id']]
        if command=='launch-owner':
            if not self.launch_scope:self.summary.set('缺当次01范围，未连接设备。');return
            args+=['--scope',self.launch_scope]
        self.process=subprocess.Popen(args,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,
            creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        self.after(100,lambda:self.poll_task(output))

    def poll_task(self,output):
        if self.process is None:return
        if self.process.poll() is None:self.after(100,lambda:self.poll_task(output));return
        _,stderr=self.process.communicate();self.process=None
        try:
            data=json.loads(output.read_text(encoding='utf-8'))
            if data.get('schema_version')!='automata-managed-task-1':
                self.text(json.dumps(data,ensure_ascii=False,indent=2));self.summary.set('服务回执：'+data.get('status','unknown'));return
            self.last_task=data
            self.present_task(data)
        except (ValueError,OSError,KeyError) as exc:self.summary.set('状态读取失败，先核对原任务，不重新开始：'+str(exc))

    def destroyed(self,event):
        if event.widget is self:
            try:self.after_cancel(self.restore_after)
            except tk.TclError:pass
            try:self.after_cancel(self.heartbeat_after)
            except tk.TclError:pass
        if event.widget is self and self.process is not None:self.process.terminate();self.process=None

    def pause_on_close(self):
        if self.report and self.report.get('task_id'):
            e=self.editor
            subprocess.Popen([str(e.root.parent/'codex_bridge/.venv/Scripts/python.exe'),
                str(e.root.parent/'codex_bridge/task_cli.py'),'--root',self.report['task_root'],
                'pause','--task-id',self.report['task_id']],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
