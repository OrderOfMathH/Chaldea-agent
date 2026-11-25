"""Desktop preparation hub. Default preparation does not launch BBC.

No device controller, capture, game input, task start, API-key storage or model
inference is implemented here. Explicit direct inspection uses the existing
MuMuLifecycle inspect session, not a parallel controller or task executor.
"""
import argparse
import base64
import ctypes
import hashlib
import json
import os
from pathlib import Path
import queue
import shutil
import subprocess
import sys
import threading
import time

APP = Path(__file__).resolve().parent
PROJECT = APP.parents[1]
BRIDGE = PROJECT/'dev/codex_bridge'
STATE = APP/'launcher_state'
BBC = APP/'runtime/BBchannel/dist/BBchannel64/BBchannel.exe'
BBC_HASH = '28d5834a90a47a5d884af46204df241195d8d43485f5175e0f6d31a7169076bf'
PLAN = APP/'plans/alice-max-t1-test-1.0.json'
TITLE = 'FGO Automata · 启动与连接'
NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
BRIDGE_TOOLS = ['get_capabilities', 'validate_plan', 'load_plan_snapshot', 'get_state',
    'observe', 'read_monitor', 'read_candidates', 'preview_next_step', 'get_operation',
    'get_events', 'get_evidence', 'stop_session']
TASK_TOOLS = ['get_task_capabilities', 'list_tasks', 'get_task_status', 'get_task_events',
              'pause_at_boundary', 'stop_task', 'reconcile_task']


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')
    os.replace(temporary, path)


def command(args, timeout=20):
    result = subprocess.run([str(a) for a in args], cwd=str(PROJECT),
        capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=timeout,
        creationflags=NO_WINDOW, env=dict(os.environ, PYTHONUTF8='1', PYTHONIOENCODING='utf-8'))
    return result.returncode, result.stdout, result.stderr


def cli_path():
    candidates = [shutil.which('codex'), os.environ.get('CODEX_CLI_PATH')]
    binary_root = Path(os.environ.get('LOCALAPPDATA', ''))/'OpenAI/Codex/bin'
    if binary_root.is_dir():
        candidates += [str(p) for p in sorted(binary_root.glob('*/codex.exe'),
                                             key=lambda p: p.stat().st_mtime, reverse=True)]
    return next((str(Path(p).resolve()) for p in candidates if p and Path(p).is_file()), None)


def desired_servers():
    python = str(BRIDGE/'.venv/Scripts/python.exe')
    return {
        'chaldea_bridge06': dict(command=python,
            args=[str(BRIDGE/'server.py'), '--session', str(BRIDGE/'runs/default')],
            tools=BRIDGE_TOOLS),
        'chaldea_tasks06': dict(command=python,
            args=[str(BRIDGE/'task_server.py'), '--root', str(BRIDGE/'runs/tasks')],
            tools=TASK_TOOLS),
    }


def same_server(existing, target):
    transport = existing.get('transport', {})
    if transport.get('type') != 'stdio' or existing.get('enabled') is False:
        return False
    normalize = lambda p: os.path.normcase(os.path.abspath(p))
    return (normalize(transport.get('command', '')) == normalize(target['command'])
            and transport.get('args') == target['args'])


def register_mcp(run=command):
    cli = cli_path()
    if not cli:
        raise RuntimeError('未找到 Codex CLI；先在 Codex 客户端安装或配置 CLI')
    results = []
    for name, target in desired_servers().items():
        code, output, _ = run([cli, 'mcp', 'get', name, '--json'])
        if code == 0:
            if not same_server(json.loads(output), target):
                raise RuntimeError(name + ' 已存在且路径／启用状态不同，保留原配置；请先核对')
            results.append(dict(name=name, status='already_registered'))
            continue
        # A failed lookup is not proof of absence: verify the complete list.
        code, output, _ = run([cli, 'mcp', 'list', '--json'])
        if code != 0:
            raise RuntimeError('无法核对 MCP 配置，未改配置')
        listing = json.loads(output)
        if any(row.get('name') == name for row in listing):
            raise RuntimeError(name + ' 状态不明确，保留原配置')
        code, _, _ = run([cli, 'mcp', 'add', name, '--env', 'PYTHONUTF8=1',
            '--env', 'PYTHONIOENCODING=utf-8', '--', target['command']] + target['args'])
        if code:
            raise RuntimeError(name + ' 注册失败；请查看 Codex CLI 自身诊断')
        code, output, _ = run([cli, 'mcp', 'get', name, '--json'])
        if code or not same_server(json.loads(output), target):
            raise RuntimeError(name + ' 写入后核对失败')
        results.append(dict(name=name, status='registered'))
    return results


def environment():
    cli = cli_path()
    login = '未找到 CLI'
    version = None
    if cli:
        code, stdout, stderr = command([cli, 'login', 'status'])
        # Authentication command is allowed; never read or copy auth.json/tokens.
        login = '已登录（未调用模型）' if code == 0 else '尚未登录：点击登录'
        code, stdout, _ = command([cli, '--version'])
        version = stdout.strip() if code == 0 else '版本检测失败'
    return dict(bbc_exists=BBC.is_file(), bbc_required_for_preparation=False,
        editor_exists=(APP/'plan_editor.py').is_file(),
        bridge_python_exists=(BRIDGE/'.venv/Scripts/python.exe').is_file(),
        codex_cli=cli, codex_version=version, codex_login=login,
        model_called=False, game_actions=0)


def device_config():
    """Configuration owned by Automata; no BBC settings file is read."""
    try:
        value = json.loads((STATE/'standalone-device.json').read_text(encoding='utf-8'))
        if isinstance(value.get('install'), str) and type(value.get('instance')) is int:
            return value
    except (OSError, ValueError, TypeError, KeyError):
        pass
    candidates = [os.environ.get('MUMU_INSTALL_PATH'), 'D:/MuMu Player 12',
                  'C:/Program Files/Netease/MuMu Player 12']
    found = next((p for p in candidates if p and (Path(p)/'nx_main/MuMuManager.exe').is_file()), '')
    return dict(install=found, instance=0)


def bbc_processes():
    # Inspect process names only; never collect command lines or credentials.
    code, output, _ = command(['powershell.exe', '-NoProfile', '-NonInteractive', '-Command',
        "@(Get-Process -Name BBchannel -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Id) | ConvertTo-Json -Compress"])
    if code:
        raise RuntimeError('无法核对BBC进程，暂不新建独立设备会话')
    return json.loads(output) if output.strip() else []


def direct_inspect(install, instance):
    """One bounded read-only session, same probe.lock, no input/recovery calls."""
    if type(instance) is not int or instance < 0:
        raise ValueError('实例编号必须为非负整数')
    install = Path(install).resolve()
    if not (install/'nx_main/MuMuManager.exe').is_file() or not (install/'nx_main/adb.exe').is_file():
        raise ValueError('MuMu目录缺少nx_main/MuMuManager.exe或adb.exe')
    if bbc_processes():
        raise RuntimeError('请先退出BBC再独立连接，避免两个设备拥有者；不会自动关闭程序或游戏')
    from device_session import DeviceSession
    settings = dict(install=str(install), instance=instance, command_timeout_seconds=15)
    write_json(STATE/'standalone-device.json', settings)
    import uuid
    session = DeviceSession(settings,
        APP/'runs'/('standalone-inspect-'+uuid.uuid4().hex), 'launcher-inspect')
    try:
        connection = session.connect()
        frame = session.capture()
        result = dict(outcome='inspected', connection=connection, frame=frame)
    except Exception as exc:
        result = dict(outcome='failed', error=str(exc))
    finally:
        session.disconnect()
    report = dict(result, directory=str(session.directory), bbc_required=False,
        connection_scope='bounded_read_only_inspection',
        device_lease_released=not (APP/'probe.lock').exists(),
        execution_verified=False, model_called=False, game_actions=0)
    write_json(STATE/'direct-inspect.json', report)
    if result.get('outcome') != 'inspected':
        raise RuntimeError('独立连接检查失败：%s；记录：%s' %
                           (result.get('error', 'unknown'), session.directory))
    return report


def open_device_session(install, instance, *, command_timeout_seconds=15,binding_query='serial_v1',capture_encoding='png_v1',directory=None,deadline=None,expected_created_timestamp=None):
    """05/06 in-process persistent entry. Caller owns STOP and finally disconnect."""
    from device_session import DeviceSession
    import uuid
    session = DeviceSession(dict(install=str(Path(install).resolve()), instance=instance,
        command_timeout_seconds=command_timeout_seconds,binding_query=binding_query,capture_encoding=capture_encoding,session_deadline=deadline,
        **({'expected_created_timestamp':expected_created_timestamp} if expected_created_timestamp is not None else {})),
        directory or APP/'runs'/('standalone-session-'+uuid.uuid4().hex), 'launcher-session')
    try:session.connect()
    except Exception:session.disconnect();raise
    return session


def preparation_steps(plan, register):
    # No BBC launch and no implicit device capture/game connection on startup.
    return [('editor', lambda: launch_editor(plan)), ('environment', environment),
            ('registration', register_mcp if register else lambda: {'status': 'skipped'}),
            ('mcp', protocol_probe)]


def native_windows():
    if os.name != 'nt':
        return []
    from ctypes import wintypes
    user = ctypes.windll.user32
    result = []
    callback = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def visit(hwnd, _):
        count = user.GetWindowTextLengthW(hwnd)
        if count and user.IsWindowVisible(hwnd):
            value = ctypes.create_unicode_buffer(count + 1)
            user.GetWindowTextW(hwnd, value, count + 1)
            pid = wintypes.DWORD()
            user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            result.append(dict(hwnd=hwnd, title=value.value, pid=pid.value))
        return True
    user.EnumWindows(callback(visit), 0)
    return result


def raise_window(window):
    user = ctypes.windll.user32
    from ctypes import wintypes
    user.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    user.SetForegroundWindow.argtypes = [wintypes.HWND]
    user.ShowWindow(window['hwnd'], 9)
    user.SetForegroundWindow(window['hwnd'])


def executable_for_pid(pid):
    if os.name != 'nt':
        return None
    from ctypes import wintypes
    kernel = ctypes.windll.kernel32
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD,
                                                wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = kernel.OpenProcess(0x1000, False, pid)
    if not handle:
        return None
    try:
        buffer = ctypes.create_unicode_buffer(32768)
        length = wintypes.DWORD(32768)
        if kernel.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(length)):
            return Path(buffer.value)
    finally:
        kernel.CloseHandle(handle)


def bbc_window():
    return next((w for w in native_windows() if 'BBchannel' in w['title']
                 and executable_for_pid(w['pid']) == BBC), None)


def launch_bbc():
    if not BBC.is_file() or hashlib.sha256(BBC.read_bytes()).hexdigest() != BBC_HASH:
        raise RuntimeError('隔离BBC缺失或版本已变；未运行未知版本，请先核对')
    existing = bbc_window()
    if existing:
        raise_window(existing)
        return dict(status='existing_window', pid=existing['pid'])
    # No arguments select a device or start a battle. Reuse original BBC UI.
    proc = subprocess.Popen([str(BBC)], cwd=str(APP/'runtime/BBchannel'),
                            creationflags=NO_WINDOW)
    return dict(status='launched', pid=proc.pid, connection='choose_in_original_BBC_menu')


def launch_editor(plan):
    plan = Path(plan).resolve()
    if not plan.is_file():
        raise ValueError('剧本文件不存在')
    from turn_plan import load_plan
    load_plan(plan)  # Use shared loader; no rewrite of the source plan.
    existing = next((w for w in native_windows()
                     if w['title'] in ('FGO Automata · 多回合剧本', 'FGO Automata · 剧本计算器')), None)
    if existing:
        raise_window(existing)
        return dict(status='existing_editor', note='保留窗口中未保存内容；如需换剧本请在编辑器内打开')
    pythonw = APP/'.venv-vision/Scripts/pythonw.exe'
    proc = subprocess.Popen([str(pythonw), str(APP/'plan_editor.py'), '--plan', str(plan)],
                            cwd=str(APP), creationflags=NO_WINDOW)
    return dict(status='launched', pid=proc.pid, plan=str(plan))


def protocol_probe():
    code, stdout, _ = command([BRIDGE/'.venv/Scripts/python.exe',
                              APP/'launcher_mcp_probe.py'], timeout=45)
    result = json.loads(stdout)
    if code or result.get('status') != 'protocol_verified':
        raise RuntimeError(result.get('error', 'MCP协议检查失败'))
    write_json(STATE/'mcp-probe.json', result)
    return result


def cached_bbc_status(now=None):
    try:
        value = json.loads((STATE/'bbc-status.json').read_text(encoding='utf-8'))
        age = (time.time() if now is None else now) - value['time']
        if not 0 <= age < 5 or value.get('schema') != 'automata-bbc-launcher-status-1':
            return None
        if Path(value.get('executable', '')) != BBC or executable_for_pid(value['pid']) != BBC:
            return None
        return value
    except (OSError, ValueError, TypeError, KeyError):
        return None


def powershell_literal(value):
    return "'" + str(value).replace("'", "''") + "'"


def open_codex_terminal(login=False):
    cli = cli_path()
    if not cli:
        raise RuntimeError('未找到 Codex CLI')
    script = '& ' + powershell_literal(cli)
    script += ' login' if login else ' -C ' + powershell_literal(PROJECT)
    encoded = base64.b64encode(script.encode('utf-16le')).decode('ascii')
    subprocess.Popen(['powershell.exe', '-NoProfile', '-NoExit', '-EncodedCommand', encoded],
                     cwd=str(PROJECT), creationflags=getattr(subprocess, 'CREATE_NEW_CONSOLE', 0))


def snippets():
    lines = ['# 仅注册本项目两个 MCP；同名不同配置时请核对，勿直接覆盖。']
    cli = cli_path() or 'codex'
    for name, item in desired_servers().items():
        args = [cli, 'mcp', 'add', name, '--env', 'PYTHONUTF8=1', '--env',
                'PYTHONIOENCODING=utf-8', '--', item['command']] + item['args']
        lines.append('& ' + ' '.join(powershell_literal(x) for x in args))
    lines += ['', '# CLI 查询同一任务根，无模型费用、无游戏输入',
              '& ' + powershell_literal(BRIDGE/'task.cmd') + ' capabilities',
              '& ' + powershell_literal(BRIDGE/'task.cmd') + ' list',
              '', '# 在终端打开 Codex；登录可用 ChatGPT 或之后配置的 API Key',
              '& ' + powershell_literal(cli) + ' -C ' + powershell_literal(PROJECT),
              '', '# 新 Codex 会话中的只读连接检查提示词：',
              '仅调用 chaldea_bridge06.get_capabilities、chaldea_tasks06.get_task_capabilities 和 list_tasks，'
              '报告实际结果；不要开始任务、不要操作模拟器，不要把连接通过称为实战成功。']
    return '\n'.join(lines)


class Hub:
    def __init__(self, root):
        import tkinter as tk
        from tkinter import ttk
        self.root = root
        self.queue = queue.Queue()
        self.busy = False
        root.title(TITLE)
        root.geometry('960x790')
        root.minsize(850, 720)
        outer = ttk.Frame(root, padding=18); outer.pack(fill='both', expand=True)
        ttk.Label(outer, text='FGO Automata', font=('', 20, 'bold')).pack(anchor='w')
        ttk.Label(outer, text='独立启动、MuMu 直接连接检查与 Codex 桥接',
                  font=('', 11)).pack(anchor='w', pady=(0, 12))
        tabs = ttk.Notebook(outer); tabs.pack(fill='both', expand=True)
        main = ttk.Frame(tabs, padding=15); tabs.add(main, text='启动与连接')
        codex = ttk.Frame(tabs, padding=15); tabs.add(codex, text='Codex / MCP / CLI')
        help_tab = ttk.Frame(tabs, padding=15); tabs.add(help_tab, text='使用说明')
        self.direct_summary = '未连接；点击独立连接检查，不自动选择其他实例'
        self.values = {key: tk.StringVar(value='待检查') for key in ('bbc', 'device', 'editor', 'codex', 'mcp')}
        for key, title in [('device', '独立设备连接'),
                           ('editor', 'Automata 编辑器'), ('codex', 'Codex 登录'), ('mcp', 'MCP 协议')]:
            row = ttk.Frame(main); row.pack(fill='x', pady=5)
            ttk.Label(row, text=title, width=18).pack(side='left')
            ttk.Label(row, textvariable=self.values[key], wraplength=620).pack(side='left')
        ttk.Separator(main).pack(fill='x', pady=12)
        ttk.Label(main, text='要打开的剧本（默认原版有珠满值 T1）').pack(anchor='w')
        self.plan = tk.StringVar(value=str(PLAN))
        plan_row = ttk.Frame(main); plan_row.pack(fill='x', pady=5)
        ttk.Entry(plan_row, textvariable=self.plan).pack(side='left', fill='x', expand=True)
        ttk.Button(plan_row, text='选择…', command=self.choose).pack(side='left', padx=5)
        settings = device_config()
        self.install = tk.StringVar(value=settings['install'])
        self.instance = tk.StringVar(value=str(settings['instance']))
        device_row = ttk.Frame(main); device_row.pack(fill='x', pady=7)
        ttk.Label(device_row, text='MuMu目录').pack(side='left')
        ttk.Entry(device_row, textvariable=self.install, width=38).pack(side='left', fill='x', expand=True, padx=5)
        ttk.Button(device_row, text='浏览…', command=self.choose_install).pack(side='left')
        ttk.Label(device_row, text=' 实例').pack(side='left')
        ttk.Entry(device_row, textvariable=self.instance, width=4).pack(side='left')
        ttk.Button(device_row, text='独立连接检查', command=self.inspect_device).pack(side='left', padx=5)
        self.register = tk.BooleanVar(value=True)
        ttk.Checkbutton(main, text='准备时注册／核对本项目两个 MCP（保留其他配置）',
                        variable=self.register).pack(anchor='w', pady=8)
        bar = ttk.Frame(main); bar.pack(fill='x', pady=8)
        ttk.Button(bar, text='一键准备', command=self.prepare).pack(side='left', padx=(0, 8))
        ttk.Button(bar, text='打开剧本编辑器', command=self.editor).pack(side='left', padx=5)
        ttk.Button(bar, text='刷新状态', command=lambda: self.work('environment', environment)).pack(side='left', padx=5)
        ttk.Label(main, text='默认启动不打开BBC。独立检查复用MuMu Manager / ADB，只读状态与原始截图。\n'
            '检查后释放设备租约；执行输入层与识别资源仍在迁移，尚不能卸载BBC后自动战斗。',
            wraplength=820).pack(anchor='w', pady=8)
        compatibility = ttk.Frame(main); compatibility.pack(fill='x')
        ttk.Button(compatibility, text='可选：打开旧BBC兼容工具', command=lambda: self.work('bbc', launch_bbc)).pack(side='left')
        ttk.Button(compatibility, text='BBC状态助手说明', command=self.helper).pack(side='left', padx=6)
        ttk.Label(main, text='“一键准备”不开始战斗。连接／协议通过与真实作业就绪分别核验；\n'
            '当前生产 v2、视觉和设备执行仍有待验收项，请在编辑器查看实际预检。',
            foreground='#8b4600', wraplength=820).pack(anchor='w', pady=12)
        bar = ttk.Frame(codex); bar.pack(fill='x')
        for text, callback in [('检查登录', lambda: self.work('environment', environment)),
            ('Codex 登录窗口', lambda: self.work('terminal', lambda: open_codex_terminal(True))),
            ('注册本项目 MCP', lambda: self.work('registration', register_mcp)),
            ('检查 MCP 协议', lambda: self.work('mcp', protocol_probe)),
            ('打开 Codex CLI', lambda: self.work('terminal', open_codex_terminal))]:
            ttk.Button(bar, text=text, command=callback).pack(side='left', padx=(0, 6))
        ttk.Label(codex, text='MCP：Codex 客户端按需启动本地服务器。CLI：同一任务服务的命令入口。\n'
            '登录／注册／SDK检查不会调用模型。进入新Codex会话后再检查工具；本聊天不会热加入工具。\n'
            '现在可用已有ChatGPT登录；将来API Key通过Codex官方登录管理，不填入本窗口或bat。',
            wraplength=820).pack(anchor='w', pady=14)
        commands = tk.Text(codex, wrap='word', height=17)
        commands.insert('1.0', snippets()); commands.config(state='disabled'); commands.pack(fill='both', expand=True)
        ttk.Button(codex, text='复制连接命令', command=lambda: self.copy(snippets())).pack(anchor='w', pady=8)
        ttk.Label(help_tab, text='1. 双击bat自动准备编辑器、Codex登录检查与MCP，不打开BBC。\n\n'
            '2. 独立设备检查：先退出BBC，选择MuMu安装目录与实例，再点“独立连接检查”。'
            '复用已有只读会话／probe.lock，仅读取状态与截图，完成后释放租约；ADB服务可继续存在。\n\n'
            '3. 在Automata编辑器配置编队、回合、卡序与SL，另存自己的剧本，再查看“检查与开始”。\n\n'
            '4. MCP注册完成后，新开Codex会话或CLI，使用另一页的只读检查提示词。'
            '注册和协议握手不能证明模型已经参与任务决策。\n\n'
            '5. BBC状态助手通过原“文件→运行测试代码”载入，只读已缓存属性；'
            'BBC重启后需要重新载入。助手不截图、不连接设备，也不向01任务服务授予设备所有权。\n\n'
            '6. 关闭本启动窗口不会关闭BBC、编辑器、模拟器或游戏，也不替代任务STOP。'
            '未保存的编辑器会优先复用，不会被启动器覆盖。',
            wraplength=800, justify='left').pack(anchor='nw')
        ttk.Button(help_tab, text='打开详细指南', command=lambda: os.startfile(str(PROJECT/'docs/LAUNCHER_GUIDE.md'))).pack(anchor='w', pady=15)
        self.status = tk.StringVar(value='准备就绪。点击“一键准备”，或单独打开所需组件。')
        ttk.Label(outer, textvariable=self.status, wraplength=880).pack(anchor='w', pady=(10, 3))
        self.log = tk.Text(outer, height=5, state='disabled', wrap='word'); self.log.pack(fill='x')
        self.root.after(100, self.poll)
        self.root.after(1000, self.refresh_cached)
        self.work('environment', environment)

    def copy(self, value):
        self.root.clipboard_clear(); self.root.clipboard_append(value)
        self.status.set('已复制。')

    def choose(self):
        from tkinter import filedialog
        path = filedialog.askopenfilename(parent=self.root, initialdir=str(APP/'plans'),
                                         filetypes=[('剧本 JSON', '*.json')])
        if path: self.plan.set(path)

    def choose_install(self):
        from tkinter import filedialog
        path = filedialog.askdirectory(parent=self.root, title='选择MuMu安装目录')
        if path: self.install.set(path)

    def inspect_device(self):
        try:
            instance = int(self.instance.get())
        except ValueError:
            self.status.set('实例编号必须为非负整数'); return
        install = self.install.get()
        self.work('device_inspect', lambda: direct_inspect(install, instance))

    def helper(self):
        from tkinter import messagebox
        self.copy(str(APP/'load_launcher_bbc.txt'))
        messagebox.showinfo('BBC 状态助手', '已复制文件路径。在 BBC 原窗口选择：\n'
            '文件 → 运行测试代码（文件）→ 粘贴路径并打开。\n\n'
            '仅发布已缓存连接状态；BBC重启后需再载入。不会自动执行游戏。', parent=self.root)

    def editor(self):
        plan = self.plan.get()
        self.work('editor', lambda: launch_editor(plan))

    def prepare(self):
        plan, register = self.plan.get(), self.register.get()
        def run():
            for name, fn in preparation_steps(plan, register):
                try: self.queue.put((name, fn(), None))
                except Exception as exc: self.queue.put((name, None, str(exc)))
            return dict(status='preparation_finished', game_started=False, model_called=False)
        self.work('prepare', run)

    def work(self, name, fn):
        if self.busy:
            self.status.set('上一项仍在处理中，请稍候；不会重复启动。'); return
        self.busy = True; self.status.set('处理中：' + name)
        def run():
            try: self.queue.put((name, fn(), None))
            except Exception as exc: self.queue.put((name, None, str(exc)))
            finally: self.queue.put(('_idle', None, None))
        threading.Thread(target=run, daemon=True).start()

    def poll(self):
        while not self.queue.empty():
            name, value, error = self.queue.get()
            if name == '_idle':
                self.busy = False
                if self.status.get().startswith('处理中：'):
                    self.status.set('处理完成；详细结果见下方记录。')
                continue
            summary = error or json.dumps(value, ensure_ascii=False)
            self.log.config(state='normal'); self.log.insert('end', name + ': ' + summary + '\n')
            self.log.see('end'); self.log.config(state='disabled')
            if error:
                self.status.set(name + '：' + error)
                if name == 'device_inspect': self.direct_summary = '检查未通过；' + error
            elif name == 'environment':
                self.values['codex'].set(value['codex_login'])
            elif name == 'bbc': self.values['bbc'].set('已打开原版窗口；设备在BBC中选择')
            elif name == 'editor': self.values['editor'].set('已打开／复用；未开始任务')
            elif name == 'mcp': self.values['mcp'].set('两个服务SDK握手通过；未调用模型')
            elif name == 'device_inspect':
                self.direct_summary = '只读检查通过，会话已结束；实战执行未验收'
            elif name == 'prepare': self.status.set('独立启动准备完成；未打开BBC，设备检查需明确点击。')
            if name != 'terminal':
                with (STATE/'events.jsonl').open('a', encoding='utf-8') as stream:
                    stream.write(json.dumps(dict(time=time.time(), action=name, result=value,
                                                  error=error), ensure_ascii=False) + '\n')
        self.root.after(100, self.poll)

    def refresh_cached(self):
        self.values['device'].set(self.direct_summary)
        self.root.after(1500, self.refresh_cached)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--check', action='store_true')
    parser.add_argument('--probe-mcp', action='store_true')
    parser.add_argument('--prepare', action='store_true')
    parser.add_argument('--task-session', help='explicit frozen request + current scope; original 01 owner host')
    parser.add_argument('--support-review', help='one charged read-only current Support window; no game input')
    parser.add_argument('--child-support-review', help='existing child S0 fresh review; explicit new request only')
    args = parser.parse_args()
    if args.child_support_review:
        from task_owner_host import observe_existing_child
        print(json.dumps(observe_existing_child(args.child_support_review),ensure_ascii=False));return
    if args.support_review:
        from support_review_host01 import run
        print(json.dumps(run(args.support_review),ensure_ascii=False));return
    if args.task_session:
        from task_owner_host import run
        print(json.dumps(run(args.task_session),ensure_ascii=False));return
    STATE.mkdir(parents=True, exist_ok=True)
    if args.check or args.probe_mcp:
        print(json.dumps(protocol_probe() if args.probe_mcp else environment(), ensure_ascii=False, indent=2))
        return
    import tkinter as tk
    existing = next((w for w in native_windows() if w['title'] == TITLE), None)
    if existing:
        raise_window(existing); return
    root = tk.Tk()
    hub = Hub(root)
    if args.prepare:
        def prepare_when_idle():
            if hub.busy:
                root.after(200, prepare_when_idle)
            else:
                hub.prepare()
        root.after(200, prepare_when_idle)
    root.mainloop()


if __name__ == '__main__':
    try:
        main()
    except Exception:
        import traceback
        STATE.mkdir(parents=True, exist_ok=True)
        (STATE/'startup-error.txt').write_text(traceback.format_exc(), encoding='utf-8')
        if '--check' in sys.argv or '--probe-mcp' in sys.argv or '--task-session' in sys.argv or '--support-review' in sys.argv:
            raise
        ctypes.windll.user32.MessageBoxW(0, '启动失败，请查看 launcher_state/startup-error.txt', TITLE, 0x10)
