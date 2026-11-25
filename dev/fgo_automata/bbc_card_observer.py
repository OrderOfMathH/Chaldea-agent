"""BBC single-frame card probe: original recognizer, zero game input capability.

The operator opens the card page. Recognition cannot switch pages or retry a
capture. Manual front bindings are evidence, not automatic identity detection.
"""
from copy import deepcopy
import datetime
import json
import os
from pathlib import Path
import threading
import traceback
from types import SimpleNamespace
import uuid

from bbc_probe import BBCReadOnlyAdapter, encode_png


class ObservationBlocked(RuntimeError):
    pass


class FrozenDevice:
    def __init__(self, geometry):
        self.geometry = geometry
        self.blocked = []

    def rectTransform(self, *args, **kwargs):
        return self.geometry.rectTransform(*args, **kwargs)

    def updateScreen(self):
        self.blocked.append('updateScreen')
        raise ObservationBlocked('识别要求重新截图/切页，单帧探针已阻止')


def normalize(raw, bindings):
    """Preserve raw scores and stable identities; unknown tokens remain unknown."""
    if not isinstance(raw, (tuple, list)) or len(raw) != 4:
        raise ValueError('BBC 指令卡返回必须有四部分')
    if any(not isinstance(part, (tuple, list)) or len(part) != 5 for part in raw):
        raise ValueError('每部分须包含五张普通卡')
    cards = []
    for i, item in enumerate(raw[1]):
        token = item[0] if isinstance(item, (tuple, list)) and item else None
        owner, color = None, None
        if isinstance(token, str):
            if token[-1:] in ('Q', 'A', 'B'):
                color = token[-1]
            if len(token) == 2 and token[0] in '123' and color:
                owner = bindings[int(token[0]) - 1]['party_member_id']
        cards.append(dict(slot=i+1, owner=owner, color=color, bbc_token=token,
                          bbc_card_evidence=item, critical_chance_evidence=raw[0][i],
                          affinity_evidence=raw[2][i], command_code_evidence=raw[3][i]))
    return cards


def recognize_frame(frame, device, page, bindings):
    from FGObattle import Battle
    from imageRecognition import exist
    if page.server != 'JP' or len(bindings) != 3:
        raise ValueError('本次探针仅验证日服、明确的三个前排身份')
    if len({b['party_member_id'] for b in bindings}) != 3:
        raise ValueError('前排身份必须不同')
    frozen = FrozenDevice(device)
    context = SimpleNamespace(page=SimpleNamespace(server='JP'), assistNPcolor=None, OlgaState=None)
    # Static argsInit contains template construction and data assignments only.
    # No Battle constructor/reset/run, no real page/device is passed to it.
    Battle.argsInit(context)
    if not exist(context.back, frame, device):
        raise ObservationBlocked('未检测到选卡页返回标记；不会自动点击 Attack')
    def blocked():
        frozen.blocked.append('page_or_identity_change')
        raise ObservationBlocked('原识别器要求切页/重读身份，已阻止')
    context.device = frozen
    context.screen = frame
    context.touchAttack2back = blocked
    context.touchBack2Attack = blocked
    context.checkServantName = blocked
    context.assistIdx = next((i for i, b in enumerate(bindings) if b.get('is_support')), None)
    context.servantNames = [b['bbc_name'] for b in bindings]
    context.servantIdxs = [0, 1, 2]
    # The original helper builds all card-art templates by name. Work on a copy
    # so its setdefault calls cannot update BBC's saved servant settings.
    template_owner = SimpleNamespace(exist=True, master=SimpleNamespace(
        server='JP', servantInfo=deepcopy(page.servantInfo)))
    helper = type(page.servantGroup[0]).getServantTemp
    context.servantTemps = [helper(template_owner, name=b['bbc_name']) for b in bindings]
    context.skeytemps, context.skeyinfos = [], []
    raw = Battle.checkCommandCard(context, timeout=3)
    return raw, frozen.blocked


def capture_once(menu, ct, root, bindings, wave, turn):
    root = Path(root)
    run_id = datetime.datetime.now().strftime('%Y%m%d-%H%M%S-') + uuid.uuid4().hex[:8]
    directory = root / 'runs' / ('cards-' + run_id)
    directory.mkdir(parents=True)
    result = dict(mode='single_frame_no_input', outcome='failed', executable=False,
                  source='bbc_template_candidate', wave=wave, turn=turn,
                  binding_source='manual_front_binding', bindings=bindings,
                  card_screen_required=True, game_inputs=0)
    adapter, lock_fd = None, None
    lock = root / 'probe.lock'
    try:
        pages = menu.bb.pages.values() if isinstance(menu.bb.pages, dict) else menu.bb.pages
        if any(getattr(getattr(p, 'device', None), 'available', False) for p in pages):
            raise ObservationBlocked('BBC 已有连接，停止该任务后再采样')
        lock_fd = os.open(str(lock), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        os.write(lock_fd, json.dumps({'pid': os.getpid(), 'run_id': run_id}).encode('utf-8'))
        page = menu.bb.pages[menu.bb.showingPage]
        path = (Path.cwd() / 'MuMuInstallPath.txt').read_text(encoding='utf-8').strip()
        adapter = BBCReadOnlyAdapter(path, 0, 'com.aniplex.fategrandorder')
        adapter.connect()
        frame = adapter.capture()
        encoded, metadata = encode_png(frame)
        (directory / 'cards.png').write_bytes(encoded)
        result['frame'] = metadata
        raw, blocked = recognize_frame(frame, adapter.device, page, bindings)
        result.update(raw=raw, cards=normalize(raw, bindings), blocked=blocked, outcome='recognized_needs_review')
    except Exception as exc:
        result.update(error=str(exc), traceback=traceback.format_exc(), outcome='blocked_or_failed')
    finally:
        if adapter:
            try:
                adapter.close()
                result['device_after'] = adapter.metadata()
            except Exception as exc:
                result.update(cleanup_error=str(exc), outcome='cleanup_failed')
        if lock_fd is not None:
            os.close(lock_fd); lock.unlink()
        (directory / 'observation.json').write_text(json.dumps(result, ensure_ascii=False, indent=2, default=str), encoding='utf-8')
    return directory, result


def install(menu, ct, root):
    import tkinter as tk
    root = Path(root)
    old = getattr(menu, '_automata_card_observer', None)
    if old is not None and old.winfo_exists():
        old.lift(); return
    window = tk.Toplevel(menu.bb); menu._automata_card_observer = window
    window.title('FGO Automata - 五卡单帧读取'); window.geometry('820x600')
    tk.Label(window, text='先停在选卡页。本面板只截图识别，不点击、不选卡、不关闭游戏。').pack(pady=8)
    tk.Label(window, text='三个前排身份由当前画面人工绑定；不能据此宣称自动换人识别已通过。').pack()
    binding_path = root / 'observer_bindings.json'
    config = json.loads(binding_path.read_text(encoding='utf-8')) if binding_path.exists() else {}
    values = config.get('bindings', [dict(party_member_id='member%d' % i, bbc_name='', is_support=False) for i in range(1, 4)])
    rows = []
    for i, b in enumerate(values):
        row = tk.Frame(window); row.pack(fill='x', padx=12, pady=4)
        tk.Label(row, text='前排%d' % (i+1)).pack(side='left')
        identity = tk.StringVar(value=b['party_member_id']); name = tk.StringVar(value=b['bbc_name']); support = tk.BooleanVar(value=b.get('is_support', False))
        tk.Entry(row, textvariable=identity, width=20).pack(side='left', padx=6)
        tk.Entry(row, textvariable=name, width=25).pack(side='left', padx=6)
        tk.Checkbutton(row, text='助战', variable=support).pack(side='left')
        rows.append((identity, name, support))
    row = tk.Frame(window); row.pack()
    wave = tk.StringVar(value=str(config.get('wave', 1))); turn = tk.StringVar(value=str(config.get('turn', 1)))
    for label, var in [('Wave（人工核对）', wave), ('回合（人工核对）', turn)]:
        tk.Label(row, text=label).pack(side='left'); tk.Entry(row, textvariable=var, width=5).pack(side='left')
    output = tk.Text(window, height=15, wrap='word'); output.pack(fill='both', expand=True, padx=10, pady=8)
    state = {'thread': None, 'result': None}
    def poll():
        if state['thread'].is_alive():
            window.after(100, poll); return
        button.config(state='normal')
        directory, result = state['result']
        output.delete('1.0', 'end'); output.insert('end', str(directory)+'\n'+json.dumps(result, ensure_ascii=False, indent=2, default=str))
    def start():
        try:
            bs = [dict(party_member_id=i.get().strip(), bbc_name=n.get().strip(), is_support=s.get()) for i, n, s in rows]
            w, t = int(wave.get()), int(turn.get())
            if w < 1 or t < 1 or any(not b['party_member_id'] or not b['bbc_name'] for b in bs) or sum(b['is_support'] for b in bs) > 1:
                raise ValueError('请填写有效的回合与三个前排身份')
        except ValueError as exc:
            output.insert('end', str(exc)+'\n'); return
        button.config(state='disabled'); output.delete('1.0', 'end'); output.insert('end', '读取中；不分发游戏动作。')
        def worker():
            state['result'] = capture_once(menu, ct, root, bs, w, t)
        state['thread'] = threading.Thread(target=worker, daemon=True); state['thread'].start(); window.after(100, poll)
    button = tk.Button(window, text='读取当前五张牌（一次）', command=start); button.pack(pady=8)
    def close():
        if state['thread'] and state['thread'].is_alive():
            output.insert('end', '\n等待当前读取返回并释放连接后可关闭。'); return
        menu._automata_card_observer = None; window.destroy()
    window.protocol('WM_DELETE_WINDOW', close)
