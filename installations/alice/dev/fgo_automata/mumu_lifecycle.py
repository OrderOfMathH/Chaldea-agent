"""Bounded JP app lifecycle using installed MuMu Manager's inspected CLI.

Does not reuse BBC native handles across app restart. Application readiness is
distinct from battle checkpoint verification. Python 3.6 compatible.
"""
import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import tempfile
import threading
import time
import uuid

PACKAGE = 'com.aniplex.fategrandorder'
MANAGER_WAIT_DIAGNOSTICS = False  # Opt-in host diagnostics must not delay normal command deadlines.
MANAGER_WAIT_RECEIPTS = []
# A hidden real console keeps the console-subsystem Manager's startup/exit
# contract intact. The old no-console path remains an explicit diagnostic,
# never an automatic retry after an ambiguous command.
MANAGER_CONSOLE_MODE = 'hidden_new_console' if os.name=='nt' else 'no_window'

def manager_process_options(mode):
    if mode=='no_window':return dict(creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    if mode!='hidden_new_console' or os.name!='nt':raise ValueError('manager_console_mode_unsupported')
    info=subprocess.STARTUPINFO();info.dwFlags|=subprocess.STARTF_USESHOWWINDOW;info.wShowWindow=subprocess.SW_HIDE
    return dict(creationflags=subprocess.CREATE_NEW_CONSOLE,startupinfo=info)


def command_diagnostic(record=None):
    record={} if record is None else record
    record.update(time_basis='python_monotonic_command_relative_ms_not_windows_clock',
        process_create_started_ms=None,process_create_completed_ms=None,
        stdout_first_observed_ms=None,stderr_first_observed_ms=None,
        wrapper_exit_observed_ms=None,command_returned_ms=None,command_failed_ms=None,
        exit_code=None)
    return record,time.monotonic()


def observe_output(record,origin,sizes):
    # First positive buffer/file observation, NOT the child's exact write time.
    observed=(time.monotonic()-origin)*1000
    for stream,size in zip(('stdout','stderr'),sizes):
        key=stream+'_first_observed_ms'
        if size and record[key] is None:record[key]=observed


def diagnostic_wait(proc,out,err,timeout,record,origin):
    """Same process wait/deadline; observe host children, never accept partial IO."""
    import sys
    started=time.monotonic();deadline=started+timeout;last=(-1,-1);samples=[];diagnostic=None
    record.update(pid=proc.pid,ppid=os.getpid(),timeout_seconds=timeout,wait_kind='wrapper_process_handle',
        wait_started_ms=(started-origin)*1000,
        stdout_timing_kind='50ms_size_poll_upper_bounds_not_exact_byte_times',samples=samples,
        poll_precision='50ms_wait_target_only_scheduling_and_helper_can_delay_observation',
        console_mode=getattr(proc,'_automata_console_mode',None))
    try:
        while True:
            now=time.monotonic();sizes=(os.fstat(out.fileno()).st_size,os.fstat(err.fileno()).st_size)
            if sizes!=last:
                samples.append(dict(elapsed_ms=(now-started)*1000,stdout_bytes=sizes[0],stderr_bytes=sizes[1]));last=sizes
                observe_output(record,origin,sizes)
            code=proc.poll()
            if code is not None:
                record['exit_code']=code
                record['wrapper_exit_observed_ms']=(time.monotonic()-origin)*1000
                return code
            left=deadline-now
            if left<=0:
                record['exit_code_before_timeout']=None
                failure=subprocess.TimeoutExpired(proc.args,timeout)
                failure.host_wait_diagnostic=record
                raise failure
            if diagnostic is None and timeout>=2 and now-started>=timeout-1:
                diagnostic={}
                try:
                    helper=str(Path(__file__).with_name('host_wait_diagnostic.py'))
                    # Windows venv python.exe is a launcher with a child; use
                    # the same underlying interpreter plus its exact module
                    # search path so timeout terminates the WCT worker itself.
                    code='import sys,runpy;sys.path[:]=%r;sys.argv=[%r,%r,%r];runpy.run_path(%r,run_name="__main__")' % (sys.path,helper,str(proc.pid),str(os.getpid()),helper)
                    result=subprocess.run([getattr(sys,'_base_executable',sys.executable),'-c',code],
                        stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                        timeout=min(.65,left),creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
                    diagnostic.update(returncode=result.returncode,stdout=result.stdout.decode('utf8','replace'),stderr=result.stderr.decode('utf8','replace'))
                except subprocess.TimeoutExpired as exc:
                    diagnostic.update(status='bounded_helper_timeout',stdout=(exc.output or b'').decode('utf8','replace'))
                record['host_process_diagnostic']=diagnostic
                continue
            try:proc.wait(timeout=min(.05,left))
            except subprocess.TimeoutExpired:pass
    finally:
        record['elapsed_ms']=(time.monotonic()-started)*1000
        MANAGER_WAIT_RECEIPTS.append(record)


def file_command(args, timeout, diagnostic=None, started=None):
    """Wait for the wrapper itself, independent of inherited pipe handles.

    MuMuManager can leave a descendant holding its stdout pipe after exiting.
    File capture still requires an actual zero wrapper exit, never a partial
    boot ID at timeout. ADB binary screenshots retain their original PIPE path.
    """
    if started is None:diagnostic,started=command_diagnostic(diagnostic)
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        diagnostic['process_create_started_ms']=(time.monotonic()-started)*1000
        proc = subprocess.Popen([str(x) for x in args], stdin=subprocess.DEVNULL,
            stdout=out, stderr=err, **manager_process_options(MANAGER_CONSOLE_MODE))
        diagnostic.update(process_create_completed_ms=(time.monotonic()-started)*1000,pid=proc.pid)
        proc._automata_console_mode=MANAGER_CONSOLE_MODE
        try:
            code = diagnostic_wait(proc,out,err,timeout,diagnostic,started) if MANAGER_WAIT_DIAGNOSTICS else proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired as original:
            proc.kill()
            proc.wait(timeout=1)
            out.seek(0); err.seek(0)
            failure=subprocess.TimeoutExpired(args, timeout, output=out.read(), stderr=err.read())
            diagnostic['exit_code_after_termination']=proc.returncode
            observe_output(diagnostic,started,(len(failure.output),len(failure.stderr)))
            failure.host_wait_diagnostic=diagnostic
            raise failure
        out.seek(0); err.seek(0)
        result=subprocess.CompletedProcess(args, code, out.read(), err.read())
        if diagnostic['wrapper_exit_observed_ms'] is None:
            diagnostic.update(wrapper_exit_observed_ms=(time.monotonic()-started)*1000,exit_code=code,
                stdout_timing_kind='final_file_read_only_diagnostic_poll_disabled')
        observe_output(diagnostic,started,(len(result.stdout),len(result.stderr)))
        result.host_wait_diagnostic=diagnostic
        return result


def command(args, timeout=15, diagnostic=None):
    # All leaves are noninteractive. Do not inherit launcher/IPC stdin: native
    # wrappers may wait for an inherited input handle even after guest output.
    # This is not an acceptance bypass; exit code and bounded timeout still apply.
    record,started=command_diagnostic(diagnostic)
    try:
        if Path(str(args[0])).name.casefold() == 'mumumanager.exe':
            result = file_command(args, timeout, record, started)
        else:
            # Same PIPE/communicate/kill/drain contract as subprocess.run. No
            # output polling thread or new transport. PIPE growth while waiting
            # remains unknown; returned buffers give only a coarse upper bound.
            record.update(wait_kind='pipe_communicate',
                stdout_timing_kind='communicate_return_only_no_growth_poll',
                process_create_started_ms=(time.monotonic()-started)*1000)
            with subprocess.Popen([str(x) for x in args],stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                    creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)) as proc:
                record.update(process_create_completed_ms=(time.monotonic()-started)*1000,pid=proc.pid)
                try:
                    stdout,stderr=proc.communicate(timeout=timeout)
                except subprocess.TimeoutExpired as exc:
                    # Partial TimeoutExpired output is not a successful result.
                    observe_output(record,started,(len(exc.output or b''),len(exc.stderr or b'')))
                    code=proc.poll();record['exit_code_before_timeout']=code
                    if code is not None:
                        record.update(exit_code=code,wrapper_exit_observed_ms=(time.monotonic()-started)*1000)
                    proc.kill()
                    if os.name=='nt':exc.stdout,exc.stderr=proc.communicate()
                    else:proc.wait()
                    record['exit_code_after_termination']=proc.returncode
                    observe_output(record,started,(len(exc.output or b''),len(exc.stderr or b'')))
                    raise
                except BaseException:
                    proc.kill()
                    raise
                record.update(exit_code=proc.returncode,wrapper_exit_observed_ms=(time.monotonic()-started)*1000)
                observe_output(record,started,(len(stdout),len(stderr)))
                result=subprocess.CompletedProcess(args,proc.returncode,stdout,stderr)
        if result.returncode:
            raise RuntimeError('Command failed (%d): %s' %
                               (result.returncode, result.stderr.decode('utf-8', 'replace')[:600]))
    except Exception as exc:
        record['command_failed_ms']=(time.monotonic()-started)*1000
        exc.host_wait_diagnostic=record
        raise
    record['command_returned_ms']=(time.monotonic()-started)*1000
    return result.stdout


class MuMuLifecycle:
    def __init__(self, install, instance=0, runner=command):
        if type(instance) is not int or instance < 0:
            raise ValueError('Explicit nonnegative instance index required')
        self.install, self.instance, self.runner = Path(install), instance, runner
        self.manager = self.install / 'nx_main/MuMuManager.exe'
        self.adb = self.install / 'nx_main/adb.exe'
        self.serial = None
        self.identity = None

    def info(self):
        return self.accept_info(self.runner([self.manager, 'info', '-v', 'all']))

    def accept_info(self, raw):
        """Validate a completed same-owner Manager query; never partial output."""
        data = json.loads(raw.decode('utf-8-sig'))
        item = data.get(str(self.instance))
        if not item or item.get('is_android_started') is not True or item.get('error_code', 0):
            raise RuntimeError('Selected MuMu instance is not ready; no other instance selected')
        if item.get('adb_host_ip') != '127.0.0.1' or type(item.get('adb_port')) is not int:
            raise RuntimeError('Unexpected local ADB endpoint')
        # launch_time is an increasing elapsed duration in this MuMu version.
        identity = (str(item['index']), item.get('pid'), item.get('created_timestamp'))
        if self.identity is not None and identity != self.identity:
            raise RuntimeError('MuMu instance changed during operation')
        self.identity = identity
        self.serial = '127.0.0.1:%d' % item['adb_port']
        return item

    def shell(self, *args):
        if not self.serial:
            raise RuntimeError('Discover instance first')
        return self.runner([self.adb, '-s', self.serial, 'shell'] + list(args)).decode('utf-8', 'replace')

    def connect(self, info=None):
        # DeviceSession may pass the query it just validated under its mutex.
        if info is None:info = self.info()
        self.runner([self.adb, 'connect', self.serial])
        if self.runner([self.adb, '-s', self.serial, 'get-state']).strip() != b'device':
            raise RuntimeError('ADB reconnection not ready')
        if self.shell('am', 'get-current-user').strip() != '0':
            raise RuntimeError('Only Android main user 0 is supported')
        packages = self.shell('pm', 'list', 'packages', '--user', '0', PACKAGE).splitlines()
        if 'package:' + PACKAGE not in [x.strip() for x in packages]:
            raise RuntimeError('FGO JP main application not installed')
        return info

    def state(self):
        self.info()
        # ps has a successful empty match when the app is absent (pidof exits 1).
        processes = self.shell('ps', '-A', '-o', 'PID,NAME')
        pids = [row.split()[0] for row in processes.splitlines()
                if len(row.split()) == 2 and row.split()[1] == PACKAGE]
        activities = self.shell('dumpsys', 'activity', 'activities')
        focus = re.findall(r'mCurrentFocus=Window\{[^\n]*\bu0\s+([^\s/}]+)/', activities)
        return dict(pids=pids, foreground_package=focus[-1] if focus else None,
                    instance=self.instance, serial=self.serial, package=PACKAGE)

    def app(self, action, before_dispatch=None):
        if action not in ('close', 'launch'):
            raise ValueError('Unsupported lifecycle action')
        self.info()
        if before_dispatch is not None:
            before_dispatch()
        raw = self.runner([self.manager, 'control', '-v', str(self.instance),
                           'app', action, '-pkg', PACKAGE]).decode('utf-8-sig', 'replace')
        result = json.loads(raw)
        if result.get('errcode') != 0:
            raise RuntimeError('MuMu app command rejected: ' + raw[:600])
        return result

    def capture(self):
        self.info()
        data = self.runner([self.adb, '-s', self.serial, 'exec-out', 'screencap', '-p'])
        if not data.startswith(b'\x89PNG\r\n\x1a\n') or len(data) < 24:
            raise RuntimeError('Invalid fresh screenshot')
        return data, list(struct.unpack('>II', data[16:24]))


class LifecycleSession:
    def __init__(self, root, adapter, mode='inspect', cancel=None, launch_timeout=90):
        if mode not in ('inspect', 'open', 'close', 'restart'):
            raise ValueError('Invalid lifecycle mode')
        self.root, self.adapter, self.mode = Path(root), adapter, mode
        self.cancel = cancel if cancel is not None else threading.Event()
        self.launch_timeout = launch_timeout
        self.directory = self.root / 'runs' / (datetime.datetime.now().strftime('%Y%m%d-%H%M%S-') + uuid.uuid4().hex[:8])
        self.directory.mkdir(parents=True)
        self.result = None

    def log(self, event, **fields):
        record = dict(event=event, time=datetime.datetime.now().astimezone().isoformat(),
                      monotonic_ms=time.monotonic()*1000, **fields)
        with (self.directory / 'events.jsonl').open('a', encoding='utf-8') as f:
            f.write(json.dumps(record, ensure_ascii=False) + '\n'); f.flush(); os.fsync(f.fileno())

    def check(self):
        if self.cancel.is_set() or (self.directory / 'STOP').exists():
            raise RuntimeError('Stopped; app state retained, no automatic replay')

    def screenshot(self, name):
        self.check()
        data, size = self.adapter.capture()
        (self.directory / name).write_bytes(data)
        self.log('screenshot', path=name, resolution=size, sha256=hashlib.sha256(data).hexdigest())

    def wait_state(self, predicate, timeout):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            self.check(); state = self.adapter.state()
            self.last_state_observed_ms = time.monotonic()*1000
            self.log('state_poll', state=state, observed_ms=self.last_state_observed_ms)
            if predicate(state):
                self.log('state_verified', state=state); return state
            self.cancel.wait(0.5)
        raise RuntimeError('State verification timeout; no automatic redispatch')

    def run(self):
        lock, attempts = None, []
        result = dict(mode=self.mode, outcome='failed', battle_restored=False,
                      sl_skill_count=0, app_actions=attempts)
        try:
            lock = os.open(str(self.root / 'probe.lock'), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(lock, json.dumps({'pid': os.getpid(), 'run': self.directory.name}).encode('utf-8'))
            self.check(); self.log('connected', info=self.adapter.connect())
            before = self.adapter.state(); self.log('before', state=before)
            self.screenshot('before.png')
            if self.mode in ('close','restart') and before['pids']:
                self.check(); requested = time.monotonic()*1000
                self.log('intent', action='close', requested_ms=requested); attempts.append('close')
                dispatch = []
                def before_close():
                    self.check()
                    self.log('dispatch_prepared', action='close')
                    self.check(); dispatch.append(time.monotonic()*1000)
                value = self.adapter.app('close', before_dispatch=before_close)
                returned = time.monotonic()*1000
                self.log('command_return', action='close', value=value,
                         requested_ms=requested, dispatch_ms=dispatch[0], returned_ms=returned)
                self.wait_state(lambda s: not s['pids'], 12)
                result['close_timing'] = dict(requested_ms=requested, dispatch_ms=dispatch[0],
                    command_return_ms=returned, first_absent_observed_ms=self.last_state_observed_ms,
                    request_to_dispatch_ms=dispatch[0]-requested,
                    request_to_absence_upper_bound_ms=self.last_state_observed_ms-requested,
                    exact_process_exit_ms=None)
            if self.mode in ('open','restart'):
                self.check()
                state = self.adapter.state()
                if not state['pids'] or state['foreground_package'] != PACKAGE:
                    self.log('intent', action='launch'); attempts.append('launch')
                    self.log('command_return', action='launch', value=self.adapter.app('launch'))
                # Re-discover endpoint; never keep a BBC native display/handle cache.
                self.check(); self.log('reconnected', info=self.adapter.connect())
                self.wait_state(lambda s: bool(s['pids']) and s['foreground_package'] == PACKAGE,
                                self.launch_timeout)
            self.screenshot('after.png')
            result['outcome'] = ('inspected' if self.mode == 'inspect' else
                ('app_closed_battle_unverified' if self.mode == 'close' else 'app_ready_battle_unverified'))
        except Exception as exc:
            result['error'] = str(exc); self.log('error', error=str(exc))
        finally:
            if lock is not None:
                os.close(lock); (self.root / 'probe.lock').unlink()
            self.result = result
            self.log('finished', **result)
            (self.directory / 'result.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
        return result
