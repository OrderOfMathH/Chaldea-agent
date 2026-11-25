"""Bounded, one-checkpoint model subprocess. Never owns a game executor.

Explicit local invocation only; no daemon, automatic resume, or paid fallback.
Windows job objects reclaim child processes if the supervisor exits/crashes.
"""
import ctypes
import json
import math
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import time
import uuid
from task_service import TaskService
from store import encode

DECISION_SCHEMA=dict(type='object',additionalProperties=False,required=['checkpoint_id','choice'],properties={
    'checkpoint_id':dict(type='string'),'choice':dict(type='string',enum=['continue_local','pause','stop'])})


class ProcessOwner:
    def __init__(self):
        self.job=None
        if os.name=='nt':
            from ctypes import wintypes as w
            class BASIC(ctypes.Structure):
                _fields_=[('ProcessTime',ctypes.c_int64),('JobTime',ctypes.c_int64),('LimitFlags',w.DWORD),
                    ('MinWorkingSet',ctypes.c_size_t),('MaxWorkingSet',ctypes.c_size_t),('ActiveProcessLimit',w.DWORD),
                    ('Affinity',ctypes.c_size_t),('PriorityClass',w.DWORD),('SchedulingClass',w.DWORD)]
            class IO(ctypes.Structure):_fields_=[(n,ctypes.c_uint64) for n in ('ReadOps','WriteOps','OtherOps','ReadBytes','WriteBytes','OtherBytes')]
            class EXT(ctypes.Structure):
                _fields_=[('Basic',BASIC),('Io',IO),('ProcessMemoryLimit',ctypes.c_size_t),('JobMemoryLimit',ctypes.c_size_t),
                    ('PeakProcessMemoryUsed',ctypes.c_size_t),('PeakJobMemoryUsed',ctypes.c_size_t)]
            self.kernel=ctypes.WinDLL('kernel32',use_last_error=True)
            self.kernel.CreateJobObjectW.restype=w.HANDLE
            self.kernel.SetInformationJobObject.argtypes=[w.HANDLE,ctypes.c_int,ctypes.c_void_p,w.DWORD]
            self.kernel.AssignProcessToJobObject.argtypes=[w.HANDLE,w.HANDLE]
            self.kernel.CloseHandle.argtypes=[w.HANDLE]
            self.job=self.kernel.CreateJobObjectW(None,None)
            info=EXT();info.Basic.LimitFlags=0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            if not self.job or not self.kernel.SetInformationJobObject(self.job,9,ctypes.byref(info),ctypes.sizeof(info)):
                self.close();raise OSError('model_job_object_unavailable')

    def attach(self,proc):
        if self.job and not self.kernel.AssignProcessToJobObject(self.job,int(proc._handle)):
            proc.kill();proc.wait();raise OSError('model_job_assignment_failed')

    def resume(self,proc):
        if os.name=='nt':
            from ctypes import wintypes as w
            native=ctypes.WinDLL('ntdll');native.NtResumeProcess.argtypes=[w.HANDLE]
            if native.NtResumeProcess(int(proc._handle))!=0:
                self.terminate(proc);raise OSError('owned_process_resume_failed')

    def close(self):
        if self.job:self.kernel.CloseHandle(self.job);self.job=None

    def terminate(self,proc):
        if self.job:self.close()
        elif proc.poll() is None:
            if os.name!='nt':os.killpg(proc.pid,signal.SIGKILL)
            else:proc.kill()
        try:proc.wait(timeout=3)
        except subprocess.TimeoutExpired:proc.kill();proc.wait(timeout=3)


def codex_command(folder):
    cli=shutil.which('codex')
    if not cli:raise ValueError('codex_executable_missing')
    return [cli,'exec','--ignore-user-config','--skip-git-repo-check','--ephemeral','--sandbox','read-only',
        '-c','features.shell_tool=false','-c','features.apps=false','-c','features.browser_use=false',
        '-c','features.computer_use=false','--json','--output-schema',str(folder/'decision.schema.json'),
        '-o',str(folder/'answer.json'),'-']


def run_checkpoint(service,task_id,provider,grant=None,timeout=60,synthetic_behavior='complete'):
    if not isinstance(timeout,(float,int)) or not math.isfinite(timeout) or not 0<timeout<=180:raise ValueError('invalid_model_timeout')
    if provider not in ('codex','synthetic_process'):raise ValueError('unknown_model_provider')
    t=service.task_status(task_id);cp=t.get('checkpoint')
    if not cp or cp['status']!='awaiting_model' or t['stop_latched'] or t['pause_requested'] or t['requires_reconciliation']:
        raise ValueError('checkpoint_not_waiting')
    if provider=='codex':
        # File/record supplied by a local operator after specific confirmation, never by MCP/model.
        if not isinstance(grant,dict) or any(grant.get(k)!=v for k,v in dict(task_id=task_id,
            checkpoint_id=cp['checkpoint_id'],plan_sha256=t['binding']['plan_sha256'],allow_model_call=True).items()):
            raise ValueError('explicit_model_call_grant_required')
        if type(grant.get('expires_at')) not in (int,float) or not math.isfinite(grant['expires_at']) or not service.clock()<grant['expires_at']:raise ValueError('model_grant_expired')
    elif t['mode'] not in ('offline','offline_review','offline_t1'):raise ValueError('synthetic_provider_offline_only')
    invocation_id=uuid.uuid4().hex;folder=service.path(task_id)/'model'/invocation_id;folder.mkdir(parents=True)
    prompt='Choose exactly one allowed stage choice. Do not execute tools or change the plan. Return only the JSON schema.\n'+encode(cp)
    (folder/'decision.schema.json').write_text(encode(DECISION_SCHEMA),encoding='utf-8')
    (folder/'input.json').write_text(encode(dict(checkpoint=cp,plan_sha256=t['binding']['plan_sha256'])),encoding='utf-8')
    cmd=codex_command(folder) if provider=='codex' else [sys.executable,str(Path(__file__).with_name('task_model_fixture.py')),
        str(folder/'answer.json'),cp['checkpoint_id'],synthetic_behavior]
    from clock_contract import read_clock
    host_clock=read_clock()
    if not host_clock['domain_id']:raise ValueError('model_host_clock_unavailable')
    with service.registry.transaction() as db:
        current=service._row(db,task_id);old=current.get('model_invocation')
        if old and old['checkpoint_id']==cp['checkpoint_id']:raise ValueError('model_invocation_already_recorded_reconcile_first')
        invocation=dict(invocation_id=invocation_id,checkpoint_id=cp['checkpoint_id'],status='running',provider=provider,
            started_at=service.clock(),deadline_at=service.clock()+timeout,pid=None,supervisor_pid=os.getpid(),
            folder=str(folder),actual_model_requested=provider=='codex',actual_model_call=False,process_started=False,device_dispatch=False)
        invocation.update(host_clock=host_clock,heartbeat_ms=host_clock['now_ms'],deadline_ms=host_clock['now_ms']+timeout*1000,
                          model_session_id=None)
        current['model_invocation']=invocation;service._save(db,current)
    proc=None;owner=None;error=None;answer=None;exit_code=None
    try:
        owner=ProcessOwner()
        with (folder/'events.jsonl').open('wb') as out,(folder/'stderr.txt').open('wb') as err:
            with service.registry.connect() as db:current=service._row(db,task_id)
            if (service.path(task_id)/'STOP').exists() or current['pause_requested'] or current['requires_reconciliation']:
                raise RuntimeError('task_stopped_before_model_start')
            proc=subprocess.Popen(cmd,stdin=subprocess.PIPE,stdout=out,stderr=err,cwd=str(folder),
                env=dict(os.environ,PYTHONUTF8='1',PYTHONIOENCODING='utf-8'),
                creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)|(4 if os.name=='nt' else 0),start_new_session=os.name!='nt')
            owner.attach(proc)
            if (service.path(task_id)/'STOP').exists():raise RuntimeError('task_stopped_before_process_resume')
            owner.resume(proc)
            invocation.update(pid=proc.pid,process_started=True,actual_model_call=None if provider=='codex' else False)
            with service.registry.transaction() as db:
                current=service._row(db,task_id);current['model_invocation']=deepcopy_json(invocation);service._save(db,current)
            proc.stdin.write(prompt.encode('utf-8'));proc.stdin.close();deadline=time.monotonic()+timeout
            while proc.poll() is None:
                if (service.path(task_id)/'STOP').exists():raise RuntimeError('stop_during_model')
                with service.registry.connect() as db:current=service._row(db,task_id)
                if current['pause_requested']:raise RuntimeError('pause_during_model')
                if (current.get('model_invocation') or {}).get('status')=='expired':raise RuntimeError('model_host_marked_expired')
                if time.monotonic()>deadline:raise TimeoutError('model_deadline')
                if sum(p.stat().st_size for p in folder.glob('*') if p.is_file())>8*1024*1024:raise RuntimeError('model_output_limit')
                now=read_clock()
                if now['now_ms']-invocation['heartbeat_ms']>250:
                    invocation['heartbeat_ms']=now['now_ms']
                    with service.registry.transaction() as db:
                        current=service._row(db,task_id)
                        if current['model_invocation']['status']!='running':raise RuntimeError('model_host_no_longer_running')
                        current['model_invocation']=deepcopy_json(invocation);service._save(db,current)
                time.sleep(.05)
            exit_code=proc.returncode
            if time.monotonic()>deadline:raise TimeoutError('model_deadline')
            if (service.path(task_id)/'STOP').exists():raise RuntimeError('stop_during_model')
            if exit_code!=0:
                error_text=(folder/'stderr.txt').read_text(encoding='utf-8',errors='replace')[:4096]
                if 'usage_limit_exceeded' in error_text:raise RuntimeError('model_usage_limit_exceeded')
                raise RuntimeError('model_process_exit:'+str(exit_code))
        raw=(folder/'answer.json').read_bytes()
        if len(raw)>65536:raise ValueError('model_answer_too_large')
        from monitor_reader import load_json
        from jsonschema import validate
        answer=load_json(raw);validate(answer,DECISION_SCHEMA)
        if provider=='codex':
            events=[json.loads(line) for line in (folder/'events.jsonl').read_text(encoding='utf-8').splitlines() if line.strip()]
            invocation['model_session_id']=next((e.get('thread_id') for e in events if e.get('type')=='thread.started'),None)
            if not invocation['model_session_id'] or not any(e.get('type')=='turn.completed' for e in events):
                raise ValueError('actual_model_session_evidence_missing')
            invocation['actual_model_call']=True
        service.apply_checkpoint_decision(task_id,answer,'actual_codex' if provider=='codex' else 'synthetic_process')
        invocation.update(status='completed',answer=answer,exit_code=exit_code)
    except Exception as exc:
        error=type(exc).__name__+':'+str(exc)
        if owner and proc:owner.terminate(proc)
        invocation.update(status='failed',error=error,exit_code=exit_code)
        service.pause_at_boundary(task_id)  # Stops new actions; never replays a pending native call.
    finally:
        if owner:owner.close()
    invocation['finished_at']=service.clock()
    with service.registry.transaction() as db:
        current=service._row(db,task_id);current['model_invocation']=invocation
        if error:current['requires_reconciliation']=True
        service._save(db,current)
    service._event(current,'model_invocation_finished',invocation=invocation)
    (folder/'result.json').write_text(encode(invocation),encoding='utf-8')
    return invocation


def deepcopy_json(value):return json.loads(encode(value))
