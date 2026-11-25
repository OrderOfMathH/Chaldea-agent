"""Shared standalone/BBC UI for explicit, bounded app lifecycle operations."""
from pathlib import Path
import threading
import tkinter as tk
from tkinter import ttk
from mumu_lifecycle import MuMuLifecycle, LifecycleSession


def install(parent, root):
    old = getattr(parent, '_lifecycle_window', None)
    if old is not None and old.winfo_exists():
        old.lift(); return old
    win = tk.Toplevel(parent); parent._lifecycle_window = win
    win.title('FGO Automata · MuMu 连接与应用重启'); win.geometry('720x410')
    pathfile = Path(root) / 'runtime/BBchannel/MuMuInstallPath.txt'
    path = tk.StringVar(value=pathfile.read_text(encoding='utf-8').strip() if pathfile.exists() else '')
    instance = tk.StringVar(value='0')
    body = ttk.Frame(win, padding=16); body.pack(fill='both', expand=True)
    ttk.Label(body, text='MuMu 安装目录').pack(anchor='w')
    ttk.Entry(body, textvariable=path, width=80).pack(fill='x')
    ttk.Label(body, text='实例编号（固定该实例，主应用/Android 用户 0）').pack(anchor='w', pady=(8, 0))
    ttk.Entry(body, textvariable=instance, width=8).pack(anchor='w')
    ttk.Label(body, text='“应用重启”会关闭日服一次再打开，保存前后截图并重新连接。\n'
              '到达标题或加载页不等于恢复到同一回合；当前不自动继续技能或攻击。',
              wraplength=660).pack(anchor='w', pady=12)
    status = tk.StringVar(value='尚未连接。先读取状态可检查实例、包名和当前画面。')
    ttk.Label(body, textvariable=status, wraplength=660).pack(anchor='w', pady=12)
    buttons, holder = [], {'session': None, 'thread': None}
    def poll():
        session = holder['session']
        if holder['thread'].is_alive():
            win.after(150, poll); return
        for button in buttons: button.config(state='normal')
        result = session.result or {'outcome': 'failed', 'error': 'Worker ended without result'}
        status.set('%s\n%s\n日志及截图：%s' %
                   (result['outcome'], result.get('error', '战斗恢复仍需核对；不自动续打。'), session.directory))
    def start(mode):
        if holder['thread'] and holder['thread'].is_alive(): return
        try:
            adapter = MuMuLifecycle(path.get(), int(instance.get()))
            if not adapter.manager.is_file() or not adapter.adb.is_file():
                raise ValueError('所选目录缺少 nx_main/MuMuManager.exe 或 adb.exe')
            session = LifecycleSession(root, adapter, mode)
        except (ValueError, OSError) as exc:
            status.set(str(exc)); return
        holder['session'] = session
        holder['thread'] = threading.Thread(target=session.run, daemon=True)
        for button in buttons: button.config(state='disabled')
        status.set('处理中，每个命令有超时；可停止后续动作。\n' + str(session.directory))
        holder['thread'].start(); win.after(150, poll)
    bar = ttk.Frame(body); bar.pack(fill='x')
    for label, mode in [('读取状态与截图', 'inspect'), ('找到并打开日服', 'open'),
                        ('仅关闭一次并计时', 'close'), ('关闭并重启应用一次', 'restart')]:
        button = ttk.Button(bar, text=label, command=lambda m=mode: start(m))
        button.pack(side='left', padx=4); buttons.append(button)
    def stop():
        if holder['session']: holder['session'].cancel.set()
    ttk.Button(body, text='停止后续动作', command=stop).pack(anchor='w', pady=12)
    def close():
        stop()
        if holder['thread'] and holder['thread'].is_alive():
            status.set('等待当前有界命令结束；不会为了恢复界面重发动作。'); return
        parent._lifecycle_window = None; win.destroy()
    win.protocol('WM_DELETE_WINDOW', close)
    return win
