"""Run the installed BBC's unmodified checks on files, inside its Python 3.6.

No Battle/device constructor, capture, click, refresh or controller is exposed.
The row geometry is experimental; these results never authorize selection.
"""
import hashlib
import json
import math
from pathlib import Path
import sys
import threading
import time
import traceback
from types import SimpleNamespace, FunctionType

EXE_SHA256 = '28d5834a90a47a5d884af46204df241195d8d43485f5175e0f6d31a7169076bf'
SCHEMA = 'bbc-support-file-1'


class FrozenGeometry:
    def __init__(self):
        self.sOffset = dict(scale=2/3, dx=0, dy=0, assistHead=(0, 0))
        self.blocked = []

    def rectTransform(self, *args, **kwargs):
        from device import FGOdevice
        return FGOdevice.rectTransform(self, *args, **kwargs)

    def __getattr__(self, name):
        self.blocked.append(name)
        raise RuntimeError('Frozen screenshot has no device capability: '+name)


def serial(value):
    if type(value) is float and not math.isfinite(value):
        return None
    if value is None or type(value) in (str, bool, int, float):
        return value
    if isinstance(value, (tuple, list)):
        return [serial(v) for v in value]
    if isinstance(value, dict):
        return {str(k): serial(v) for k, v in value.items()}
    if getattr(value, 'ndim', 0) > 0:
        return {'array_shape': list(value.shape)}
    if hasattr(value, 'item'):
        return serial(value.item())
    return str(value)


def invoke(method, context, *args):
    """Keep original code/closure; capture selected return locals in this thread.

    Copy globals only to capture print without mutating the running BBC module.
    We do not infer observed levels from a Boolean requirement-check result.
    """
    events, log = [], []
    names = {'best_res', 'best_confidence', 'res', 'skillLevel',
             'levelConfidence', 'nums', 'confidence', 'level', 'high', 'low', 'norm', 'matchRes'}
    codes = set()
    def collect(code):
        codes.add(code)
        for item in code.co_consts:
            if hasattr(item, 'co_code'): collect(item)
    collect(method.__code__)
    def observe(frame, event, arg):
        if event == 'return' and frame.f_code in codes and not frame.f_code.co_name.startswith('<'):
            events.append(dict(function=frame.f_code.co_name, returned=serial(arg),
                locals={k: serial(v) for k, v in frame.f_locals.items() if k in names}))
    globals_copy = dict(method.__globals__)
    globals_copy['print'] = lambda *a, **kw: log.append(' '.join(str(x) for x in a))
    original = FunctionType(method.__code__, globals_copy, method.__name__,
                            method.__defaults__, method.__closure__)
    previous = sys.getprofile()
    result = dict(method='FGObattle.Battle.'+method.__name__, events=events, log=log)
    try:
        sys.setprofile(observe)
        result['raw_return'] = serial(original(context, *args))
    except Exception as exc:
        result.update(error=str(exc), traceback=traceback.format_exc())
    finally:
        sys.setprofile(previous)
    return result


def recognize(request, frame_path):
    import cv2
    import numpy as np
    from FGObattle import Battle
    if request.get('schema_version') != SCHEMA or request.get('profile') != 'jp-support-2560-anchors-v1':
        raise ValueError('Unsupported screenshot request/profile')
    data = Path(frame_path).read_bytes()
    if hashlib.sha256(data).hexdigest() != request['frame_sha256']:
        raise ValueError('Screenshot changed since request')
    frame = cv2.imdecode(np.frombuffer(data, dtype=np.uint8), cv2.IMREAD_COLOR)
    if frame is None or frame.shape[1]*9 != frame.shape[0]*16:
        raise ValueError('Expected a complete 16:9 JP screenshot')
    frame = cv2.resize(frame, (1280, 720))
    context = SimpleNamespace(server='JP', page=SimpleNamespace(server='JP'), assistNPcolor=None, OlgaState=None)
    Battle.argsInit(context)
    context.device = FrozenGeometry()
    context.screen = frame
    context.assistMode = '冠位助战'
    # Always force an actual read; BBC skips NP <=1 / level <=1 / zero skills.
    limits = request.get('check_thresholds', {})
    context.NPlevel = limits.get('np_level', 2)
    context.assistLevel = limits.get('servant_level', 2)
    skills = limits.get('skills', [1, 1, 1])
    if (type(context.NPlevel) is not int or not 2 <= context.NPlevel <= 5 or
            type(context.assistLevel) is not int or not 2 <= context.assistLevel <= 120 or
            not isinstance(skills, list) or len(skills) != 3 or
            any(type(v) is not int or not 1 <= v <= 10 for v in skills)):
        raise ValueError('Invalid recognition thresholds')
    context.onlyFriendAssist = True
    context.fullEquip = True
    rows = []
    if not isinstance(request.get('rows'), list) or len(request['rows']) > 4:
        raise ValueError('Invalid full row list')
    for row in request['rows']:
        box = row['box']
        if len(box) != 4 or box[0] != 24 or box[2:] != [1185, 184] or not 140 <= box[1] <= 536:
            raise ValueError('Unsupported/clipped row bounds')
        # BBC's p is portrait center after its +10/+20 reference adjustment.
        # This bridge uses the existing full-row detector, not findAssist (which clicks).
        p = (130, box[1]+94)
        checks = {}
        for key, method in [('np_level', Battle.checkNPlevel),
                            ('servant_level', Battle.checkAssistLevel),
                            ('relation', Battle.checkFriend)]:
            checks[key] = invoke(method, context, p, frame, 2/3)
        if row.get('skill_panel') == 'owned':
            checks['skills'] = invoke(Battle.checkSkillLevel, context, p, frame, 2/3, skills, False)
        else:
            checks['skills'] = dict(error='Active skill panel not confirmed; no panel switch attempted')
        if row.get('layout') == 'grand':
            for index, key in enumerate(('mlb', 'ce_slot2_mlb', 'ce_slot3_mlb')):
                ce_anchor = (230, box[1]+34+46*index)
                checks[key] = invoke(Battle.checkFullEquip, context, ce_anchor, frame, 2/3, [True, None])
                checks[key]['anchor'] = list(ce_anchor)
        rows.append(dict(row_id=row['row_id'], box=box, anchor=list(p), checks=checks,
                         selectable=None))
    return dict(schema_version=SCHEMA, source='bbc_original_file_replay',
        job_id=request['job_id'], frame_sha256=request['frame_sha256'],
        policy_sha256=request['policy_sha256'], rows=rows,
        bbc_exe_sha256=EXE_SHA256, python_version=sys.version,
        check_thresholds=dict(np_level=context.NPlevel, servant_level=context.assistLevel, skills=skills),
        coordinate_space='normalized_image_pixels_not_device_clicks',
        geometry_status='experimental_existing_row_anchor',
        device_dispatch=False, execution_ready=False, blocked=context.device.blocked)


def write_json(path, value):
    temp = path.with_suffix('.tmp')
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False), encoding='utf-8')
    temp.replace(str(path))


def install(menu, root):
    """Small local-file worker UI hosted by the already installed isolated BBC."""
    import tkinter as tk
    root = Path(root).resolve()
    expected = root/'runtime/BBchannel/dist/BBchannel64/BBchannel.exe'
    if Path(sys.executable).resolve() != expected.resolve() or hashlib.sha256(expected.read_bytes()).hexdigest() != EXE_SHA256:
        raise ValueError('Use only the verified isolated BBC host')
    old = getattr(menu, '_automata_support_files', None)
    if old is not None and old.winfo_exists(): old.lift(); return
    folder = root/'support_bbc_jobs'; folder.mkdir(exist_ok=True)
    window = tk.Toplevel(menu.bb); menu._automata_support_files = window
    window.title('BBC 原助战识别 · 本地截图'); window.geometry('640x220')
    tk.Label(window, text='已导入 BBC 原始宝具 / 技能 / 等级 / 好友检查函数\n仅处理编辑器送来的截图文件，不连接设备。').pack(pady=15)
    status = tk.StringVar(value='等待原编辑器的「BBC原模块复核」请求')
    tk.Label(window, textvariable=status, wraplength=600).pack(pady=8)
    state = {'busy': False, 'closed': False, 'done': None}
    def work(job):
        try:
            import importlib
            worker = importlib.reload(sys.modules[__name__])
            request = json.loads((job/'request.json').read_text(encoding='utf-8'))
            if request.get('job_id') != job.name: raise ValueError('Job identity mismatch')
            result = worker.recognize(request, job/'frame.png')
        except Exception as exc:
            result = dict(schema_version=SCHEMA, job_id=job.name, error=str(exc),
                          traceback=traceback.format_exc(), device_dispatch=False, execution_ready=False)
        write_json(job/'response.json', result)
        state['done'] = job.name; state['busy'] = False
    def poll():
        if state['closed']: return
        write_json(folder/'host.json', dict(time=time.time(), schema_version=SCHEMA, busy=state['busy'],
                                           bbc_exe_sha256=EXE_SHA256))
        if state['done']:
            status.set('已完成：'+state['done']+'\n请回编辑器查看原始结果及待确认项')
            state['done'] = None
        if not state['busy']:
            for job in sorted(folder.iterdir()):
                if (job.is_dir() and not job.is_symlink() and (job/'request.json').is_file()
                        and not (job/'response.json').exists() and not (job/'cancelled').exists()):
                    state['busy'] = True; status.set('正在核对截图：'+job.name)
                    threading.Thread(target=work, args=(job,), daemon=True).start(); break
        window.after(700, poll)
    def close():
        state['closed'] = True
        menu._automata_support_files = None; window.destroy()
    tk.Button(window, text='停止接收新截图并关闭', command=close).pack(pady=8)
    window.protocol('WM_DELETE_WINDOW', close); poll()
