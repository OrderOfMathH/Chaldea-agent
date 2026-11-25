"""Loaded ONLY through BBC's existing custom-file exec entry point.

Reuses installed BBC classes; this is not BBC source or a replacement engine.
No Battle constructor/run, touch, skill, app start/stop, or recovery calls.
"""
import inspect
import json
from pathlib import Path
import sys
import threading
import tkinter as tk
from types import SimpleNamespace

from probe_core import ProbeSession


class BBCReadOnlyAdapter:
    def __init__(self, mumu_path, instance, package=None):
        self.mumu_path, self.instance, self.package = mumu_path, instance, package
        self.raw = None
        self.device = None
        self.closed = False
        self.details = {}

    def connect(self):
        from mumudevice import Mumudevice
        from device import FGOdevice

        class OwnedMuMu(Mumudevice):
            # BBC __del__ also calls disconnect. Ensure exactly one native disconnect.
            disconnected = False

            def disconnect(self):
                if not self.disconnected and getattr(self, 'handle', 0):
                    super(OwnedMuMu, self).disconnect()
                    self.disconnected = True

            def snapshot(self, savePath=None):
                # Original snapshot can reconnect AND relaunch an app on BufferError.
                # capture is the statically inspected single native read, no recovery.
                return self.capture()

        self.details = {'python': sys.version, 'instance': self.instance,
                        'package': self.package, 'mumu_path': self.mumu_path,
                        'Mumudevice_signature': str(inspect.signature(Mumudevice)),
                        'FGOdevice_signature': str(inspect.signature(FGOdevice))}
        self.raw = OwnedMuMu(mumuInstallPath=self.mumu_path, emulatorIndex=self.instance,
                             appIndex=0, pkg=self.package, ensure_get_ready=False,
                             use_manager=False)
        # Separate initialization so a get_ready failure still releases our handle.
        self.raw.get_ready()
        # bbPage=None selects the early-return snapshot path with no automatic recovery.
        # getOffset reads BOTH device resolutions, even for image matching.
        # Provide geometry and a no-op release, never a real input device.
        readonly_output = SimpleNamespace(resolution=self.raw.resolution, release=lambda: None)
        self.device = FGOdevice(snapshotDevice=self.raw, operateDevice=readonly_output, bbPage=None)
        self.device.taskName = 'testConnection'
        self.device.prepare()
        self.details.update(handle=self.raw.handle, display_id=self.raw.displayid,
                            dll=self.raw.dllPath,
                            resolution=[self.raw.width.value, self.raw.height.value])

    def capture(self):
        if self.closed or self.device is None:
            raise RuntimeError('Cannot capture a closed session')
        return self.device.updateScreen()

    def metadata(self):
        result = dict(self.details, closed=self.closed)
        if self.device is not None:
            result.update(running=self.device.running, prepared=self.device.prepared,
                          task_name=self.device.taskName,
                          screen_cleared=self.device.screen_ is None)
        if self.raw is not None:
            result['native_disconnected'] = self.raw.disconnected
        return result

    def close(self):
        if self.closed:
            return
        try:
            if self.device is not None:
                self.device.stop()
        finally:
            if self.raw is not None:
                self.raw.disconnect()
            self.closed = True


def encode_png(frame):
    import cv2
    if getattr(frame, 'ndim', 0) != 3 or frame.shape[2] != 3 or str(frame.dtype) != 'uint8':
        raise ValueError('Unexpected BBC screenshot format')
    if frame.shape[0] <= 0 or frame.shape[1] <= 0:
        raise ValueError('Empty screenshot')
    ok, encoded = cv2.imencode('.png', frame)
    if not ok:
        raise ValueError('PNG encoding failed')
    return encoded.tobytes(), {'type': type(frame).__name__, 'shape': list(frame.shape),
                               'dtype': str(frame.dtype), 'channels': 'BGR'}


def classify(frame, adapter, assets):
    from imageRecognition import Template, exist
    # Only a marker explicitly documented in materials/templates/modtemp.txt.
    template = Template(str(Path(assets) / 'JP' / 'attack.png'), threshold=0.8,
                        targetRect=(1650, 940, 1850, 1040))
    res = exist(template, frame, adapter.device)
    match = None if res is None else {'score': float(res[0]),
                                     'center': [float(v) for v in res[1]]}
    return {'state': 'battle_attack_marker' if res is not None else 'unknown',
            'marker': match, 'scope': 'JP attack marker only; no full screen classifier'}


def install(menu, ct, root):
    root = Path(root)
    if getattr(menu, '_automata_probe_window', None) is not None:
        menu._automata_probe_window.lift()
        return
    window = tk.Toplevel(menu.bb)
    menu._automata_probe_window = window
    window.title('FGO Automata - 只读连接探针')
    window.geometry('600x320')
    status = tk.StringVar(value='未连接。仅截图；不点击、不启动/关闭游戏。')
    package = tk.StringVar(value='')
    tk.Label(window, text='MuMu 实例 0 · 日服识别模板 · 独立 BBC 测试宿主').pack(pady=8)
    tk.Label(window, text='截图目标：空白=安卓主屏；日服= com.aniplex.fategrandorder').pack()
    tk.Entry(window, textvariable=package, width=58).pack(pady=5)
    tk.Label(window, textvariable=status, wraplength=570).pack(pady=8)
    holder = {'session': None, 'thread': None}

    def poll():
        session = holder['session']
        if session and session.state == 'stopped':
            status.set('%s；已保存 %s 帧\n%s' %
                       (session.result['outcome'], session.result['frames_saved'], session.directory))
            start_btn.config(state='normal')
            watch_btn.config(state='normal')
            return
        window.after(100, poll)

    def start(frames):
        if holder['thread'] and holder['thread'].is_alive():
            return
        pages = menu.bb.pages.values() if isinstance(menu.bb.pages, dict) else menu.bb.pages
        if any(getattr(getattr(p, 'device', None), 'available', False) for p in pages):
            status.set('请用独立且未连接设备的 BBC 宿主运行探针，避免与原任务共享设备。')
            return
        value = package.get().strip() or None
        if value not in (None, 'com.aniplex.fategrandorder'):
            status.set('当前只接受安卓主屏或日服包名。')
            return
        adapter = BBCReadOnlyAdapter((Path.cwd() / 'MuMuInstallPath.txt').read_text(encoding='utf-8').strip(),
                                    0, value)
        session = ProbeSession(root, lambda: adapter,
                               lambda frame: classify(frame, adapter, ct.BattlePath),
                               encode_png, frames=frames, interval=1.0,
                               deadline=90 if frames > 3 else 30)
        holder['session'] = session
        holder['thread'] = threading.Thread(target=session.run, name='automata-read-only', daemon=True)
        start_btn.config(state='disabled')
        watch_btn.config(state='disabled')
        status.set('读取中。停止按钮在当前截图返回后生效。\n' + str(session.directory))
        holder['thread'].start()
        window.after(100, poll)

    def stop():
        if holder['session']:
            holder['session'].request_stop()

    def close():
        stop()
        if holder['thread'] and holder['thread'].is_alive():
            status.set('等待当前截图返回并释放连接；结束后可关闭窗口。')
            return
        menu._automata_probe_window = None
        window.destroy()

    start_btn = tk.Button(window, text='连接并截图 3 次', command=lambda: start(3))
    start_btn.pack(pady=4)
    watch_btn = tk.Button(window, text='连续截图（最多 60 次）', command=lambda: start(60))
    watch_btn.pack(pady=4)
    tk.Button(window, text='停止读取', command=stop).pack(pady=4)
    window.protocol('WM_DELETE_WINDOW', close)
