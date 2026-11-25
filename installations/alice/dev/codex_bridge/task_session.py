"""Local task control IPC hosted IN the original 01 owner process.

Control-only CLI never constructs a DeviceSession. 01 calls accept_owner with
its existing handle before serve; offline fixture is a separate test entry.
"""
from contextlib import contextmanager
from copy import deepcopy
import hashlib
import hmac
import json
import os
from pathlib import Path
import secrets
import socket
import socketserver
import threading
import time
import uuid
from monitor_reader import load_json
from store import Store,encode
from task_service import TaskService,DEFAULT_ROOT

T1_METHODS={'describe','trial_status','t1_recovery_status','reconciliation_status',
    'authorize_trial','authorize_t1_recovery','bind_event','capture','verified_native_frame','supervised_frame',
    'observe_native','request_native','native_step','check_effect',
    'declare_entry','begin_entry','observe_entry','dispatch_entry','rebind_entry_support','observe_success_front',
    'arm_t1_recovery','probe_t1_recovery','launch_t1_recovery','navigate_t1_recovery','commit_t1_recovery'}
READ_T1={'describe','trial_status','t1_recovery_status','reconciliation_status'}
RECOVERY_T1={'launch_t1_recovery','navigate_t1_recovery','commit_t1_recovery'}
MAX_BYTES=2*1024*1024


def write_json(path,value):
    temp=path.with_suffix('.tmp');temp.write_text(encode(value),encoding='utf-8');os.replace(temp,path)


class SessionHost:
    def __init__(self,service,client_lease_ms=5000):
        if not 200<=client_lease_ms<=10000:raise ValueError('bounded_client_lease_required')
        self.service=service;self.folder=service.directory/'session-host';self.folder.mkdir(parents=True,exist_ok=True)
        self.control=Store(self.folder);self.owner_context=None;self.runtime=None;self.task_id=None
        self.client_lease_ms=client_lease_ms;self.token=secrets.token_hex(32);self.host_id=uuid.uuid4().hex
        self.actor=threading.RLock();self.stopping=threading.Event();self.last_client=time.monotonic()
        self.publication_lock=threading.Lock()
        self.phase='control_only';self.server=None;self.owner_released=False;self.operator_methods=None

    def start(self,next_task_id=None):
        self.owner_context=self.control.owner();self.owner_context.__enter__()  # Cross-process OS lock, not device owner.
        try:
            with self.control.connect() as db:
                db.execute('CREATE TABLE IF NOT EXISTS rpc(id TEXT PRIMARY KEY,sha TEXT NOT NULL,body TEXT NOT NULL)')
            prior=self.folder/'state.json'
            if prior.exists():
                old=load_json(prior.read_bytes())
                if old.get('task_id'):
                    explicit_next=False
                    if next_task_id and next_task_id!=old['task_id']:
                        from task_runs import require_released_owner_lineage
                        require_released_owner_lineage(self.service,next_task_id,old)
                        explicit_next=True
                    if not explicit_next:
                        self.task_id=old['task_id'];self.phase='reconciliation_required'
                        self._pause('host_restarted_no_automatic_owner_reattach',reconcile=True)
            host=self
            class Handler(socketserver.StreamRequestHandler):
                def handle(self):
                    self.connection.settimeout(3)
                    try:
                        line=self.rfile.readline(MAX_BYTES+1)
                        if len(line)>MAX_BYTES or not line.endswith(b'\n'):raise ValueError('bounded_json_line_required')
                        request=load_json(line);reply=host.handle(request)
                        raw=encode(reply).encode('utf-8')+b'\n'
                        if len(raw)>8*MAX_BYTES:raise ValueError('response_too_large')
                        self.wfile.write(raw);self.wfile.flush()
                    except Exception:
                        # A lost reply cannot cause resend. Do not log credentials or raw malformed input.
                        return
            class Server(socketserver.ThreadingTCPServer):
                daemon_threads=True;allow_reuse_address=False
            self.server=Server(('127.0.0.1',0),Handler)
            write_json(self.folder/'endpoint.json',dict(schema='automata-task-session-1',host_id=self.host_id,
                pid=os.getpid(),address=list(self.server.server_address),token=self.token))
            self._publish();self._log('host_started')
            return self
        except Exception:
            self.owner_context.__exit__(None,None,None);self.owner_context=None;raise

    def _log(self,name,**data):
        with self.control.transaction() as db:self.control.event(db,name,host_id=self.host_id,pid=os.getpid(),**data)

    def _publish(self):
        with self.publication_lock:
            write_json(self.folder/'state.json',self.health())

    def health(self):
        runtime=self.runtime;session=runtime.session if runtime else None
        connected=bool(session and session.phase=='connected' and not self.owner_released)
        lease=bool(connected and session.lease.held())
        return dict(schema='automata-task-session-state-1',host_id=self.host_id,
                pid=os.getpid(),phase=self.phase,task_id=self.task_id,owner_attached=bool(runtime and lease),
                client_lease_ms=self.client_lease_ms,last_update_unix=time.time(),
                owner_identity=deepcopy(self.runtime.task_binding) if self.runtime else None,
                device_binding=deepcopy(session.binding) if connected else None,
                lease_owner=deepcopy(session.lease.owner) if lease else None,lease_held=lease,
                device_connected=connected,owner_released=self.owner_released,
                operator_methods=sorted(self.operator_methods) if self.operator_methods is not None else None,
                device_owner='01',automatic_resume=False)

    def accept_owner(self,task_id,runtime):
        """Only called by 01 in this process. No IPC object serialization or device creation."""
        if self.phase=='reconciliation_required':raise ValueError('host_restart_reconciliation_required')
        if self.runtime and self.runtime is not runtime:raise ValueError('one_owner_per_host')
        self.service.bind_stage05_handle(task_id,runtime)
        self.task_id,self.runtime,self.phase=task_id,runtime,'active';self.last_client=time.monotonic()
        state=runtime._state()
        if state.get('supervised_trial'):
            self._budget('authorize_trial',dict(authorization=state['supervised_trial']['authorization']))
        self._publish();self._log('original_01_handle_retained',task_id=task_id,binding=runtime.task_binding)

    def _pause(self,reason,reconcile=False):
        self.phase='reconciliation_required' if reconcile else 'paused'
        if self.task_id and (self.service.path(self.task_id)/'STOP').exists():self.phase='stopped'
        if self.task_id:
            self.service.pause_at_boundary(self.task_id)
            if reconcile:
                with self.service.registry.transaction() as db:
                    t=self.service._row(db,self.task_id);t['requires_reconciliation']=True;t['host_error']=reason;self.service._save(db,t)
        self._publish();self._log('host_paused',reason=reason)

    def _budget(self,method,args):
        with self.service.registry.connect() as db:t=self.service._row(db,self.task_id)
        budget=t.get('execution_budget',t['frozen_budget'])
        if method in ('authorize_trial','authorize_t1_recovery'):
            a=args['authorization'];limit=a.get('max_inputs',0) if method=='authorize_trial' else 0
            if limit>budget['max_inputs']:raise ValueError('authorization_exceeds_frozen_inputs')
            if method=='authorize_trial':
                costs=a['costs']
                if any((budget[k] is None and costs[k]!=0) or (budget[k] is not None and costs[k]>budget[k]) for k in costs):
                    raise ValueError('authorization_exceeds_frozen_costs_or_unknown_AP')
                if a['leaf_limits'].get('refresh_support',0)>budget['support_refreshes']:raise ValueError('authorization_exceeds_frozen_refreshes')
                plan=self.runtime._state()['handoff']['plan']
                ids={a['action_id'] for a in plan['turns'][0]['regular_actions']+plan['turns'][0]['sl_actions']}|{g['group_id'] for g in plan['turns'][0]['groups']}
                if not set(a['action_refs'])<=ids:raise ValueError('authorization_action_not_frozen')
            else:
                if any(a['limits'][k]>budget[k] for k in ('close','launch')):raise ValueError('authorization_exceeds_frozen_lifecycle')
            now=self.runtime.session.clock()['now_ms']
            if a['expires_ms']-now>budget['timeout_ms']:raise ValueError('authorization_exceeds_frozen_deadline')

    def _dispatch(self,method,args):
        if method=='health':return self.health()
        if method=='capabilities':return self.service.capabilities()
        if method=='preflight':return self.service.preflight(**args)
        if method=='start':return self.service.start_task(**args)
        if method=='start_trial':return self.service.start_t1_trial(**args)
        if method=='state':return self.service.task_status(**args)
        if method=='events':return self.service.events(**args)
        if method=='reconcile':return self.service.reconcile(**args)
        if method=='checkpoint':return self.service.open_checkpoint(**args)
        if method=='model_fixture':
            if not self.task_id:raise ValueError('task_required')
            with self.service.registry.connect() as db:t=self.service._row(db,self.task_id)
            if t['mode']!='offline_t1':raise ValueError('fixture_offline_t1_only')
            from task_model_host import run_checkpoint
            result=run_checkpoint(self.service,self.task_id,'synthetic_process',timeout=args.get('timeout',5),
                                  synthetic_behavior=args.get('behavior','complete'))
            if result['status']!='completed':self._pause('model_failure:'+str(result.get('error')),reconcile=True)
            return result
        if method=='t1_call':
            call=args['method'];arguments=args.get('arguments',{})
            if call not in T1_METHODS:raise ValueError('t1_method_not_exposed')
            if self.operator_methods is not None and call not in self.operator_methods:raise ValueError('current_launch_scope_disallows_input_or_second_capture')
            if not self.runtime or args['task_id']!=self.task_id:raise ValueError('01_owner_host_not_bound')
            self.service._stage05[self.task_id].snapshot()
            if call not in READ_T1:
                t=self.service.task_status(self.task_id)
                if self.phase!='active' or t['stop_latched'] or t['pause_requested'] or (t['requires_reconciliation'] and call not in RECOVERY_T1):
                    raise ValueError('host_paused_reconcile_current_scene_first')
                if t.get('checkpoint') and t['checkpoint']['status']=='awaiting_model':raise ValueError('model_checkpoint_pending')
                if t.get('model_invocation') and t['model_invocation']['status'] not in ('completed','cancelled'):
                    raise ValueError('model_failed_or_inflight_reconcile_first')
                self._budget(call,arguments)
            result=self.runtime.call(call,**arguments)
            if (call=='commit_t1_recovery' and result.get('status')=='returned' and
                    result.get('result',{}).get('status')=='restore_effect_committed'):
                # 01 has committed the restore transaction. Clear only 06's derived hold,
                # never an owner/host fault or STOP, and never modify a battle cursor.
                original=self.service.executor.task_status(self.task_id)
                with self.service.registry.transaction() as db:
                    row=self.service._row(db,self.task_id)
                    if not original['requires_reconciliation'] and not row.get('host_error'):
                        row['requires_reconciliation']=False;self.service._save(db,row)
            inner=result.get('result')
            if result.get('status')!='returned' or (isinstance(inner,dict) and inner.get('status') in ('blocked','unsupported')):
                self._pause('01_call_blocked_no_retry',reconcile=True)
            return result
        raise ValueError('session_method_not_allowed')

    def handle(self,request):
        if not isinstance(request,dict) or set(request)!={'host_id','token','request_id','method','args'}:
            raise ValueError('session_request_shape')
        if request['host_id']!=self.host_id or not hmac.compare_digest(str(request['token']),self.token):raise ValueError('session_identity_mismatch')
        self.last_client=time.monotonic();method=request['method'];args=request['args']
        if not isinstance(args,dict):raise ValueError('arguments_object_required')
        if method=='health':return self._dispatch(method,args)
        if method in ('stop','shutdown'):
            # STOP needs neither RPC journal lock nor actor; cannot be delayed by a model/native call.
            target=self.task_id if method=='shutdown' else args.get('task_id',self.task_id)
            if target:self.service.stop_task(target)
            if target==self.task_id:self.phase='stopped';self._publish()
            if method=='shutdown':self.stopping.set()
            return dict(status='stop_latched',host_id=self.host_id,device_closed=False)
        if method=='pause':
            target=args.get('task_id',self.task_id)
            if target and target!=self.task_id:self.service.pause_at_boundary(target)
            else:self._pause('client_pause')
            return dict(status='pause_requested',task_id=target)
        ident=request['request_id']
        if not isinstance(ident,str) or not 1<=len(ident)<=160:raise ValueError('request_id_required')
        payload=dict(method=method,args=args);checksum=hashlib.sha256(encode(payload).encode('utf-8')).hexdigest()
        with self.control.transaction() as db:
            old=db.execute('SELECT sha,body FROM rpc WHERE id=?',(ident,)).fetchone()
            if old:
                if old[0]!=checksum:
                    # Freeze below, outside this SQLite transaction.
                    conflict=True
                else:return load_json(old[1].encode('utf-8'))
            else:
                conflict=False
                db.execute('INSERT INTO rpc VALUES(?,?,?)',(ident,checksum,encode(dict(status='uncertain',request_id=ident,retry_allowed=False))))
        if conflict:
            self._pause('rpc_request_conflict',reconcile=True);return dict(status='blocked',error='rpc_request_conflict',retry_allowed=False)
        try:
            with self.actor:result=dict(status='returned',request_id=ident,result=self._dispatch(method,args),retry_allowed=False)
        except Exception as exc:
            self._pause(type(exc).__name__+':'+str(exc),reconcile=True)
            result=dict(status='blocked',request_id=ident,error=str(exc),retry_allowed=False)
        with self.control.transaction() as db:db.execute('UPDATE rpc SET body=? WHERE id=?',(encode(result),ident))
        return result

    def serve(self):
        def watchdog():
            while not self.stopping.wait(.1):
                if self.runtime and (self.service.path(self.task_id)/'STOP').exists():
                    self.runtime.session.stop()
                    if self.phase!='stopped':self.phase='stopped';self._publish()
                if self.runtime and self.phase=='active' and (time.monotonic()-self.last_client)*1000>self.client_lease_ms:
                    self._pause('client_disconnected_or_lease_expired',reconcile=True)
            self.server.shutdown()
        thread=threading.Thread(target=watchdog,daemon=True);thread.start()
        try:self.server.serve_forever(poll_interval=.1)
        finally:self.close()

    def close(self):
        self.stopping.set()
        if self.task_id:self.service.stop_task(self.task_id)
        self.phase='stopped';self._publish();self._log('host_stopped')
        if self.server:self.server.server_close()
        if self.owner_context:self.owner_context.__exit__(None,None,None);self.owner_context=None


class SessionClient:
    def __init__(self,root):
        self.endpoint=load_json((Path(root)/'session-host/endpoint.json').read_bytes())

    def call(self,method,args=None,request_id=None,timeout=5):
        e=self.endpoint
        if e['address'][0]!='127.0.0.1':raise ValueError('loopback_required')
        request=dict(host_id=e['host_id'],token=e['token'],request_id=request_id or uuid.uuid4().hex,method=method,args=args or {})
        try:
            with socket.create_connection(tuple(e['address']),timeout=timeout) as sock:
                sock.settimeout(timeout);sock.sendall(encode(request).encode('utf-8')+b'\n')
                stream=sock.makefile('rb');raw=stream.readline(8*MAX_BYTES+1)
                if len(raw)>8*MAX_BYTES or not raw.endswith(b'\n'):raise ValueError('reply_not_complete')
                return load_json(raw)
        except (OSError,ValueError) as exc:
            # No retries. The same ID is used ONLY to inspect the original server receipt.
            return dict(status='uncertain',request_id=request['request_id'],error=type(exc).__name__,retry_allowed=False)

    @contextmanager
    def keepalive(self):
        stop=threading.Event()
        def beat():
            while not stop.wait(.2):self.call('health',timeout=1)
        thread=threading.Thread(target=beat,daemon=True);thread.start()
        try:yield self
        finally:stop.set();thread.join(2)


def serve_existing_owner(service,task_id,runtime,*,host=None,on_ready=None):
    """01's host calls this after its own connection/authorization workflow."""
    host=host or SessionHost(service).start()
    try:
        host.accept_owner(task_id,runtime)
        if on_ready:on_ready(host)
        host.serve()
    finally:
        if host.owner_context:host.close()


def run_owned_t1_session(root,saved,scope,expected,request_id,budget,existing_session):
    """Runnable 01-host entry: reuse its connected session; no connection factory.

    Original 01 caller owns connection/disconnection and its local urgent feed.
    Returns only after explicit shutdown; restart never restores this object.
    """
    service=TaskService(root);host=SessionHost(service).start()
    try:
        if host.phase=='reconciliation_required':raise ValueError('previous_host_requires_reconciliation')
        task=service.start_t1_trial(saved,scope,expected,request_id,budget)
        if not task.get('task_created'):return task
        runtime=service.executor.attach_owned_runtime(task['task_id'],existing_session,scope,mode='production')
        host.accept_owner(task['task_id'],runtime);host.serve()
        return dict(task_id=task['task_id'],status='host_stopped',device_owner='01',automatic_resume=False)
    finally:
        if host.owner_context:host.close()


class SessionTaskView:
    """Seven-tool MCP facade. No model tool exposes t1_call or owner attachment."""
    def __init__(self,root):self.root=root
    def _send(self,method,args=None):
        try:result=SessionClient(self.root).call(method,args)
        except OSError:return dict(status='uncertain',reason='session_endpoint_unavailable',retry_allowed=False)
        return result.get('result',result)
    def capabilities(self):
        result=self._send('capabilities')
        return dict(TaskService(self.root).capabilities(),owner_transport='not_connected') if result.get('status')=='uncertain' else result
    def list_tasks(self,limit=50):return TaskService(self.root).list_tasks(limit)
    def task_status(self,task_id):
        result=self._send('state',dict(task_id=task_id))
        if result.get('status')=='uncertain':
            # Original 01 may exit immediately after STOP. Durable readback is
            # still available; this never recreates an owner or resends work.
            result=TaskService(self.root).task_status(task_id)
            result['owner_transport']='disconnected_reading_original_store'
            result['owner_handle_local']=False
        return result
    def events(self,task_id,after=0,limit=50):
        result=self._send('events',dict(task_id=task_id,after=after,limit=limit))
        return TaskService(self.root).events(task_id,after,limit) if result.get('status')=='uncertain' else result
    def pause_at_boundary(self,task_id):return self._send('pause',dict(task_id=task_id))
    def reconcile(self,task_id):
        result=self._send('reconcile',dict(task_id=task_id))
        return TaskService(self.root).reconcile(task_id) if result.get('status')=='uncertain' else result
    def stop_task(self,task_id):
        from task_stop import stop_task
        latched=stop_task(self.root,task_id)
        latched['owner_notification']=self._send('stop',dict(task_id=task_id))
        return latched
