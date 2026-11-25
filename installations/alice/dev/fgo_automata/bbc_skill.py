"""Narrow single-press experiment using BBC coordinates and MuMu transport.

Not Battle.useSkill: automatic confirmation, targeting and retries are excluded.
"""
import inspect
from pathlib import Path
import threading
import tkinter as tk

from bbc_probe import BBCReadOnlyAdapter, classify, encode_png
from skill_step import SkillStepSession


class BBCSingleSkillAdapter(BBCReadOnlyAdapter):
    def __init__(self, *args, **kwargs):
        super(BBCSingleSkillAdapter, self).__init__(*args, **kwargs)
        self.press_attempted = False

    def describe_skill(self, plan):
        from FGObattle import SKILL_POS
        if plan['front_slot'] != 1 or plan['skill'] != 1 or plan['target'] is not None:
            raise ValueError('This experiment supports only front slot 1 skill 1')
        if self.details['resolution'] != [2560, 1440] or not self.raw.isNewMuMu:
            raise RuntimeError('Only observed MuMu 12 2560x1440 geometry is accepted')
        # Use the shipped coordinate and transform, not guessed screenshot scaling.
        spec = SKILL_POS[0]
        if spec != {'pos': [70, 830, 150, 910], 'offset': 'skill'}:
            raise RuntimeError('BBC coordinate changed; inspect before enabling input')
        rect = spec['pos']
        center = [(rect[0] + rect[2]) / 2, (rect[1] + rect[3]) / 2]
        xy = self.device.xyTransform(center, offset=spec['offset'])
        if not (0 < xy[0] < 2560 and 0 < xy[1] < 1440):
            raise RuntimeError('Out-of-screen coordinate')
        return {'bbc_skill_number': 1, 'bbc_spec': spec, 'pixel': list(xy),
                'resolution': self.details['resolution'], 'display_id': self.raw.displayid,
                'package': self.package, 'instance': self.instance,
                'touch_signature': str(inspect.signature(self.raw.touch))}

    def same_skill_view(self, old, new, descriptor):
        import numpy as np
        if old.shape != new.shape:
            return False
        x, y = descriptor['pixel']
        # Includes skill button and lower party labels/NP; animated battlefield excluded.
        boxes = [(x-40, y-40, x+40, y+40), (25, 1320, 1900, 1435)]
        return all(float(np.mean(np.abs(old[t:b, l:r].astype('float32') -
                                        new[t:b, l:r].astype('float32')))) <= 10
                   for l, t, r, b in boxes)

    def press_skill_once(self, descriptor):
        if self.closed or self.press_attempted:
            raise RuntimeError('Closed or already used transport')
        self.press_attempted = True
        try:
            # Static evidence: MuMu.touch performs down, short sleep, up, no retry.
            self.raw.touch(descriptor['pixel'], duration=0.05)
        finally:
            # Ensure touch-up also when a native call raises; never repeat down.
            self.raw.release()


def install(menu, ct, root):
    if getattr(menu, '_automata_skill_window', None) is not None:
        menu._automata_skill_window.lift()
        return
    root = Path(root)
    win = tk.Toplevel(menu.bb)
    menu._automata_skill_window = win
    win.title('FGO Automata - 单技能测试')
    win.geometry('640x350')
    status = tk.StringVar(value='先预览：只截图并读取 BBC 技能坐标。')
    tk.Label(win, text='前排 1 号位 → 技能 1 → 只点击一次', font=('', 14)).pack(pady=12)
    tk.Label(win, text='执行后只观察 6 秒；不自动确认、选目标、攻击或重试。').pack()
    tk.Label(win, text='出现弹窗则保留现场。点击返回不等于技能生效。').pack()
    tk.Label(win, textvariable=status, wraplength=610).pack(pady=12)
    holder = {'session': None, 'thread': None, 'permit': None, 'attempted': False}

    def poll():
        session = holder['session']
        if session.state != 'stopped':
            win.after(100, poll)
            return
        holder['permit'] = session.preview
        holder['attempted'] = holder['attempted'] or session.result['dispatch_attempted']
        preview_btn.config(state='normal')
        execute_btn.config(state='normal' if session.preview and not holder['attempted'] else 'disabled')
        status.set(session.result['outcome'] + '\n' + str(session.directory))

    def start(execute=False):
        if holder['thread'] and holder['thread'].is_alive():
            return
        pages = menu.bb.pages.values() if isinstance(menu.bb.pages, dict) else menu.bb.pages
        if any(getattr(getattr(p, 'device', None), 'available', False) for p in pages):
            status.set('宿主已有设备连接，不能并行测试。')
            return
        if execute and (holder['permit'] is None or holder['attempted']):
            return
        path = (Path.cwd() / 'MuMuInstallPath.txt').read_text(encoding='utf-8').strip()
        session = SkillStepSession(root, lambda: BBCSingleSkillAdapter(path, 0, 'com.aniplex.fategrandorder'),
                                   lambda frame, adapter: classify(frame, adapter, ct.BattlePath),
                                   encode_png, holder['permit'] if execute else None)
        holder['permit'] = None
        holder['session'] = session
        holder['thread'] = threading.Thread(target=session.run, daemon=True)
        preview_btn.config(state='disabled')
        execute_btn.config(state='disabled')
        status.set(('单次执行' if execute else '只读预览') + '中…\n' + str(session.directory))
        holder['thread'].start()
        win.after(100, poll)

    def stop():
        if holder['session']:
            holder['session'].request_stop()

    def close():
        stop()
        if holder['thread'] and holder['thread'].is_alive():
            status.set('等待当前调用返回并关闭连接。')
            return
        menu._automata_skill_window = None
        win.destroy()

    preview_btn = tk.Button(win, text='1. 只读预览（有效 120 秒）', command=start)
    preview_btn.pack(pady=5)
    execute_btn = tk.Button(win, text='2. 开始测试：点击一次技能 1', command=lambda: start(True), state='disabled')
    execute_btn.pack(pady=5)
    tk.Button(win, text='停止（不撤销已经发出的点击）', command=stop).pack(pady=5)
    win.protocol('WM_DELETE_WINDOW', close)
