"""Local readonly monitor controls for the shared 04 test workflow."""
import datetime
import json
from pathlib import Path
import subprocess
import sys
import time
import tkinter as tk
from tkinter import ttk,messagebox,filedialog
import uuid

from PIL import Image,ImageTk

ROOT=Path(__file__).resolve().parent


class MonitorPanel(ttk.Frame):
    def __init__(self,master,root=ROOT):
        super().__init__(master,padding=10);self.pack(fill='both',expand=True)
        self.root=Path(root);self.process=None;self.directory=None;self.image=None
        self.stop_at=None;self.closing=False;self.timer=None
        ttk.Label(self,text='FGO 实时识图 · 只读监控',font=('',16)).pack(anchor='w')
        ttk.Label(self,text='小样本模型：Attack / 敌方血条区域 / 回合信息区域。Break、暴击和攻击结束尚未验证。',wraplength=920).pack(anchor='w',pady=5)
        options=ttk.Frame(self);options.pack(fill='x')
        self.instance=tk.StringVar(value='0');self.duration=tk.StringVar(value='60')
        ttk.Label(options,text='MuMu实例').pack(side='left');ttk.Entry(options,textvariable=self.instance,width=4).pack(side='left')
        ttk.Label(options,text='监控秒数（最多900）').pack(side='left',padx=5);ttk.Entry(options,textvariable=self.duration,width=6).pack(side='left')
        self.start_button=ttk.Button(options,text='开始只读监控',command=self.start);self.start_button.pack(side='left',padx=8)
        self.stop_button=ttk.Button(options,text='停止监控',command=self.stop,state='disabled');self.stop_button.pack(side='left')
        self.sample_button=ttk.Button(options,text='留存下一帧',command=self.snapshot,state='disabled');self.sample_button.pack(side='left',padx=5)
        self.break_preview=tk.BooleanVar(value=False)
        ttk.Checkbutton(self,text='Break字样预览（实验模板；需独立验证后才能参与SL）',variable=self.break_preview).pack(anchor='w',pady=4)
        card_options=ttk.Frame(self);card_options.pack(fill='x')
        self.cards_only=tk.BooleanVar(value=False)
        ttk.Checkbutton(card_options,text='五卡快速预览（日服；不加载YOLO，不自动选卡）',variable=self.cards_only).pack(side='left')
        self.card_bindings=tk.StringVar(value='')
        ttk.Button(card_options,text='选择当前前排候选文件',command=self.choose_card_bindings).pack(side='left',padx=5)
        ttk.Label(self,textvariable=self.card_bindings,wraplength=920).pack(anchor='w')
        self.status=tk.StringVar(value='未开始；启动后不会点击、释放技能或关闭游戏。')
        ttk.Label(self,textvariable=self.status,wraplength=940).pack(anchor='w',pady=5)
        self.stats=tk.StringVar(value='等待画面');ttk.Label(self,textvariable=self.stats,wraplength=940).pack(anchor='w')
        self.preview=ttk.Label(self,text='监控画面');self.preview.pack(fill='both',expand=True,pady=5)
        self.location=tk.StringVar(value='日志保存到本项目 runs/vision-*；停止后可在04测试模块核对。')
        ttk.Label(self,textvariable=self.location,wraplength=940).pack(anchor='w')
        self.master.protocol('WM_DELETE_WINDOW',self.close)
        self.poll()

    def choose_card_bindings(self):
        path=filedialog.askopenfilename(parent=self.master,title='选择已核对的当前前排候选（不自动继承旧阵容）',filetypes=[('JSON','*.json')])
        if path:self.card_bindings.set(path)

    def start(self):
        if self.process and self.process.poll() is None:return
        try:
            instance=int(self.instance.get());duration=int(self.duration.get())
            if instance<0 or not 1<=duration<=900:raise ValueError('实例须非负，时长为1–900秒')
            python=self.root/'.venv-vision/Scripts/python.exe'
            model=self.root/'vision_models/ui-seed-20261019/weights/best.pt'
            manifest=model.with_suffix('.manifest.json')
            required=(python,) if self.cards_only.get() else (python,model,manifest)
            if not all(p.is_file() for p in required):raise ValueError('本地视觉环境或模型缺失，请查看04测试说明')
            self.directory=self.root/'runs'/('vision-'+datetime.datetime.now().strftime('%Y%m%d-%H%M%S-')+uuid.uuid4().hex[:6])
            self.directory.mkdir(parents=True)
            args=[str(python),str(self.root/'live_monitor.py'),'--instance',str(instance),'--duration',str(duration),
                  '--weights',str(model),'--manifest',str(manifest),'--directory',str(self.directory)]
            if self.break_preview.get():args.append('--break-preview')
            if self.cards_only.get():
                args.append('--cards-only')
                if self.card_bindings.get():args.extend(['--card-bindings',self.card_bindings.get()])
            with (self.directory/'worker-output.txt').open('w',encoding='utf-8') as output:
                self.process=subprocess.Popen(args,cwd=str(self.root),stdout=output,stderr=subprocess.STDOUT,
                    creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            self.stop_at=None;self.start_button.config(state='disabled');self.stop_button.config(state='normal')
            self.stats.set('等待本次监控的第一张新截图');self.image=None;self.preview.config(image='',text='模型加载中')
            self.status.set(('正在加载五卡模板；' if self.cards_only.get() else '正在加载/预热模型；')+
                            '等待只读监控就绪后再开始04的游戏测试。')
            self.location.set(str(self.directory))
        except (ValueError,OSError) as exc:messagebox.showerror('监控未开始',str(exc),parent=self.master)

    def stop(self):
        if self.process and self.process.poll() is None and self.directory:
            (self.directory/'STOP').touch(exist_ok=True)
            if self.stop_at is None:self.stop_at=time.monotonic()
            self.status.set('停止请求已发出，等待当前截图/推理返回；游戏保持打开。')
            self.stop_button.config(state='disabled');self.sample_button.config(state='disabled')

    def snapshot(self):
        if self.directory and self.process and self.process.poll() is None:
            (self.directory/'snapshot.request').touch(exist_ok=True)
            self.status.set('已请求留存下一张处理帧；具体帧号与采集时间写入观测日志。')

    def cleanup_terminated_child_lock(self):
        # Only a confirmed exited child PID may own the lock removed here.
        path=self.root/'probe.lock';removed=False
        if self.process.poll() is not None and path.exists():
            try:
                lock=json.loads(path.read_text(encoding='utf-8'))
                if lock.get('pid')==self.process.pid:path.unlink();removed=True
            except (ValueError,OSError):pass
        return removed

    def poll(self):
        try:
            if self.process:
                running=self.process.poll() is None
                if running and self.stop_at is not None and time.monotonic()-self.stop_at>9:
                    self.process.terminate();self.process.wait(timeout=2)
                    removed=self.cleanup_terminated_child_lock()
                    (self.directory/'parent-stop.json').write_text(json.dumps(dict(pid=self.process.pid,
                        reason='observer_stop_timeout',observer_terminated=True,owned_lock_removed=removed,
                        game_actions=0),indent=2),encoding='utf-8')
                    self.status.set('监控进程未按时返回，已终止本次监控进程；游戏保持打开。');running=False
                if self.directory:
                    latest=self.directory/'latest.json';status=self.directory/'status.json'
                    latest_data=None
                    if latest.exists():
                        data=json.loads(latest.read_text(encoding='utf-8'));c=data['counts']
                        latest_data=data
                        age=time.monotonic()*1000-data['captured_ms']
                        expired=data['expired'] or age>500
                        self.stats.set('帧 %s | 端到端 %.0fms | 当前帧龄 %.0fms%s | 已处理 %s / 队列丢帧 %s | Break/暴击/SL：未验证'%
                            (data['frame_id'],data['end_to_end_ms'],age,'（已过期）' if expired else '',c['processed'],c['queue_dropped']))
                        if data.get('storage_capped'):
                            self.stats.set(self.stats.get()+' | PNG采样已到上限')
                            self.sample_button.config(state='disabled')
                        if data.get('card_candidates'):
                            cards=data['card_candidates'].get('cards',[])
                            text='  '.join('%s:%s/%s'%(c['slot'],c['color'] or '?',c['owner'] or '?') for c in cards)
                            self.stats.set(self.stats.get()+' | 五卡候选：'+(text if not expired else '已过期')+
                                ' | 识别 %.0fms'%data['inference_ms'])
                        picture=self.directory/'preview.jpg'
                        if picture.exists():
                            with Image.open(picture) as im:render=im.copy()
                            render.thumbnail((930,470));self.image=ImageTk.PhotoImage(render,master=self)
                            self.preview.config(image=self.image,text='')
                    if running and self.stop_at is None and status.exists():
                        phase=json.loads(status.read_text(encoding='utf-8'))['phase']
                        if phase=='ready_readonly':
                            self.status.set('只读监控中。检测框仅为候选；不会依据框执行SL或游戏动作。')
                            self.sample_button.config(state='disabled' if latest_data and latest_data.get('storage_capped') else 'normal')
                    if not running:
                        result=self.directory/'result.json'
                        if result.exists():
                            data=json.loads(result.read_text(encoding='utf-8'))
                            self.status.set('监控结束：%s；%s'%(data['outcome'],data.get('error') or '游戏保持打开。'))
                        elif not (self.directory/'parent-stop.json').exists():
                            self.status.set('监控进程已退出，请检查 worker-output.txt。')
                        self.start_button.config(state='normal');self.stop_button.config(state='disabled');self.sample_button.config(state='disabled')
                        if self.closing:self.master.destroy();return
        except (OSError,ValueError,KeyError,tk.TclError):pass
        self.timer=self.after(200,self.poll)

    def close(self):
        if self.process and self.process.poll() is None:
            self.closing=True;self.stop()
        else:
            if self.timer:self.after_cancel(self.timer)
            self.master.destroy()


if __name__=='__main__':
    root=tk.Tk();root.title('FGO Automata · 只读实时识图');root.geometry('1000x720');MonitorPanel(root);root.mainloop()
