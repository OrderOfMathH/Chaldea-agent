"""Modern-side read-only client for 01's already-owned host.

No device/runtime import, connect_mumu, capture, touch, release, close or launch
method exists. 01 owns the Python 3.6 endpoint and probe.lock/raw. The channel
is an already-connected LOCAL socket; this client never spawns a host.
"""
import json
import socket
import threading
import time
import uuid
from copy import deepcopy
from observation_contract import object_schema as obj,TEXT,SHA,validate_shape
from adapter_contract import OWNER
from monitor_reader import load_json
from legacy import digest

METHODS=('capabilities','status','read_latest_publication','get_receipt','get_effect')
REQUEST=obj(dict(schema_version={'const':'automata-owned-host-request-1'},request_id=TEXT,
    idempotency_key=TEXT,method={'enum':list(METHODS)},args={'type':'object'},expected_owner=OWNER,
    read_only={'const':True}))
RESPONSE=obj(dict(schema_version={'const':'automata-owned-host-response-1'},request_id=TEXT,request_sha256=SHA,
    owner=OWNER,read_only={'const':True},status={'enum':['returned','unavailable','rejected']},
    payload={},device_actions={'const':0}))


class LocalJSONChannel:
    """One newline JSON request/reply at a time, with bounded timeout and bytes."""
    def __init__(self,connected_socket,timeout=2):
        if not 0<timeout<=10:raise ValueError('host_timeout_out_of_range')
        peer=connected_socket.getpeername()
        if connected_socket.family not in (socket.AF_INET,socket.AF_INET6) or peer[0] not in ('127.0.0.1','::1'):
            raise ValueError('owned_host_must_be_local')
        self.socket=connected_socket;self.socket.settimeout(timeout);self.timeout=timeout
        self.poisoned=False;self.lock=threading.Lock()

    def __call__(self,request):
        with self.lock:
            if self.poisoned:raise RuntimeError('host_channel_requires_reconciliation')
            try:
                deadline=time.monotonic()+self.timeout;self.socket.settimeout(self.timeout)
                self.socket.sendall(json.dumps(request,ensure_ascii=False,allow_nan=False).encode('utf-8')+b'\n')
                data=bytearray()
                while b'\n' not in data:
                    remaining=deadline-time.monotonic()
                    if remaining<=0:raise TimeoutError('host_total_deadline')
                    self.socket.settimeout(remaining)
                    chunk=self.socket.recv(65536)
                    if not chunk:raise ConnectionError('host_disconnected')
                    data.extend(chunk)
                    if len(data)>2*1024*1024:raise ValueError('host_response_too_large')
                line,extra=bytes(data).split(b'\n',1)
                if extra:raise ValueError('ambiguous_multiple_host_replies')
                return load_json(line)
            except Exception:
                self.poisoned=True
                raise


class ReadOnlyHostClient:
    def __init__(self,store,channel,owner,owner_guard):
        validate_shape(owner,OWNER)
        self.store=store;self.channel=channel;self.owner=deepcopy(owner);self.owner_guard=owner_guard
        with store.connect() as db:
            db.execute('CREATE TABLE IF NOT EXISTS host_requests (idem TEXT PRIMARY KEY, body TEXT NOT NULL)')

    def call(self,method,args=None,idempotency_key=None):
        if method not in METHODS:raise ValueError('read_only_host_method_required')
        args={} if args is None else args
        expected={'operation_id'} if method in ('get_receipt','get_effect') else set()
        if not isinstance(args,dict) or set(args)!=expected or any(not isinstance(v,str) or not v for v in args.values()):
            raise ValueError('invalid_read_only_host_arguments')
        idem=idempotency_key or uuid.uuid4().hex
        with self.store.transaction() as db:
            row=db.execute('SELECT body FROM host_requests WHERE idem=?',(idem,)).fetchone()
            if row:
                saved=json.loads(row[0])
                if saved['request']['method']!=method or saved['request']['args']!=args or saved['request']['expected_owner']!=self.owner:
                    raise ValueError('host_idempotency_conflict')
                return saved  # including uncertain: NEVER resend on timeout/reconnect.
            if self.store.stop_file.exists() or self.owner_guard() is not True:raise ValueError('host_stopped_or_owner_lost')
            request=dict(schema_version='automata-owned-host-request-1',request_id=uuid.uuid4().hex,
                idempotency_key=idem,method=method,args=deepcopy(args),expected_owner=self.owner,read_only=True)
            validate_shape(request,REQUEST)
            saved=dict(request=request,status='uncertain',response=None,reason='intent_before_host_call',device_actions=0)
            db.execute('INSERT INTO host_requests VALUES(?,?)',(idem,json.dumps(saved,ensure_ascii=False)))
        try:
            if self.store.stop_file.exists() or self.owner_guard() is not True:raise ValueError('host_stopped_or_owner_lost_at_boundary')
            response=self.channel(request);validate_shape(response,RESPONSE)
            if (response['request_id']!=request['request_id'] or response['request_sha256']!=digest(request) or
                    response['owner']!=self.owner):raise ValueError('host_response_correlation_or_owner_mismatch')
            saved.update(status='returned',response=response,reason='read_only_return_not_game_effect')
        except Exception as exc:
            saved.update(reason=type(exc).__name__+':'+str(exc))
        with self.store.transaction() as db:
            db.execute('UPDATE host_requests SET body=? WHERE idem=?',(json.dumps(saved,ensure_ascii=False),idem))
            self.store.event(db,'owned_host_readonly_'+saved['status'],request_id=request['request_id'],method=method)
        return saved
