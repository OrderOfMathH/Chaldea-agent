"""Independent MuMu/ADB session. No BBC imports, assets or fallback.

Display parsing and ADB leaf structure adapted from mash (MIT); see
docs/STANDALONE_DEVICE01_2026-10-27.md and third_party/mash-LICENSE.txt.
This is a device resource owner, not a second battle/task state machine.
"""
from copy import deepcopy
from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor
import ctypes
import hashlib
import json
import math
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
import threading
import time
import uuid
import zlib

from execution_owner import DeviceLease
from mumu_lifecycle import MuMuLifecycle, PACKAGE, command

APP = Path(__file__).resolve().parent


class DeviceError(RuntimeError):
    def __init__(self, code, detail=None, uncertain=False):
        self.code, self.detail, self.uncertain = code, detail, uncertain
        super().__init__(code)

    def receipt(self):
        return dict(status='blocked', error=self.code, detail=self.detail,
                    uncertain=self.uncertain, retry_allowed=False)


def clock():
    # The existing 06 clock, in milliseconds, not the legacy Unix-second frame.
    bridge = str(APP.parent/'codex_bridge')
    if bridge not in sys.path:
        sys.path.insert(0, bridge)
    from clock_contract import read_clock
    value = read_clock()
    if value.get('error') or value.get('now_ms') is None:
        raise DeviceError('boot_clock_unavailable')
    return value


def bbc_processes(_api=None):
    """Fresh Toolhelp snapshot, not a cached list or a PowerShell subprocess.

    Explicit W API/ULONG_PTR per Microsoft tlhelp32. Enumeration errors are
    NOT an empty process list. _api is an offline test seam only.
    """
    if os.name != 'nt':
        raise DeviceError('platform_unsupported')
    from ctypes import wintypes as w
    class Entry(ctypes.Structure):
        _fields_ = [('dwSize', w.DWORD), ('cntUsage', w.DWORD),
            ('th32ProcessID', w.DWORD), ('th32DefaultHeapID', ctypes.c_size_t),
            ('th32ModuleID', w.DWORD), ('cntThreads', w.DWORD),
            ('th32ParentProcessID', w.DWORD), ('pcPriClassBase', w.LONG),
            ('dwFlags', w.DWORD), ('szExeFile', w.WCHAR * 260)]
    api = _api or ctypes.WinDLL('kernel32', use_last_error=True)
    if _api is None:
        for name, args, result in [
            ('CreateToolhelp32Snapshot', [w.DWORD, w.DWORD], w.HANDLE),
            ('Process32FirstW', [w.HANDLE, ctypes.POINTER(Entry)], w.BOOL),
            ('Process32NextW', [w.HANDLE, ctypes.POINTER(Entry)], w.BOOL),
            ('CloseHandle', [w.HANDLE], w.BOOL)]:
            fn = getattr(api, name); fn.argtypes = args; fn.restype = result
    handle = api.CreateToolhelp32Snapshot(2, 0)  # TH32CS_SNAPPROCESS
    if handle in (None, 0, ctypes.c_void_p(-1).value):
        raise DeviceError('host_process_query_failed', ctypes.get_last_error())
    result = []
    try:
        entry = Entry(); entry.dwSize = ctypes.sizeof(entry)
        ok = api.Process32FirstW(handle, ctypes.byref(entry))
        if not ok:  # A host snapshot cannot be empty; fail even on NO_MORE_FILES.
            raise DeviceError('host_process_query_failed', ctypes.get_last_error())
        while ok:
            if entry.szExeFile.casefold() == 'bbchannel.exe':
                result.append(int(entry.th32ProcessID))
            ok = api.Process32NextW(handle, ctypes.byref(entry))
        if ctypes.get_last_error() != 18:  # ERROR_NO_MORE_FILES only
            raise DeviceError('host_process_query_failed', ctypes.get_last_error())
    finally:
        if not api.CloseHandle(handle):
            raise DeviceError('host_process_snapshot_close_failed', ctypes.get_last_error())
    return result


BINDING_SECTIONS = (
    ('boot_before', 'cat /proc/sys/kernel/random/boot_id'),
    ('activities', 'dumpsys activity activities'),
    ('displays', 'dumpsys display'),
    ('processes', 'ps -A -o PID,NAME'),
    ('boot_after', 'cat /proc/sys/kernel/random/boot_id'))


def binding_script(nonce):
    if not re.fullmatch('[0-9a-f]{32}', nonce):
        raise DeviceError('invalid_binding_nonce')
    # Fixed read-only commands, no paths/expressions supplied by a caller.
    return '\n'.join("printf '%s\\n' '__AUTOMATA_%s_%s_BEGIN'; %s; rc=$?; "
        "printf '\\n%%s %%s\\n' '__AUTOMATA_%s_%s_END' \"$rc\"" %
        ('%s', nonce, name, cmd, nonce, name) for name, cmd in BINDING_SECTIONS)


def parse_binding_bundle(raw, nonce):
    try:
        text = raw.decode('utf-8', 'strict').replace('\r\n', '\n')
    except UnicodeError as exc:
        raise DeviceError('binding_bundle_invalid_encoding') from exc
    parts, pos = {}, 0
    for name, _ in BINDING_SECTIONS:
        begin = '__AUTOMATA_%s_%s_BEGIN\n' % (nonce, name)
        end = '\n__AUTOMATA_%s_%s_END ' % (nonce, name)
        if not text.startswith(begin, pos):
            raise DeviceError('binding_bundle_framing_failed', name)
        pos += len(begin); boundary = text.find(end, pos)
        if boundary < pos:
            raise DeviceError('binding_bundle_framing_failed', name)
        parts[name] = text[pos:boundary]
        stop = text.find('\n', boundary + len(end))
        if stop < 0 or text[boundary+len(end):stop] != '0':
            raise DeviceError('binding_bundle_command_failed', name)
        pos = stop + 1
    if pos != len(text) or any('__AUTOMATA_'+nonce in v for v in parts.values()):
        raise DeviceError('binding_bundle_framing_failed')
    if boot_id(parts['boot_before']) != boot_id(parts['boot_after']):
        raise DeviceError('android_boot_changed_during_query')
    return parts


def boot_id(raw):
    matches = re.findall(r'(?im)^\s*([0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})\s*$', raw)
    if len(matches) != 1:
        raise DeviceError('android_boot_unknown')
    return matches[0].lower()


def physical_displays(raw):
    """mash adb/display.rs mapping; logical and physical namespaces differ."""
    result, current = {}, None
    for line in raw.splitlines():
        line = line.strip()
        found = re.fullmatch(r'Display (\d+):', line)
        if found:
            current = int(found[1])
        if current is None:
            continue
        if line.startswith(('mPrimaryDisplayDevice=', 'mBaseDisplayInfo=')):
            found = re.search(r'(?:\(local:|uniqueId "local:)(\d+)', line)
            if found:
                value = int(found[1])
                if current in result and result[current] != value:
                    raise DeviceError('display_mapping_ambiguous')
                result[current] = value
    return result


def app_display(raw):
    """Only explicit resumed FGO activity within an Android display section."""
    current, found = None, set()
    for line in raw.splitlines():
        section = re.search(r'^\s*Display #(\d+)', line)
        if section:
            current = int(section[1])
        # Bare "ResumedActivity:" is a GLOBAL summary after the final display;
        # attributing it to the preceding section can select a different app.
        if current is not None and re.search(r'\b(?:mResumedActivity|topResumedActivity)\s*[:=]', line) and PACKAGE+'/' in line:
            found.add(current)
    return next(iter(found)) if len(found) == 1 else None


def capabilities(backend='mumu_adb'):
    supported = backend == 'mumu_adb'
    return dict(schema='automata-device-capabilities-1', backend=backend,
        status='available' if supported else 'unsupported',
        error=None if supported else 'backend_not_implemented',
        enumerate=supported, persistent_readonly_session=supported,
        original_png=supported, input_leaf_implemented=['tap', 'swipe'] if supported else [],
        input_accepted=False, input_enabled=False, production_ready=False,
        native_v2_journal=supported, visual_verified=False,
        supervised_trial='original_owned_runtime_only' if supported else None,
        unsupported=['key', 'app_close', 'app_launch', 'native_touch', 'bbc_compat'],
        bbc_required=False, automatic_retry=False)


def png_size(data):
    """Validate complete original PNG framing/CRC without transcoding it."""
    if not data.startswith(b'\x89PNG\r\n\x1a\n'):
        raise DeviceError('invalid_original_png')
    offset, size, image_data, ended = 8, None, False, False
    while offset+12 <= len(data):
        length = struct.unpack('>I', data[offset:offset+4])[0]
        chunk = data[offset+4:offset+8]; end = offset+12+length
        if end > len(data): raise DeviceError('truncated_original_png')
        body = memoryview(data)[offset+8:end-4]
        if zlib.crc32(body, zlib.crc32(chunk)) & 0xffffffff != struct.unpack('>I',data[end-4:end])[0]:
            raise DeviceError('original_png_crc_mismatch')
        if offset == 8:
            if chunk != b'IHDR' or length != 13: raise DeviceError('invalid_png_header')
            size = list(struct.unpack('>II',body[:8]))
        if chunk == b'IDAT': image_data = True
        offset = end
        if chunk == b'IEND':
            ended = length == 0 and end == len(data)
            break
    if not size or not image_data or not ended: raise DeviceError('incomplete_original_png')
    if not all(0 < x <= 8192 for x in size): raise DeviceError('invalid_resolution')
    return size


class DeviceSession:
    """Hold the original probe.lock until disconnect; one-shot lifecycle.

    runner/conflicts/clock_source/lease_root are dependency-injection seams for
    offline tests. Production uses installed MuMu and the original lock root.
    """
    def __init__(self, config, evidence, owner_id, *, runner=command,
                 conflicts=bbc_processes, clock_source=clock, lease_root=None):
        self.config = deepcopy(config)
        encoding=config.get('capture_encoding','png_v1')
        self.capture_encoding={'adb_png':'png_v1','adb_raw_rgba_v1':'raw_rgba_v1','adb_raw_gzip_v1':'raw_gzip_v1',
            'mumu_native_rgba_v1':'native_rgba_v1'}.get(encoding,encoding)
        if self.capture_encoding not in ('png_v1','raw_rgba_v1','raw_gzip_v1','native_rgba_v1'):
            raise DeviceError('capture_encoding_unsupported')
        if self.capture_encoding in ('raw_rgba_v1','raw_gzip_v1','native_rgba_v1'):
            from owned_raw_capture import prepare
            prepare()
        self.binding_query = config.get('binding_query', 'serial_v1')
        if self.binding_query not in ('serial_v1', 'bundled_v1','bundled_host_vm_v1'):
            raise DeviceError('unsupported_binding_query')
        self.command_timeout = config.get('command_timeout_seconds', 5)
        if type(self.command_timeout) not in (int, float) or not 1 <= self.command_timeout <= 15:
            raise DeviceError('invalid_command_timeout')
        backend = config.get('backend', 'mumu_adb')
        if backend != 'mumu_adb':
            raise DeviceError('backend_not_implemented', capabilities(backend))
        if type(config.get('instance')) is not int or config['instance'] < 0:
            raise DeviceError('explicit_instance_required')
        install = Path(config.get('install', ''))
        if not install.is_absolute():
            raise DeviceError('absolute_install_required')
        for name in ('adb.exe', 'MuMuManager.exe'):
            if not (install/'nx_main'/name).is_file():
                raise DeviceError('mumu_binary_missing', name)
        if config.get('display_id') is not None and (type(config['display_id']) is not int or config['display_id'] < 0):
            raise DeviceError('invalid_display_id')
        self.directory = Path(evidence)
        self.directory.mkdir(parents=True, exist_ok=False)
        self.owner_id, self.session_id = owner_id, uuid.uuid4().hex
        self.cancel = threading.Event()
        self.mutex = threading.RLock()
        self._command_journal_lock = threading.RLock()
        self.runner, self.conflicts, self.clock = runner, conflicts, clock_source
        self.lease_root = lease_root
        self.lease = None
        self.phase = 'new'
        self.adapter = MuMuLifecycle(install, config['instance'], runner=self._command)
        self.binding = None
        self.last_frame = None
        self.capture_generation = 0
        self.input_pending = False
        self.resolution = None
        self.command_sequence = 0
        self.cleanup_errors = []
        self.runtime_holder = None
        self.lifecycle_generation = 0
        self.lifecycle_pending = False
        self._next_dispatch_receipt = None
        self._capture_profile = None
        self.last_capture_profile = None
        self._capture_probe_deadline = deepcopy(config.get('session_deadline'))
        self._native_capture = None

    @contextmanager
    def _span(self, name, **fields):
        """Same 06 host/boot/domain ms; nested spans must not be summed."""
        profile = self._capture_profile
        if profile is None:
            yield
            return
        begin = self.clock(); outcome = 'completed'
        try:
            yield
        except BaseException:
            outcome = 'failed'
            raise
        finally:
            end = self.clock()
            same = all(begin.get(k) == end.get(k) for k in ('host_id','boot_id','domain_id','unit'))
            valid = same and begin.get('unit') == 'ms' and end['now_ms'] >= begin['now_ms']
            profile['spans'].append(dict(name=name, started=begin, completed=end,
                elapsed_ms=end['now_ms']-begin['now_ms'] if valid else None,
                clock_valid=valid, outcome=outcome, **fields))
            if not valid:
                raise DeviceError('clock_domain_changed')

    def acquire(self):
        """Reserve the existing owner before enumeration or any device command."""
        with self.mutex:
            if self.phase != 'new':
                raise DeviceError('session_not_reopenable')
            conflict = self.conflicts()
            if conflict:
                raise DeviceError('external_bbc_owner', conflict)
            self.lease = DeviceLease(self.owner_id, self.session_id, self.clock(), 0, self.lease_root)
            try:
                self.lease.__enter__()
            except FileExistsError:
                raise DeviceError('device_lease_conflict')
            self.phase = 'leased'
            return self.status()

    def _log(self, event, **fields):
        with self._command_journal_lock, self._span('durable_log', event=event):
            record = dict(event=event, session_id=self.session_id, clock=self.clock(), **fields)
            with (self.directory/'events.jsonl').open('a', encoding='utf-8') as f:
                f.write(json.dumps(record, ensure_ascii=False)+'\n')
                f.flush(); os.fsync(f.fileno())

    @contextmanager
    def _input_log_batch(self):
        """One synchronous durability barrier for the existing input prefix.

        Caller holds session.mutex. Keep journal order across the trusted Store
        callback; STOP never takes either lock. No command is allowed inside.
        """
        with self._command_journal_lock:
            if getattr(self, '_input_log_batch_active', False):
                raise DeviceError('nested_input_log_batch')
            self._input_log_batch_active = True
            try:
                with (self.directory/'events.jsonl').open('a', encoding='utf-8') as f:
                    def record(event, **fields):
                        value = dict(event=event, session_id=self.session_id, clock=self.clock(), **fields)
                        f.write(json.dumps(value, ensure_ascii=False)+'\n')
                        # Publish line order even if a trusted callback uses _log.
                        # Durability, unlike buffer flushing, is batched below.
                        f.flush()
                    try:
                        yield record
                    finally:
                        f.flush(); os.fsync(f.fileno())
            except OSError:
                self.input_pending = True
                self.last_frame = None
                raise
            finally:
                self._input_log_batch_active = False

    def _check(self):
        if self.cancel.is_set() or (self.directory/'STOP').exists():
            self.cancel.set()
            self.last_frame = None
            raise DeviceError('stopped')
        if not self.lease or not self.lease.held():
            self.last_frame = None
            raise DeviceError('owner_lost')

    def _command(self, args, _receipt=None, _before_native=None):
        if getattr(self, '_local_pixel_thread', None) == threading.get_ident():
            raise DeviceError('local_pixel_analysis_cannot_command_device')
        with self._command_journal_lock:
            if getattr(self, '_input_log_batch_active', False):
                raise DeviceError('command_before_durable_input_batch')
        self._check()
        self._check_capture_deadline()
        # All ADB commands are bounded. No retries, no global disconnect/server kill.
        with self._command_journal_lock:
            self.command_sequence += 1
            seq = self.command_sequence
            if _receipt is not None: _receipt['sequence']=seq
            started = self.clock()
            self._log('command_requested', sequence=seq, argv=[str(x) for x in args])
        diagnostic={} if self.runner is command else None
        try:
            hook, self._next_dispatch_receipt = self._next_dispatch_receipt, None
            if hook: hook(seq)
            self._check()
            self._check_capture_deadline()  # durable logging may have consumed the budget
            with self._span('command_transport', sequence=seq):
                if _before_native: _before_native()
                if diagnostic is not None:
                    result = self.runner(args, timeout=self.command_timeout, diagnostic=diagnostic)
                else:
                    result = self.runner(args, timeout=self.command_timeout)
        except subprocess.TimeoutExpired as exc:
            # Timeout can mean no response, or output arrived but the process/
            # inherited pipe never finished. Preserve partial bytes separately;
            # never parse/promote them as a successful binding or process query.
            partial = {}
            for name, raw in (('stdout',exc.output),('stderr',exc.stderr)):
                if raw is None:
                    partial[name] = None
                    continue
                if isinstance(raw,str): raw=raw.encode('utf-8')
                path=self.directory/('command-'+str(seq)+'-timeout-'+name+'.bin')
                path.write_bytes(raw)
                partial[name]=dict(path=str(path.resolve()),bytes=len(raw),sha256=hashlib.sha256(raw).hexdigest())
            self._log('command_timeout', sequence=seq, requested=started,
                timeout_seconds=self.command_timeout,partial_output=partial,partial_is_success=False,
                host_wait_diagnostic=getattr(exc,'host_wait_diagnostic',None))
            raise DeviceError('device_command_timeout', dict(sequence=seq, argv=[str(x) for x in args])) from exc
        except Exception as exc:
            self._log('command_error', sequence=seq, detail=str(exc),
                host_wait_diagnostic=getattr(exc,'host_wait_diagnostic',diagnostic))
            raise
        with self._span('command_stdout_hash', sequence=seq):
            digest = hashlib.sha256(result).hexdigest()
        self._log('command_returned', sequence=seq, requested=started,
                  byte_count=len(result), sha256=digest,host_wait_diagnostic=diagnostic)
        self._check()  # discard results received after STOP/lease loss
        return result

    def _check_capture_deadline(self):
        if self._capture_probe_deadline is not None:
            now = self.clock()
            limit = self._capture_probe_deadline
            if not all(now.get(k) == limit.get(k) for k in ('host_id','boot_id','domain_id','unit')):
                raise DeviceError('clock_domain_changed')
            if now['now_ms'] + self.command_timeout * 1000 > limit['now_ms']:
                raise DeviceError('capture_probe_deadline_insufficient')

    def enumerate(self):
        with self.mutex:
            if self.phase == 'new':
                self.acquire()
            self._check()
            if self.conflicts():
                raise DeviceError('external_bbc_owner')
            return json.loads(self._command([self.adapter.manager, 'info', '-v', 'all']).decode('utf-8-sig'))

    def _host_vm_barrier(self, selector, *, parallel, label, conflict_guard=False):
        """Initial Manager selection; fresh host proof on every bound observation."""
        from host_vm_binding import observe
        a=self.adapter
        self._check();self._check_capture_deadline()
        with self._span('host_vm_'+label+'_barrier',parallel_readonly=parallel,
                manager_info_source='connection_binding_selector' if parallel else 'fresh_manager_cli'):
            if parallel:
                # The connection's Manager data only selects the same VM.
                # Re-read its processes, creation times, registered UUID,
                # config and TCP owner; no prior host proof is reused.
                fresh=deepcopy(selector)
                if conflict_guard:
                    with ThreadPoolExecutor(max_workers=2,thread_name_prefix='owner-host-proof') as pool:
                        proof_future=pool.submit(observe,a.install,a.instance,fresh)
                        conflict_future=pool.submit(self._guard_conflicts)
                        proof=proof_future.result();conflict_future.result()
                else:proof=observe(a.install,a.instance,fresh)
            else:
                if conflict_guard:self._guard_conflicts()
                fresh=selector if label=='before' else a.info()
                proof=observe(a.install,a.instance,fresh)
        self._check();self._check_capture_deadline()
        return fresh,proof

    def _observe_binding(self, expected_transition=False, process_receipt=None, expected_identity=None, *, conflict_guard=False):
        a = self.adapter
        parallel_info = self.binding_query == 'bundled_v1' and self.binding is not None and bool(a.serial)
        parallel_host = self.binding_query=='bundled_host_vm_v1' and self.binding is not None and bool(a.serial)
        selected_serial = a.serial
        info = None if parallel_info or parallel_host else a.info()
        if not parallel_info and not parallel_host and self.config.get('serial') is not None and self.config['serial'] != a.serial:
            raise DeviceError('serial_instance_mismatch')
        bundled = None;host_proof=None
        if self.binding_query=='bundled_host_vm_v1':
            # Explicit independent instance proof, never a timeout fallback.
            # Fresh OS/config snapshots bracket this exact direct-ADB batch.
            # Manager selects the connection; direct boot is sampled at both ends.
            from host_vm_binding import identity
            before_clock=self.clock()
            selector=self.binding['instance_info'] if parallel_host else info
            info,before=self._host_vm_barrier(selector,parallel=parallel_host,label='before',conflict_guard=conflict_guard)
            if self.config.get('serial') is not None and self.config['serial']!=a.serial:
                raise DeviceError('serial_instance_mismatch')
            nonce=uuid.uuid4().hex;receipt={}
            if process_receipt:process_receipt('process_query_started')
            if self._next_dispatch_receipt is not None:raise DeviceError('readonly_guard_has_pending_dispatch')
            with self._span('direct_binding_reads'):
                with ThreadPoolExecutor(max_workers=2,thread_name_prefix='owner-readonly') as pool:
                    state_future=pool.submit(self._command,[a.adb,'-s',a.serial,'get-state'])
                    bundle_future=pool.submit(self._command,[a.adb,'-s',a.serial,'exec-out','sh','-c',binding_script(nonce)],receipt)
                    state_raw=state_future.result();raw=bundle_future.result()
            info_after,after=self._host_vm_barrier(info,parallel=parallel_host,label='after')
            if before!=after or identity(before)!=identity(after) or a.serial!=before['serial']:
                raise DeviceError('host_vm_binding_changed_during_batch')
            if state_raw.strip()!=b'device':raise DeviceError('adb_disconnected')
            process_sequence=receipt['sequence']
            (self.directory/('binding-bundle-'+str(process_sequence)+'.txt')).write_bytes(raw)
            bundled=parse_binding_bundle(raw,nonce);boot=boot_id(bundled['boot_before']);manager_boot=None
            host_proof=dict(kind='bound_manager_selector_fresh_host_VM_TCP_chain' if parallel_host else 'fresh_manager_info_host_VM_TCP_chain',
                manager_info_source='connection_binding_selector_not_refreshed' if parallel_host else 'fresh_manager_cli',
                identity_sha256=identity(before),
                started=before_clock,completed=self.clock(),before=before,after=after,
                direct_boot_before=boot,direct_boot_after=boot_id(bundled['boot_after']),manager_boot=None,
                parallel_readonly_barriers=parallel_host,
                manager_boot_not_queried=True,no_timeout_fallback=True,process_sequence=process_sequence)
            proof_path=self.directory/('host-vm-proof-'+str(process_sequence)+'.json')
            proof_path.write_text(json.dumps(host_proof,ensure_ascii=False,sort_keys=True),encoding='utf8')
            self._log('host_vm_binding_verified',proof_path=str(proof_path),identity_sha256=identity(before))
            info=info_after
        elif self.binding_query == 'bundled_v1':
            nonce = uuid.uuid4().hex
            if process_receipt: process_receipt('process_query_started')
            # One same-owner exec-out transport. Boot is sampled both sides of
            # the read-only batch. No fallback/retry on unsupported shell/format.
            # AOSP exec-out escapes each argument after argv[1] itself. Passing
            # an already shell-quoted script would double-quote it into a name.
            # On an already-bound session Manager info overlaps the other three
            # fixed read-only legs on the LAST VERIFIED endpoint. Initial
            # discovery remains serial. All legs join and the endpoint must be
            # unchanged before publication or any input. No cached guard result.
            if self._next_dispatch_receipt is not None:
                raise DeviceError('readonly_guard_has_pending_dispatch')
            receipt={}
            manager_args=[a.manager,'adb','--vmindex',str(a.instance),
                '--cmd','exec-out cat /proc/sys/kernel/random/boot_id']
            # Initial Manager-to-ADB establishment is isolated from direct ADB
            # requests. A cold wrapper has emitted a UUID yet hung on exit
            # during concurrent connect reads. This is a bounded diagnostic
            # change, not acceptance of that partial response or a retry.
            # Bound guards keep all four fresh legs and their original join.
            manager_raw=None
            if not parallel_info:
                with self._span('initial_manager_boot_isolated'):
                    manager_raw=self._command(manager_args)
            with self._span('parallel_binding_reads'):
                with ThreadPoolExecutor(max_workers=4 if parallel_info else 3,thread_name_prefix='owner-readonly') as pool:
                    info_future=pool.submit(self._command,[a.manager,'info','-v','all']) if parallel_info else None
                    state_future=pool.submit(self._command,[a.adb,'-s',a.serial,'get-state'])
                    bundle_future=pool.submit(self._command,[a.adb,'-s',a.serial,'exec-out','sh','-c',binding_script(nonce)],receipt)
                    manager_future=pool.submit(self._command,manager_args) if parallel_info else None
                    # Executor joins even on errors. Never retry/replace a failed
                    # leg, nor publish the other legs as a complete observation.
                    state_raw=state_future.result()
                    raw=bundle_future.result()
                    if manager_future:manager_raw=manager_future.result()
                    info_raw=info_future.result() if info_future else None
            self._check()
            if parallel_info:
                info=a.accept_info(info_raw)
                if a.serial!=selected_serial or (self.config.get('serial') is not None and self.config['serial']!=a.serial):
                    raise DeviceError('serial_instance_mismatch')
            if state_raw.strip()!=b'device':raise DeviceError('adb_disconnected')
            process_sequence = receipt['sequence']
            # Retain this endpoint's raw response even if the independent
            # Manager boot query fails next. It is partial evidence, not binding.
            with self._span('binding_bundle_write'):
                (self.directory/('binding-bundle-'+str(process_sequence)+'.txt')).write_bytes(raw)
            bundled = parse_binding_bundle(raw, nonce)
            boot = boot_id(bundled['boot_before'])
            manager_boot=boot_id(manager_raw.decode('utf-8','replace'))
        else:
            if self._command([a.adb, '-s', a.serial, 'get-state']).strip() != b'device':
                raise DeviceError('adb_disconnected')
            boot = boot_id(a.shell('cat', '/proc/sys/kernel/random/boot_id'))
            manager_boot = boot_id(self._command([a.manager, 'adb', '--vmindex', str(a.instance),
                '--cmd', 'exec-out cat /proc/sys/kernel/random/boot_id']).decode('utf-8', 'replace'))
        # Verify Manager instance and selected TCP endpoint refer to the same boot.
        if host_proof is None and manager_boot != boot:
            raise DeviceError('serial_boot_mismatch')
        identity=dict(instance_identity=list(a.identity),serial=a.serial,android_boot_id=boot,package=PACKAGE)
        if expected_identity and any(identity[k]!=expected_identity[k] for k in identity):
            # A successful ps on a different boot must not become absence
            # evidence for the pre-close device binding.
            raise DeviceError('lifecycle_unexpected_device_change')
        if bundled is not None:
            activities, displays, processes = (bundled[k] for k in ('activities','displays','processes'))
        else:
            activities = a.shell('dumpsys', 'activity', 'activities')
            displays = a.shell('dumpsys', 'display')
            if process_receipt: process_receipt('process_query_started')
            processes = a.shell('ps', '-A', '-o', 'PID,NAME')
            process_sequence = self.command_sequence
        rows = [r.split() for r in processes.splitlines() if r.strip()]
        if not rows or rows[0] != ['PID', 'NAME'] or any(len(r) != 2 or not r[0].isdigit() for r in rows[1:]):
            raise DeviceError('process_query_parse_failed')
        pids = [pid for pid, name in rows[1:] if name == PACKAGE or name.startswith(PACKAGE+':')]
        if process_receipt and not pids:
            process_receipt('process_absent', query_success=True, pids=[],
                command_receipt_ref=str(self.directory/'events.jsonl')+'#'+str(process_sequence))
        logical = app_display(activities)
        requested = self.config.get('display_id')
        if not expected_transition and requested is not None and requested != logical:
            raise DeviceError('app_display_unconfirmed', dict(requested=requested, observed=logical))
        physical = physical_displays(displays).get(logical)
        with self._span('binding_artifacts'):
            for name, raw in [('activities', activities), ('displays', displays), ('processes', processes)]:
                (self.directory/(name+'.txt')).write_text(raw, encoding='utf-8')
        result=dict(instance=a.instance, serial=a.serial, instance_identity=list(a.identity),
            android_boot_id=boot, package=PACKAGE, app_pids=pids,
            foreground_package=PACKAGE if logical is not None and pids else None,
            logical_display_id=logical, physical_display_id=physical,
            instance_info=info)
        if host_proof is not None:
            # Keep the connection's established scheme identifier, including
            # existing battle receipts. The per-observation proof above states
            # the actual source and does not relabel old Manager data as fresh.
            scheme=self.binding['binding_proof_kind'] if parallel_host else host_proof['kind']
            result.update(host_vm_identity=host_proof['identity_sha256'],binding_proof_kind=scheme)
        return result

    def connect(self):
        with self.mutex:
            if self.phase not in ('new', 'leased'):
                raise DeviceError('session_not_reopenable')
            try:
                if self.phase == 'new':
                    self.acquire()
                self._check()
                if self.conflicts():
                    raise DeviceError('external_bbc_owner')
                info = self.adapter.info()
                if 'expected_created_timestamp' in self.config and (
                        str(info.get('index')) != str(self.config['instance']) or
                        info.get('created_timestamp') != self.config['expected_created_timestamp']):
                    raise DeviceError('s0_instance_creation_changed_before_connect')
                if self.config.get('serial') is not None and self.config['serial'] != self.adapter.serial:
                    raise DeviceError('serial_instance_mismatch')
                self.adapter.connect(info=info)
                self.binding = self._observe_binding()
                self.phase = 'connected'
                if self.capture_encoding=='native_rgba_v1':self._open_native_capture()
                self._log('connected', binding=self.binding, owner=self.lease.owner)
                return self.status()
            except Exception as exc:
                self.phase = 'faulted'
                self._log('connect_failed', error=str(exc))
                self.disconnect()
                raise

    def _guard_conflicts(self):
        with self._span('host_process_conflict_check'):
            if self.conflicts():raise DeviceError('external_bbc_owner')

    def _guard(self):
        self._check()
        if self.phase != 'connected':
            raise DeviceError('session_not_connected')
        parallel_conflicts=self.binding_query=='bundled_host_vm_v1' and self.binding is not None and bool(self.adapter.serial)
        if not parallel_conflicts:self._guard_conflicts()
        # A confirmed controlled launch may rebind the explicitly selected app
        # to a new display. Compare with that binding, not the original pin.
        with self._span('binding_observation', query_mode=self.binding_query):
            if parallel_conflicts:
                # The exact original conflict scan joins the before barrier,
                # before any direct ADB read. No conflict guard is omitted.
                observed=self._observe_binding(expected_transition=self.lifecycle_generation>0,conflict_guard=True)
            else:observed=self._observe_binding(expected_transition=self.lifecycle_generation>0)
        keys = ('instance_identity', 'serial', 'android_boot_id', 'package', 'app_pids',
                'foreground_package', 'logical_display_id', 'physical_display_id')
        if self.binding_query=='bundled_host_vm_v1':keys+=('host_vm_identity','binding_proof_kind')
        if any(observed[k] != self.binding[k] for k in keys):
            raise DeviceError('binding_changed_reconcile_required', observed)
        return observed

    def inspect(self):
        with self.mutex:
            try:
                value = self._guard()
                self._log('state_observed', binding=value)
                return dict(status='observed', binding=value, clock=self.clock(), valid_for_execution=False)
            except Exception as exc:
                self._fault(exc)
                raise

    def _fault(self, exc):
        self.last_frame = None
        self.release_frame_files()
        self.phase = 'faulted'
        self._log('fault', error=str(exc), reconcile_required=True)

    def _open_native_capture(self):
        self._check()
        if self._native_capture is None:
            from owned_native_capture import OwnedNativeCapture
            self._native_capture=OwnedNativeCapture(self)
        return self._native_capture

    def capture(self, timing=None, evidence_level='supervised_host', *, _local_pixels=None):
        with self.mutex:
            self.release_frame_files()
            if _local_pixels is not None and self.capture_encoding != 'native_rgba_v1':
                raise DeviceError('local_pixel_overlap_requires_native_capture')
            local_pixels = None
            profile = dict(schema='automata-capture-cost-1', binding_query=self.binding_query,
                session_id=self.session_id, owner_id=self.owner_id, spans=[],
                source='host_measured' if self.runner is command else 'synthetic_test_double',
                png_encoding_ms=None, adb_transfer_only_ms=None)
            self._capture_profile = profile
            try:
                requested = (timing.record('capture_requested', evidence_level=evidence_level)['clock']
                             if timing else self.clock())
                self._log('capture_requested')
                with self._span('capture_pre_guard'):
                    self._guard()
                b = self.binding
                if b['foreground_package'] != PACKAGE or b['physical_display_id'] is None:
                    raise DeviceError('app_display_unknown')
                started = (timing.record('capture_started', evidence_level=evidence_level)['clock']
                           if timing else self.clock())
                self._log('capture_started', generation=self.capture_generation)
                native_mode=self.capture_encoding=='native_rgba_v1'
                raw_mode=self.capture_encoding in ('raw_rgba_v1','raw_gzip_v1','native_rgba_v1')
                gzip_mode=self.capture_encoding=='raw_gzip_v1'
                if native_mode:
                    with self._span('native_capture_call_and_buffer_read'):
                        data,native_size,native_meta=self._open_native_capture().capture()
                elif gzip_mode:
                    from owned_raw_capture import gzip_script
                    args=[self.adapter.adb,'-s',b['serial'],'exec-out','sh','-c',gzip_script(b['physical_display_id'])]
                else:args=[self.adapter.adb, '-s', b['serial'], 'exec-out',
                    'screencap']+([] if raw_mode else ['-p'])+['-d', str(b['physical_display_id'])]
                if not native_mode:data = self._command(args)
                ended = (timing.record('capture_completed', evidence_level=evidence_level)['clock']
                         if timing else self.clock())
                provenance=None
                if raw_mode:
                    # Preserve the actual transport bytes even if decoding or
                    # the following identity guard fails. Never publish on error.
                    raw_path=Path(native_meta['raw_original_path']) if native_mode else self.directory/(self.session_id+'-raw-'+str(self.command_sequence)+'.raw')
                    compressed=None
                    if gzip_mode:
                        from owned_raw_capture import decompress
                        compressed=data;compressed_path=raw_path.with_suffix('.raw.gz')
                        with self._span('gzip_original_write'):compressed_path.write_bytes(compressed)
                        with self._span('gzip_validate_decode'):
                            try:data=decompress(compressed)
                            except ValueError as exc:raise DeviceError(str(exc)) from exc
                    if not native_mode:
                        with self._span('raw_original_write'):raw_path.write_bytes(data)
                    def post_guard():
                        with self._span('capture_post_guard'):return self._guard()
                    # Decode is local and cannot affect device identity. Start
                    # the FULL post-capture guard after actual transport EOF;
                    # join it before publication, even when decoding fails.
                    with ThreadPoolExecutor(max_workers=1) as pool:
                        guard_future=pool.submit(post_guard)
                        with self._span('raw_validate_decode_png_encode'):
                            try:
                                if native_mode:
                                    from owned_native_capture import encode
                                    data,provenance=encode(data,native_size);provenance.update(native_meta)
                                else:
                                    from owned_raw_capture import decode
                                    data,_,provenance=decode(data)
                            except ValueError as exc:raise DeviceError(str(exc)) from exc
                        if _local_pixels is not None:
                            # Local candidate work may overlap the FULL guard,
                            # but this path is not a published/accepted frame.
                            # The original reader sees the exact immutable PNG
                            # bytes later hashed and published by this capture.
                            candidate_id=self.session_id+'-'+str(self.capture_generation+1)
                            candidate_path=self.directory/(candidate_id+'.png')
                            candidate_path.write_bytes(data)
                            candidate_sha=hashlib.sha256(data).hexdigest()
                            available=self.clock()
                            self._local_pixel_thread=threading.get_ident()
                            source_proof=None
                            try:
                                with self._span('unpublished_local_pixel_analysis'):
                                    report=_local_pixels(str(candidate_path.resolve()),candidate_id)
                                probe=getattr(_local_pixels,'source_probe',None)
                                if probe is not None:
                                    # Pure byte verification over this capture,
                                    # still unpublished. Existing callbacks are
                                    # unchanged; no device/control API is added.
                                    source_frame=dict(frame_id=candidate_id,original_path=str(candidate_path.resolve()),
                                        sha256=candidate_sha,source='mumu_native_raw_lossless_png' if self.runner is command else 'synthetic_test_double',
                                        capture_encoding=self.capture_encoding,png_hash_domain=provenance['png_hash_domain'],
                                        capture_provenance=deepcopy(provenance),resolution=list(native_size),binding=deepcopy(b),
                                        capture_started=deepcopy(started),capture_completed=deepcopy(ended))
                                    with self._span('unpublished_native_source_verification'):
                                        source_proof=probe(source_frame)
                            finally:
                                self._local_pixel_thread=None
                            completed=self.clock()
                            if hashlib.sha256(candidate_path.read_bytes()).hexdigest()!=candidate_sha:
                                raise DeviceError('local_pixel_original_changed')
                            local_pixels=dict(frame_id=candidate_id,sha256=candidate_sha,
                                available_unpublished=available,recognition_completed=completed,
                                report=report,accepted=False,publication_pending_full_guard=True)
                            if source_proof is not None:local_pixels['source_proof']=source_proof
                            if self.runner is command and os.name=='nt':
                                from owned_frame_files import FrameFiles
                                sealed=dict(frame_id=candidate_id,original_path=str(candidate_path.resolve()),
                                    sha256=candidate_sha,capture_provenance=provenance)
                                # Seal/hash both exact originals while the full
                                # postguard is still pending. No publication;
                                # any guard failure closes this seal via _fault.
                                with self._span('frame_artifacts_seal_and_hash'):
                                    self._frame_files=FrameFiles(sealed)
                        guard_future.result()
                    provenance['raw_original_path']=str(raw_path.resolve())
                    if gzip_mode:
                        provenance.update(transport_encoding='gzip_level1_with_capture_exit_footer',
                            transport_original_path=str(compressed_path.resolve()),transport_sha256=hashlib.sha256(compressed).hexdigest(),
                            transport_bytes=len(compressed),raw_hash_domain='losslessly_decompressed_screencap_raw_without_exit_footer',
                            remote_capture_exit_status=0,raw_transport_original=False)
                with self._span('png_crc_framing'):
                    size = png_size(data)
                if not raw_mode:
                    with self._span('capture_post_guard'):
                        self._guard()  # capture lifecycle/identity did not change mid-flight
                if self.resolution and size != self.resolution:
                    raise DeviceError('resolution_changed_rebind_required')
                self.resolution = size
                self.capture_generation += 1
                frame_id = self.session_id+'-'+str(self.capture_generation)
                path = self.directory/(frame_id+'.png')
                with self._span('derived_png_write' if raw_mode else 'original_png_write'):
                    if getattr(self,'_frame_files',None) is None:path.write_bytes(data)
                with self._span('frame_sha256'):
                    digest = hashlib.sha256(data).hexdigest()
                frame = dict(schema='automata-device-frame-1', frame_id=frame_id,
                    device_session_id=self.session_id, capture_generation=self.capture_generation,
                    binding=deepcopy(b), resolution=size, original_path=str(path.resolve()),
                    sha256=digest, capture_started=started,
                    capture_requested=requested, lifecycle_generation=self.lifecycle_generation,
                    capture_completed=ended, published=self.clock(),
                    source='mumu_adb_original' if self.runner is command else 'synthetic_test_double', valid_for_execution=False,
                    scene=None, wave=None, turn=None, visual_verified=False)
                frame['capture_encoding']=self.capture_encoding
                if local_pixels is not None:
                    if local_pixels['frame_id']!=frame_id or local_pixels['sha256']!=digest:
                        raise DeviceError('local_pixel_frame_changed')
                    frame['local_pixel_analysis']=local_pixels
                frame['png_hash_domain']='original_png_bytes_sha256'
                if provenance:
                    frame['capture_provenance']=provenance
                    frame['png_hash_domain']=provenance['png_hash_domain']
                    if self.runner is command:frame['source']='mumu_native_raw_lossless_png' if native_mode else 'mumu_adb_raw_lossless_png'
                if self.runner is command and os.name=='nt':
                    # Immutable retained originals permit repeated semantic
                    # checks without rereading 20+ MB each time. Every STOP,
                    # owner, generation, clock and input guard still runs.
                    from owned_frame_files import FrameFiles
                    if getattr(self,'_frame_files',None) is None:
                        with self._span('frame_artifacts_seal_and_hash'):
                            self._frame_files=FrameFiles(frame)
                    elif self._frame_files.read(frame)!=data:raise DeviceError('early_frame_seal_changed')
                self._check()
                frame['published']=self.clock()  # after originals are sealed, never before their actual availability
                self.last_frame = frame
                self._check()  # STOP between the first check and assignment cannot resurrect a frame
                with self._span('frame_sidecar_write'):
                    (path.with_suffix('.json')).write_text(json.dumps(frame, ensure_ascii=False, indent=2), encoding='utf-8')
                self._log('capture_published', frame=frame)
                self._finish_capture_profile(profile)
                self._check()
                return deepcopy(frame)
            except Exception as exc:
                self._fault(exc)
                raise
            finally:
                if self._capture_profile is not None:
                    self._finish_capture_profile(profile)

    def release_frame_files(self):
        seal=getattr(self,'_frame_files',None)
        if seal:seal.close()
        self._frame_files=None

    def sealed_png(self,frame):
        self._check()
        seal=getattr(self,'_frame_files',None)
        return seal.read(frame) if seal else None

    def measure_input_guard(self, frame):
        """Read-only cost probe of the SAME guard used before input.

        No permit/intent/dispatch, no frame refresh or relaxed deadline.
        Caller may run its local pixel consumer before this method.
        """
        with self.mutex:
            self._check()
            if self.last_frame!=frame:raise DeviceError('guard_probe_current_frame_required')
            start=frame['capture_started'];began=self.clock()
            self._guard();end=self.clock()
            if any(start.get(k)!=end.get(k) for k in ('host_id','boot_id','domain_id','unit')):
                raise DeviceError('guard_probe_clock_mismatch')
            row=dict(frame_id=frame['frame_id'],guard_started=began,guard_completed=end,
                capture_to_guard_ms=end['now_ms']-start['now_ms'],guard_ms=end['now_ms']-began['now_ms'],
                fresh_at_guard=0<=end['now_ms']-start['now_ms']<=1500,input_dispatched=False)
            self._log('readonly_input_guard_measured',result=row)
            if not row['fresh_at_guard']:self.last_frame=None
            return row

    def _finish_capture_profile(self, profile):
        self._capture_profile = None
        self.last_capture_profile = deepcopy(profile)
        self.last_capture_profile['profile_receipt_started'] = self.clock()
        # The caller records readable AFTER this final durable logging cost.
        self._log('capture_cost_profile', profile=profile)
        self.last_capture_profile['profile_receipt_completed'] = self.clock()

    def capture_probe(self, scope):
        """04 bounded remeasurement on THIS already connected owner.

        Caller supplies a NEW explicit user authorization record bound to this
        session/lease and host clock. Not a production/input permission. No
        acquire/connect/reconnect/recognition/disconnect here, no automatic retry.
        """
        with self.mutex:
            self._check()
            if self.phase != 'connected':
                raise DeviceError('session_not_connected')
            now = self.clock()
            if not isinstance(scope, dict) or scope.get('schema') != 'automata-capture-probe-scope-1':
                raise DeviceError('fresh_capture_scope_required')
            expected = dict(owner_id=self.owner_id, session_id=self.session_id,
                lease_id=self.lease.owner['lease_id'], instance=self.binding['instance'])
            if any(scope.get(k) != v for k,v in expected.items()):
                raise DeviceError('capture_scope_owner_mismatch')
            if scope.get('binding') != self.binding:
                raise DeviceError('capture_scope_binding_mismatch')
            query_mode = scope.get('binding_query')
            encoding=scope.get('capture_encoding','png_v1')
            if {'adb_png':'png_v1','adb_raw_rgba_v1':'raw_rgba_v1','adb_raw_gzip_v1':'raw_gzip_v1',
                    'mumu_native_rgba_v1':'native_rgba_v1'}.get(encoding,encoding)!=self.capture_encoding:
                raise DeviceError('capture_scope_encoding_mismatch')
            if query_mode not in ('serial_v1','bundled_v1','bundled_host_vm_v1'):
                raise DeviceError('unsupported_binding_query')
            if 'bundled_host_vm_v1' in (query_mode,self.binding_query) and query_mode!=self.binding_query:
                raise DeviceError('capture_cannot_switch_instance_proof_mode')
            if (not isinstance(scope.get('user_authorization_ref'), str) or
                not scope['user_authorization_ref'].strip() or
                not re.fullmatch('[0-9a-f]{32}', str(scope.get('authorization_id', ''))) or
                scope.get('read_only') is not True or
                type(scope.get('game_actions')) is not int or scope['game_actions'] != 0 or
                type(scope.get('lifecycle_actions')) is not int or scope['lifecycle_actions'] != 0):
                raise DeviceError('invalid_capture_scope')
            issued, expiry = scope.get('issued'), scope.get('expires')
            if not isinstance(issued,dict) or not isinstance(expiry,dict) or any(
                t.get(k) != now.get(k) for t in (issued,expiry)
                for k in ('host_id','boot_id','domain_id','unit')) or now.get('unit') != 'ms':
                raise DeviceError('capture_scope_clock_mismatch')
            if (any(type(t.get('now_ms')) is not int for t in (issued,expiry,now)) or
                not issued['now_ms'] <= now['now_ms'] < expiry['now_ms'] or
                not 0 < expiry['now_ms']-issued['now_ms'] <= 60000 or
                type(scope.get('max_frames')) is not int or not 1 <= scope['max_frames'] <= 3):
                raise DeviceError('capture_scope_expired_or_unbounded')
            # Durable one-shot claim precedes all device work. A failed/STOP run
            # still consumes this diagnostic scope, never an attack attempt.
            claim = self.directory/('capture-probe-'+scope['authorization_id']+'.json')
            try:
                with claim.open('x', encoding='utf-8') as f:
                    json.dump(scope,f,ensure_ascii=False); f.flush(); os.fsync(f.fileno())
            except FileExistsError as exc:
                raise DeviceError('capture_scope_already_used') from exc
            result = dict(schema='automata-capture-probe-result-1', authorization=deepcopy(scope),
                frames=[], status='blocked', stop_reason=None, game_actions=0, lifecycle_actions=0,
                execution_accepted=False, started=now)
            previous_query_mode = self.binding_query
            previous_deadline = self._capture_probe_deadline
            self.binding_query = query_mode
            self._capture_probe_deadline = deepcopy(expiry)
            timer = threading.Timer(max(0, (expiry['now_ms']-self.clock()['now_ms'])/1000), self.stop)
            timer.daemon = True; timer.start()
            try:
                for _ in range(scope['max_frames']):
                    frame = self.capture()
                    readable = self.clock()  # actual consumer boundary, not frame['published']
                    start = frame['capture_started']
                    if any(start.get(k)!=readable.get(k) for k in ('host_id','boot_id','domain_id','unit')):
                        raise DeviceError('clock_domain_changed')
                    age = readable['now_ms']-start['now_ms']
                    item = dict(frame=frame, consumer_readable=readable,
                        capture_to_readable_ms=age, fresh_at_readable=0 <= age <= 1500,
                        profile=deepcopy(self.last_capture_profile))
                    result['frames'].append(item)
                    self._log('capture_probe_consumer_readable', frame_id=frame['frame_id'],
                        consumer_readable=readable, capture_to_readable_ms=age,
                        fresh_at_readable=item['fresh_at_readable'])
                    self._check()
                    if readable['now_ms'] >= expiry['now_ms']:
                        raise DeviceError('capture_scope_expired_or_unbounded')
                    if not item['fresh_at_readable']:
                        self.last_frame = None
                        result['stop_reason'] = 'frame_expired_at_consumer_readable'
                        break
                else:
                    result['stop_reason'] = 'authorized_frame_limit_reached'
                result['status'] = 'captured_readonly'
            except Exception as exc:
                result['stop_reason'] = exc.code if isinstance(exc,DeviceError) else type(exc).__name__
                result['error'] = exc.receipt() if isinstance(exc,DeviceError) else str(exc)
                self.last_frame = None
            finally:
                timer.cancel(); self._capture_probe_deadline = previous_deadline
                self.binding_query = previous_query_mode
                result['completed'] = self.clock()
                self._log('capture_probe_completed', result=result)
            try:
                self._check()
                returned = self.clock()
                if any(returned.get(k) != expiry.get(k) for k in ('host_id','boot_id','domain_id','unit')):
                    raise DeviceError('clock_domain_changed')
                if returned['now_ms'] >= expiry['now_ms']:
                    raise DeviceError('capture_scope_expired_or_unbounded')
                result['returned'] = returned
            except DeviceError as exc:
                self.last_frame = None
                result.update(status='blocked',stop_reason=exc.code,error=exc.receipt())
                self._log('capture_probe_return_rejected',error=exc.receipt())
            return result

    def controlled_app(self, action, expected, *, synthetic=False, before_dispatch=None, timing=None, frame_id=None):
        """Same adapter/lease/mutex; no reconnect and no implicit expected changes.

        Only injected offline devices can reach the leaf in this release.
        A successful command is NOT process absence, battle recovery or SL.
        """
        with self.mutex:
            self._check()
            holder=self.runtime_holder
            scoped=bool(holder and getattr(holder,'_lifecycle_permit',None))
            if not scoped and (not synthetic or self.runner is command):
                raise DeviceError('independent_lifecycle_acceptance_pending')
            if scoped:
                from execution_t1_recovery import check_lifecycle_permit
                check_lifecycle_permit(holder,action,expected)
            if action not in ('close', 'launch'):
                raise DeviceError('lifecycle_semantics_unsupported', action)
            if self.lifecycle_pending or self.input_pending or self.phase == 'faulted':
                raise DeviceError('lifecycle_uncertain_reconcile_required', uncertain=True)
            required = ('app_pids', 'foreground_package', 'logical_display_id', 'physical_display_id')
            if not isinstance(expected, dict) or set(expected) != set(required):
                raise DeviceError('explicit_expected_app_display_required')
            if action == 'close' and expected != dict(app_pids=[], foreground_package=None,
                    logical_display_id=None, physical_display_id=None):
                raise DeviceError('close_expected_absence_required')
            discover=scoped and action=='launch' and expected==dict(app_pids=None,
                foreground_package=PACKAGE,logical_display_id=None,physical_display_id=None)
            if action == 'launch' and not discover and (not expected['app_pids'] or expected['foreground_package'] != PACKAGE or
                    any(type(expected[k]) is not int for k in ('logical_display_id','physical_display_id'))):
                raise DeviceError('launch_expected_identity_required')
            if self.phase != ('connected' if action == 'close' else 'app_closed'):
                raise DeviceError('lifecycle_phase_mismatch')
            if self.conflicts():
                raise DeviceError('external_bbc_owner')
            old = deepcopy(self.binding)
            observed = self._observe_binding(expected_transition=True)
            keys = ('instance_identity','serial','android_boot_id','package') + required
            if any(observed[k] != old[k] for k in keys):
                self._fault(DeviceError('lifecycle_precondition_changed'))
                raise DeviceError('lifecycle_precondition_changed')
            receipt_seen=set()
            def receipt(stage, **details):
                # Repeated bounded ps polls are all in the device command log;
                # timing names mark the first query and first proved absence.
                if stage=='process_query_started' and stage in receipt_seen:return
                receipt_seen.add(stage)
                if timing: timing.record(stage, evidence_level='synthetic' if self.runner is not command else 'supervised_host', details=details)
            receipt(action+'_requested', frame_id=frame_id)
            self.lifecycle_pending = True
            self.last_frame = None
            self.lifecycle_generation += 1
            try:
                self._log('lifecycle_intent', action=action, expected=expected,
                          lifecycle_generation=self.lifecycle_generation)
                def dispatch():
                    self._check()
                    if self.conflicts():
                        raise DeviceError('external_bbc_owner')
                    if before_dispatch: before_dispatch()
                    self._check()
                    def at_leaf(sequence):
                        self._check()
                        if before_dispatch: before_dispatch()
                        if action == 'close': receipt('close_dispatched',command_sequence=sequence)
                        self._log('lifecycle_dispatch', action=action,command_sequence=sequence)
                        if scoped and before_dispatch:
                            # The timing/device fsync above is part of the
                            # budget, just like v2 tap's durable intent writes.
                            before_dispatch()
                    self._next_dispatch_receipt=at_leaf
                result = self.adapter.app(action, before_dispatch=dispatch)
                receipt(action+'_returned', command_result=result, effect_confirmed=False)
                deadline=None
                if scoped:
                    row=holder._state()
                    policy=row['t1_recovery']['policy']
                    deadline=min(self.clock()['now_ms']+policy['exit_timeout_ms' if action=='close' else 'deadline_ms'],
                        row['t1_lifecycle_trial']['authorization']['expires_ms'])
                while True:
                    self._check()
                    if scoped:
                        from execution_t1_recovery import check as check_trial
                        check_trial(holder)
                    observed = self._observe_binding(expected_transition=True,
                        process_receipt=receipt if action == 'close' else None,expected_identity=old)
                    if any(observed[k] != old[k] for k in keys[:4]):
                        raise DeviceError('lifecycle_unexpected_device_change')
                    valid_discovery=(bool(observed['app_pids']) and observed['foreground_package']==PACKAGE and
                        all(type(observed[k]) is int for k in ('logical_display_id','physical_display_id')))
                    matched=valid_discovery if discover else all(observed[k]==expected[k] for k in required)
                    self._log('lifecycle_process_observed',action=action,binding=observed,matched=matched)
                    if matched:break
                    if deadline is None or self.clock()['now_ms']>=deadline:
                        raise DeviceError('lifecycle_expected_change_not_observed', observed)
                    # Read-only polling only. Never reissue close/launch.
                    self.cancel.wait(.05)
                self._check()
                self.binding = observed
                self.resolution = None
                self.phase = 'app_closed' if action == 'close' else 'connected'
                self.lifecycle_pending = False
                self._log('lifecycle_observed', action=action, binding=observed, battle_restored=False)
                return dict(status='app_closed_observed' if action == 'close' else 'app_present_observed',
                    binding=deepcopy(observed), lifecycle_generation=self.lifecycle_generation,
                    battle_restored=False, effect_confirmed=False, automatic_retry=False)
            except Exception as exc:
                self._next_dispatch_receipt=None
                self._fault(exc)
                raise DeviceError('lifecycle_uncertain_reconcile_required', str(exc), uncertain=True) from exc

    def status(self):
        return dict(schema='automata-device-session-1', status=self.phase,
            device_session_id=self.session_id, owner_id=self.owner_id,
            lease_held=bool(self.lease and self.lease.held()), stopped=self.cancel.is_set() or (self.directory/'STOP').exists(),
            binding=deepcopy(self.binding), capabilities=capabilities(),
            directory=str(self.directory.resolve()), input_pending=self.input_pending,
            cleanup_errors=list(self.cleanup_errors),
            last_frame_id=self.last_frame['frame_id'] if self.last_frame else None)

    def stop(self):
        # Does not wait for a model, a subprocess or the session operation mutex.
        self.cancel.set()
        self.last_frame = None
        (self.directory/'STOP').touch(exist_ok=True)
        return dict(status='stop_requested', device_session_id=self.session_id,
                    in_flight_command_may_complete=True, automatic_retry=False)

    def disconnect(self):
        self.cancel.set()
        with self.mutex:
            if self._native_capture:
                try:self._native_capture.close()
                except Exception as exc:self.cleanup_errors.append('native_leaf_close_failed:'+str(exc))
                self._native_capture=None
            self.last_frame = None
            self.release_frame_files()
            if self.phase == 'disconnected':
                return self.status()
            try:
                self._log('capture_lifecycle_ended', generation=self.capture_generation)
            except Exception as exc:
                self.cleanup_errors.append('lifecycle_log_failed:'+str(exc))
            finally:
                if self.lease:
                    self.lease.__exit__(None, None, None)
                self.phase = 'disconnected'
            try:
                self._log('disconnected', adb_server_stopped=False, android_app_changed=False)
            except Exception as exc:
                self.cleanup_errors.append('disconnect_log_failed:'+str(exc))
            return self.status()


class OwnedAdbTransport:
    """NativeStepRunner duck type; same callback, native return != effect.

    Production deliberately remains closed until supervised input + v2 journal
    are accepted. Offline test sessions can exercise the exact ADB leaf only
    using an injected runner and explicit synthetic frame.
    """
    def __init__(self, session, resolution, *, synthetic=False, at_native_send=None):
        self.session, self.resolution, self.live = session, list(resolution), not synthetic
        self.at_native_send = at_native_send
        if synthetic and session.runner is command:
            raise DeviceError('synthetic_requires_injected_runner')

    def touch_once(self, point, frame, before_dispatch):
        return self._input_once(point,frame,before_dispatch)

    def long_press_once(self, point, duration_ms, frame, before_dispatch):
        if type(duration_ms) is not int or not 500<=duration_ms<=1000:
            raise DeviceError('invalid_bounded_long_press')
        # Android input's same-point swipe holds DOWN then releases UP. Uses the
        # exact original permit, Store reservation, display guard and one leaf.
        return self.swipe_once(point,list(point),duration_ms,frame,before_dispatch)

    def swipe_once(self, point, end, duration_ms, frame, before_dispatch):
        if (not isinstance(end,list) or len(end)!=2 or
                any(type(v) not in (int,float) or not math.isfinite(v) or not 0<=v<limit for v,limit in zip(end,self.resolution)) or
                type(duration_ms) is not int or not 40<=duration_ms<=1000):
            raise DeviceError('invalid_bounded_swipe')
        return self._input_once(point,frame,before_dispatch,dict(end=[int(v) for v in end],duration_ms=duration_ms))

    def _input_once(self, point, frame, before_dispatch, gesture=None):
        s = self.session
        with s.mutex:
            s._check()
            if self.live:
                if s.runtime_holder is None or not getattr(s.runtime_holder,'_input_permit',None):
                    raise DeviceError('independent_input_acceptance_and_v2_pending')
                s.runtime_holder.validate_native_source(frame)
            elif frame.get('source') != 'synthetic_test_double' and not (
                    frame.get('native_evidence_kind')=='synthetic_test_double' and
                    frame.get('owned_frame',{}).get('source')=='synthetic_test_double'):
                raise DeviceError('synthetic_frame_required')
            if s.input_pending:
                raise DeviceError('input_uncertain_reconcile_required', uncertain=True)
            if frame.get('resolution') != self.resolution:
                raise DeviceError('input_geometry_mismatch')
            if len(point) != 2 or any(type(x) not in (int,float) or not math.isfinite(x) or not 0 <= x < limit for x, limit in zip(point, self.resolution)):
                raise DeviceError('invalid_input_point')
            # NativeStepRunner emits rect centres as floats; ADB takes pixels.
            # Floor within the same original-resolution grid, never rescale.
            point = [int(x) for x in point]
            guard_started=s.clock()
            guard_profile=dict(schema='automata-input-guard-cost-1',spans=[],
                binding_query=s.binding_query,source='host_measured' if self.live else 'synthetic_test_double',
                measured=self.live)
            prior_profile=s._capture_profile
            # The injected transport has no real guard cost. In particular its
            # tick-on-read clock must not acquire fictitious latency from the
            # profiler itself. All live input calls retain the full profile.
            if self.live:s._capture_profile=guard_profile
            try:s._guard()
            except BaseException:
                s._log('input_guard_failed_profile',profile=guard_profile)
                raise
            finally:s._capture_profile=prior_profile
            guard_completed=s.clock()
            captured=frame.get('owned_frame',{}).get('capture_started',{})
            with s._input_log_batch() as record:
                record('input_pre_guard_completed',started=guard_started,completed=guard_completed,
                    frame_id=frame.get('frame_id'),capture_to_guard_ms=(guard_completed['now_ms']-captured['now_ms']) if captured else None,
                    profile=guard_profile)
                if s.binding['logical_display_id'] is None:
                    raise DeviceError('app_display_unknown')
                record('input_intent', point=list(point), gesture=gesture,
                       evidence_level='supervised_real' if self.live else 'offline')
                before_dispatch()
                s._check()
                if self.live:
                    from execution_trial import check
                    holder=s.runtime_holder;permit=holder._input_permit
                    holder._input_permit=None
                    # The budget was reserved in Store before this exact call.
                    check(holder)
                    if permit['frame_id']!=frame['frame_id'] or permit['point']!=point or permit.get('gesture')!=gesture:
                        raise DeviceError('trial_native_permit_mismatch')
                s.input_pending = True
                s.last_frame = None
                record('input_dispatch', point=list(point),gesture=gesture,actual_device_dispatch=self.live)
            def native_boundary_check():
                # Run both before command intent and after its durable write/
                # receipt hook, immediately before runner. Never extend TTL.
                if s.runtime_holder and frame.get('owned_frame'):
                    s.runtime_holder._check()
                    if self.live:
                        from execution_trial import check
                        check(s.runtime_holder)
                    op_id=frame.get('operation_id')
                    op=s.runtime_holder.bridge.get_operation(op_id) if op_id else None
                    s._check()
                    now=s.clock();captured=frame['owned_frame']['capture_started']
                    if (any(now.get(k)!=captured.get(k) for k in ('host_id','boot_id','domain_id')) or
                            not 0<=now['now_ms']-captured['now_ms']<=s.runtime_holder.frame_max_age_ms()):
                        raise DeviceError('frame_expired_at_native_boundary')
                    if op_id:
                        if not op or now['now_ms']>op.get('native_timing',{}).get('deadline_ms',-1):
                            raise DeviceError('intent_expired_at_native_boundary')
            try:
                native_boundary_check()
                args=[s.adapter.adb, '-s', s.binding['serial'], 'shell', 'input','-d',str(s.binding['logical_display_id'])]
                leaf=['tap',str(point[0]),str(point[1])] if gesture is None else [
                    'swipe',str(point[0]),str(point[1]),str(gesture['end'][0]),str(gesture['end'][1]),str(gesture['duration_ms'])]
                command_receipt={}
                def final_boundary():
                    native_boundary_check()
                    if self.at_native_send is not None:
                        command_receipt['boundary']=self.at_native_send(frame,point,command_receipt['sequence'])
                if self.at_native_send is None:
                    value = s._command(args+leaf, _before_native=native_boundary_check)
                else:
                    value = s._command(args+leaf, _before_native=final_boundary, _receipt=command_receipt)
            except Exception as exc:
                s._log('input_uncertain', error=str(exc))
                raise DeviceError('input_uncertain_reconcile_required', str(exc), uncertain=True) from exc
            s.input_pending = False
            s._log('input_return', effect_confirmed=False)
            return dict(kind='native_call_returned', value=repr(value)[:500], effect_confirmed=False,
                        actual_device_dispatch=self.live,command_kind='swipe' if gesture else 'tap',
                        **({'native_command':command_receipt} if self.at_native_send is not None else {}))
