"""Screenshot review dialog hosted by the existing editor; subprocess CV only."""
from copy import deepcopy
import json
import os
from pathlib import Path
import queue
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
from tkinter import ttk,filedialog,messagebox
from PIL import Image,ImageTk
from party_loadout import FIELDS,EXTRA_FIELDS,MODES
from support_policy import freeze_support
import support_bbc_bridge as bbc_bridge


def open_support_vision(workbench):
    e=workbench.editor;e.commit();win,frame=e.dialog('助战识图检查 · 不操作游戏')
    win.geometry('1050x760');win.minsize(850,650)
    path=tk.StringVar();status=tk.StringVar(value='载入完整日服16:9截图，按当前计划逐字段核对。候选不等于可自动借用。')
    bar=ttk.Frame(frame);bar.pack(fill='x')
    ttk.Entry(bar,textvariable=path).pack(side='left',fill='x',expand=True)
    def browse():
        selected=filedialog.askopenfilename(parent=win,filetypes=[('截图','*.png *.jpg *.jpeg')])
        if selected:path.set(selected)
    ttk.Button(bar,text='打开截图',command=browse).pack(side='left',padx=4)
    controls=ttk.Frame(frame);controls.pack(fill='x',pady=5)
    ttk.Label(frame,textvariable=status,wraplength=1000).pack(anchor='w')
    notebook=ttk.Notebook(frame);notebook.pack(fill='both',expand=True)
    imageframe=ttk.Frame(notebook);textframe=ttk.Frame(notebook)
    notebook.add(imageframe,text='截图与行范围');notebook.add(textframe,text='严格条件核对 / 失败原因')
    bbcframe=ttk.Frame(notebook);notebook.add(bbcframe,text='BBC原模块复核')
    bbcscroll=ttk.Scrollbar(bbcframe);bbcscroll.pack(side='right',fill='y')
    bbctext=tk.Text(bbcframe,wrap='word',font=('Microsoft YaHei UI',10),yscrollcommand=bbcscroll.set)
    bbctext.pack(fill='both',expand=True);bbcscroll.config(command=bbctext.yview)
    bbctext.insert('end','先检查截图，再点击「BBC原模块复核」。仅调用原BBC检查函数核对文件。')
    bbctext.config(state='disabled')
    picture=ttk.Label(imageframe);picture.pack(fill='both',expand=True)
    scrollbar=ttk.Scrollbar(textframe);scrollbar.pack(side='right',fill='y')
    details=tk.Text(textframe,wrap='word',font=('Microsoft YaHei UI',10),yscrollcommand=scrollbar.set)
    details.pack(fill='both',expand=True);scrollbar.config(command=details.yview)
    tagbox=ttk.LabelFrame(frame,text='自定义识别标签：仅确认一个字段，不会使整行自动合格');tagbox.pack(fill='x',pady=4)
    rowvar=tk.StringVar();fieldvar=tk.StringVar();valuevar=tk.StringVar()
    rowbox=ttk.Combobox(tagbox,textvariable=rowvar,state='readonly',width=12);rowbox.pack(side='left')
    fieldbox=ttk.Combobox(tagbox,textvariable=fieldvar,state='readonly',width=23);fieldbox.pack(side='left',padx=4)
    ttk.Entry(tagbox,textvariable=valuevar,width=20).pack(side='left')
    ttk.Label(tagbox,text='值：资料ID / 数字 / true / friend').pack(side='left',padx=3)
    state=dict(report=None,folder=None,image=None,busy=False,closed=False,timer=None,process=None,photo=None,bbc_job=None)
    jobs=queue.Queue();names=dict((k,l) for k,l,_ in FIELDS+EXTRA_FIELDS)
    def selection(*args):
        report=state['report']
        if not report or not rowvar.get():return
        row=report['support_rows'][int(rowvar.get().split()[0])-1]
        fields={names.get(k,k):k for k in row['regions']}
        fieldbox.config(values=list(fields));state['fields']=fields
        if fieldvar.get() not in fields:fieldvar.set(next(iter(fields),''))
        key=fields.get(fieldvar.get());value=row['values'].get(key)
        valuevar.set(json.dumps(value,ensure_ascii=False) if value is not None else '')
    rowvar.trace_add('write',selection);fieldvar.trace_add('write',selection)
    def render(report,folder):
        state['report']=report;state['folder']=folder
        bbctext.config(state='normal');bbctext.delete('1.0','end')
        bbctext.insert('end','这张截图尚未交由BBC原模块复核。');bbctext.config(state='disabled')
        out=folder/'overlay.png'
        if out.exists():
            with Image.open(out) as im:
                im.thumbnail((980,520));state['photo']=ImageTk.PhotoImage(im.copy(),master=win)
            picture.config(image=state['photo'])
        text=['严格要求与截图观测分开；只有全部条件有证据才可能符合。',
              '当前输出：本地识图候选；可选性/现场适配未验收，禁止直接点击。',report.get('reason','')]
        for i,(row,result) in enumerate(zip(report['support_rows'],report['evaluations']),1):
            label={'match':'要求符合（候选）','mismatch':'不符合','unknown':'待确认'}[result['status']]
            layout={'grand':'冠位','ordinary_candidate':'普通布局候选'}.get(row['layout'],'布局待确认')
            panel={'owned':'主动技能','append':'追加技能'}.get(row.get('skill_panel'),'面板待确认')
            text.append('\n第%d条：%s · %s · %s'%(i,label,layout,panel))
            text.extend(result.get('reasons',[]))
            def display_value(key,value):
                if value is None:return '未知'
                if type(value) is bool:return '是' if value else '否'
                if key=='relation':return {'friend':'好友','follow':'关注','non_friend':'非好友'}.get(value,str(value))
                catalog=workbench.catalog if key=='servant_id' else workbench.equips if key in ('craft_essence_id','ce_slot2_id','ce_slot3_id') else {}
                return catalog[value]['name'] if type(value) is int and value in catalog else str(value)
            for key,rule in (state['plan'].get('support_conditions') or {}).items():
                actual=row['values'].get(key);diagnostic=row['diagnostics'].get(key,{})
                mode=next(k for k,v in MODES.items() if v==rule['mode'])
                expected=mode+(' '+display_value(key,rule.get('value')) if rule['mode'] in ('eq','min') else '')
                verdict=('不参与匹配' if rule['mode']=='any' else '不符合' if key in result.get('mismatched_fields',[]) else
                         '待确认' if rule['mode']=='unknown' or actual is None or key in result.get('unknown_fields',[]) else '符合（候选）')
                text.append('%s：%s；识别 %s → %s'%(names.get(key,key),expected,display_value(key,actual),verdict))
                if diagnostic.get('reason') and rule['mode']!='any':text.append('  '+diagnostic['reason'])
            text.append('不符：%s；待确认：%s'%('、'.join(names.get(k,k) for k in result.get('mismatched_fields',[])) or '无',
                '、'.join(names.get(k,k) for k in result.get('unknown_fields',[])) or '无'))
        details.config(state='normal');details.delete('1.0','end');details.insert('end','\n'.join(text));details.config(state='disabled')
        rowbox.config(values=['%d 条目'%(i+1) for i in range(len(report['support_rows']))])
        rowvar.set('1 条目' if report['support_rows'] else '')
        changed=freeze_support(e.plan)['sha256']!=report['policy_sha256']
        status.set(('当前计划条件已改变，请重新检查。' if changed else '检查完成。')+' %d条完整候选；详见核对页。'%len(report['support_rows']))
    def launch(label=False,prepare=False):
        if state['busy']:return
        try:
            e.commit()
            if not Path(path.get()).is_file():raise ValueError('先选择截图')
            folder=Path(tempfile.mkdtemp(prefix='fgo-support-review-'))
            plan=deepcopy(e.plan);(folder/'plan.json').write_text(json.dumps(plan,ensure_ascii=False),encoding='utf-8')
            runtime=e.root/'.venv-vision/Scripts/python.exe'
            args=[str(runtime if runtime.is_file() else Path(sys.executable)),str(e.root/'support_vision.py'),
                  '--image',path.get(),'--plan',str(folder/'plan.json'),'--output',str(folder)]
            if label:
                if not state['report'] or not rowvar.get():raise ValueError('先检查截图并选择完整条目')
                key=state['fields'][fieldvar.get()];raw=valuevar.get().strip()
                if not raw:raise ValueError('请人工核对字段值后填写，不能保存未知标签')
                try:value=json.loads(raw)
                except ValueError:value=raw
                row=state['report']['support_rows'][int(rowvar.get().split()[0])-1]
                (folder/'reference.json').write_text(json.dumps(state['report'],ensure_ascii=False),encoding='utf-8')
                args+=['--label-report',str(folder/'reference.json'),'--label-row',row['row_id'],
                       '--label-field',key,'--label-value',json.dumps(value,ensure_ascii=False)]
            if prepare:args.append('--prepare')
        except (ValueError,KeyError,IndexError) as exc:messagebox.showerror('助战识图',str(exc),parent=win);return
        state.update(busy=True,plan=plan,image=path.get());status.set('后台检查中… 缺少字段不会从计划里自动补值。')
        def work():
            try:
                env=dict(os.environ,PYTHONIOENCODING='utf-8')
                process=subprocess.Popen(args,stdout=subprocess.PIPE,stderr=subprocess.PIPE,env=env,
                    creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0));state['process']=process
                stdout,stderr=process.communicate(timeout=90)
                if process.returncode:raise ValueError(stderr.decode('utf-8',errors='replace')[-1800:])
                report=json.loads((folder/'report.json').read_text(encoding='utf-8'));jobs.put((report,folder,None))
            except Exception as exc:
                process=state.get('process')
                if process and process.poll() is None:process.kill();process.communicate()
                jobs.put((None,folder,str(exc)))
        threading.Thread(target=work,daemon=True).start()
    def bbc_review():
        if state['busy']:return
        try:
            e.commit()
            if not state['report']:raise ValueError('请先按当前要求检查截图')
            if not bbc_bridge.ready(e.root):
                raise ValueError('先启动 dev/fgo_automata/launch_support_bbc.cmd，\n在隔离BBC中选择 文件 → 运行测试代码 → load_support_bbc.txt。\n保持「BBC 原助战识别 · 本地截图」窗口打开后重试。')
            job,request=bbc_bridge.make_request(e.root,path.get(),state['report'],e.plan)
            state.update(bbc_job=job,bbc_request=request,bbc_started=time.monotonic(),busy=True)
            status.set('BBC原模块正在后台核对同一张截图…');notebook.select(bbcframe)
        except (OSError,ValueError) as exc:messagebox.showerror('BBC原模块复核',str(exc),parent=win)
    def poll():
        job=state['bbc_job']
        if job is not None:
            try:
                if (job/'response.json').exists():
                    raw=json.loads((job/'response.json').read_text(encoding='utf-8'))
                    result=bbc_bridge.review(raw,state['bbc_request'],e.plan)
                    (job/'review.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
                    state['report']['bbc_review']=result;state['report']['bbc_raw']=raw
                    bbctext.config(state='normal');bbctext.delete('1.0','end')
                    bbctext.insert('end',bbc_bridge.format_review(result));bbctext.config(state='disabled')
                    state.update(bbc_job=None,busy=False);status.set('BBC原模块复核完成；证据可随报告导出。未进行游戏选择。')
                elif time.monotonic()-state['bbc_started']>90:raise ValueError('BBC核对超时，请检查接口窗口后重试')
            except (OSError,ValueError,KeyError,TypeError) as exc:
                (job/'cancelled').touch();state.update(bbc_job=None,busy=False)
                status.set('BBC核对失败：'+str(exc))
        try:
            report,folder,error=jobs.get_nowait();state['busy']=False;state['process']=None
            if error:status.set('检查失败：'+error)
            else:render(report,folder)
        except queue.Empty:pass
        if not state['closed']:state['timer']=win.after(100,poll)
    def export():
        if not state['report']:return
        target=filedialog.asksaveasfilename(parent=win,defaultextension='.json',filetypes=[('识图证据','*.json')])
        if target:Path(target).write_text(json.dumps(state['report'],ensure_ascii=False,indent=2),encoding='utf-8')
    ttk.Button(controls,text='按当前要求检查截图',command=launch).pack(side='left')
    ttk.Button(controls,text='准备所选礼装素材并检查',command=lambda:launch(prepare=True)).pack(side='left',padx=4)
    ttk.Button(controls,text='BBC原模块复核',command=bbc_review).pack(side='left',padx=4)
    ttk.Button(controls,text='导出识别证据',command=export).pack(side='right')
    ttk.Button(tagbox,text='确认字段并制作标签',command=lambda:launch(label=True)).pack(side='right')
    def close(event):
        if event.widget is win:
            state['closed']=True
            if state['timer']:win.after_cancel(state['timer'])
            process=state.get('process')
            if process and process.poll() is None:process.terminate()
            if state['bbc_job'] is not None:(state['bbc_job']/'cancelled').touch()
    win.bind('<Destroy>',close,add='+');poll()
    return dict(window=win,path=path,launch=launch,state=state)
