"""Read-only host clock identity. Never infer a common epoch from two numbers."""
from functools import lru_cache
import ctypes
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import time
import xml.etree.ElementTree as ET


CONTINUITY_RECEIPT=Path(__file__).with_name('clock_boot_continuity_20261110.json')
WINDOWS_SOURCE='windows.GetTickCount64'
KERNEL_PROVIDER='Microsoft-Windows-Kernel-General'


def _sha(value):
    return hashlib.sha256(value.encode('utf-8')).hexdigest()


def _utc_ticks(value):
    """Parse the event's seven fractional UTC digits without float rounding."""
    if not isinstance(value,str) or not re.fullmatch(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{7}Z',value):
        raise ValueError('boot_receipt_utc_format')
    delta=datetime.strptime(value[:19],'%Y-%m-%dT%H:%M:%S')-datetime(1601,1,1)
    return (delta.days*86400+delta.seconds)*10_000_000+int(value[20:27])


def _event(xml,event_id):
    root=ET.fromstring(xml)
    system=root.find('{*}System')
    def value(name):
        node=system.find('{*}'+name) if system is not None else None
        if node is None or not node.text:raise ValueError('boot_event_missing:'+name)
        return node.text
    provider=system.find('{*}Provider') if system is not None else None
    created=system.find('{*}TimeCreated') if system is not None else None
    if (provider is None or provider.get('Name')!=KERNEL_PROVIDER or
            int(value('EventID'))!=event_id or value('Channel')!='System' or created is None):
        raise ValueError('boot_event_provider_or_type')
    event=dict(provider=provider.get('Name'),event_id=event_id,record_id=int(value('EventRecordID')),
               event_created=created.get('SystemTime'),computer=value('Computer'))
    data={node.get('Name'):node.text for node in root.findall('{*}EventData/{*}Data')}
    names={'start_time':'StartTime'} if event_id==12 else {'old':'OldTime','new':'NewTime'}
    for name,key in names.items():
        event[name]=data.get(key);_utc_ticks(event[name])
    _utc_ticks(event['event_created'])
    return event


def _load_continuity_receipt():
    receipt=json.loads(CONTINUITY_RECEIPT.read_text(encoding='utf-8'))
    if receipt['schema']!='windows-kernel-event12-continuity-1':raise ValueError('boot_receipt_schema')
    host=receipt['host_id'];proof=receipt['proof'];change=receipt['adjustment']
    delta=_utc_ticks(change['new'])-_utc_ticks(change['old'])
    after=_utc_ticks(proof['kernel_boot_after_utc'])
    before=_utc_ticks(proof['kernel_boot_before_utc'])
    legacy=proof['legacy_cim_utc'];current=proof['current_cim_utc']
    if (host!=_sha(receipt['computer']) or delta!=proof['delta_100ns'] or after-delta!=before or
            _utc_ticks(current)!=after//10*10 or _utc_ticks(legacy)!=before//10*10 or
            receipt['legacy_boot_id']!=_sha(host+':'+legacy) or
            proof['current_cim_boot_id']!=_sha(host+':'+current) or
            receipt['legacy_domain_id']!=_sha(receipt['legacy_boot_id']+':'+WINDOWS_SOURCE)):
        raise ValueError('boot_receipt_exact_math_or_hash_mismatch')
    for event,event_id in ((receipt['boot_event'],12),(change,1)):
        if (event['provider']!=KERNEL_PROVIDER or event['event_id']!=event_id or
                type(event['record_id']) is not int or event['record_id']<=0 or
                event['computer']!=receipt['computer']):raise ValueError('boot_receipt_event_identity')
        _utc_ticks(event['event_created'])
    _utc_ticks(receipt['boot_event']['start_time'])
    return receipt


def _read_event_xml(event_id, record_id=None):
    condition = "Provider[@Name='%s'] and EventID=%d" % (KERNEL_PROVIDER, event_id)
    if record_id is not None:
        condition += ' and EventRecordID=%d' % record_id
    exe = Path(os.environ['SystemRoot']) / 'System32' / 'wevtutil.exe'
    if not exe.is_absolute():
        raise ValueError('boot_event_SystemRoot_not_absolute')
    proc = subprocess.run([str(exe), 'qe', 'System', '/q:*[System[%s]]' % condition,
                           '/rd:true', '/c:1', '/f:xml', '/uni:true'],
                          capture_output=True, timeout=5, creationflags=subprocess.CREATE_NO_WINDOW)
    if proc.returncode:
        raw = proc.stderr
        encoding = 'utf-16-le' if raw.startswith(b'\xff\xfe') or b'\x00' in raw else 'utf-8'
        detail = raw.decode(encoding, errors='backslashreplace').lstrip('\ufeff').strip()
        raise ValueError('boot_event_query_exit_%s:%s' % (proc.returncode, detail))
    return proc.stdout.decode('utf-16-le').lstrip('\ufeff').strip()


def _windows_boot_id(host):
    # A relocated fresh installation has no historical clock alias.
    receipt = _load_continuity_receipt() if CONTINUITY_RECEIPT.exists() else None
    boot_xml = _read_event_xml(12)
    if not boot_xml:raise ValueError('boot_event_missing:12')
    boot=_event(boot_xml,12)
    if _sha(boot['computer'])!=host:raise ValueError('boot_event_host_mismatch')
    if receipt is not None and host==receipt['host_id'] and boot==receipt['boot_event']:
        change_xml = _read_event_xml(1, receipt['adjustment']['record_id'])
        if not change_xml:raise ValueError('boot_continuity_adjustment_missing')
        if _event(change_xml,1)!=receipt['adjustment']:
            raise ValueError('boot_continuity_adjustment_mismatch')
        # This is the same epoch's original opaque label, not a clock adjustment.
        return receipt['legacy_boot_id']
    identity=json.dumps(boot,sort_keys=True,separators=(',',':'))
    return _sha(host+':windows-kernel-general-event12:'+identity)


@lru_cache(maxsize=1)
def clock_identity():
    host=hashlib.sha256(platform.node().encode('utf-8')).hexdigest()
    try:
        if os.name=='nt':
            boot_id=_windows_boot_id(host)
            source=WINDOWS_SOURCE
        else:
            boot=Path('/proc/sys/kernel/random/boot_id').read_text().strip()
            source='linux.CLOCK_BOOTTIME'
            boot_id=_sha(host+':'+boot)
        return dict(host_id=host,boot_id=boot_id,source=source,unit='ms',
                    domain_id=hashlib.sha256((boot_id+':'+source).encode('utf-8')).hexdigest(),error=None)
    except (OSError,ValueError,KeyError,TypeError,ET.ParseError,subprocess.SubprocessError) as exc:
        return dict(host_id=host,boot_id=None,source=None,unit='ms',domain_id=None,
                    error='boot_clock_unavailable',error_detail=type(exc).__name__+':'+str(exc))


def read_clock():
    identity=dict(clock_identity());stamp=None
    if identity['domain_id']:
        if os.name=='nt':
            tick=ctypes.windll.kernel32.GetTickCount64;tick.restype=ctypes.c_ulonglong;stamp=tick()
        else:stamp=time.clock_gettime_ns(time.CLOCK_BOOTTIME)/1_000_000
    return dict(identity,now_ms=stamp,unix_ms=time.time()*1000)
