"""Python 3.6 endpoint for 06's ReadOnlyHostClient, on an ALREADY owned host.

No BBC import, raw construction, device connection, capture, touch or lifecycle
call. Host injects read-only snapshots/readers; socket is already connected.
This endpoint does not open a port or acquire a competing device lease.
"""
from copy import deepcopy
import hashlib
import json
import socket

METHODS = ('capabilities','status','read_latest_publication','get_receipt','get_effect')
OWNER_KEYS = ('owner_id','device_session_id','lease_id','lease_generation','host_id','boot_id','domain_id')
MAX_BYTES = 2*1024*1024


def digest(value):
    return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,
        separators=(',',':'),allow_nan=False).encode('utf-8')).hexdigest()


def require(ok, reason):
    if not ok:raise ValueError(reason)


def unique_object(pairs):
    result={}
    for key,value in pairs:
        require(key not in result,'duplicate_json_key')
        result[key]=value
    return result


class OwnedReadOnlyEndpoint:
    def __init__(self, owner, owner_guard, stopped, status_reader, publication_reader, operation_reader):
        require(isinstance(owner,dict) and set(owner)==set(OWNER_KEYS),'host_owner_required')
        self.owner=deepcopy(owner);self.owner_guard=owner_guard;self.stopped=stopped
        self.status_reader=status_reader;self.publication_reader=publication_reader
        self.operation_reader=operation_reader

    def handle(self, request):
        keys=('schema_version','request_id','idempotency_key','method','args','expected_owner','read_only')
        require(isinstance(request,dict) and set(request)==set(keys),'host_request_keys')
        require(request['schema_version']=='automata-owned-host-request-1' and request['read_only'] is True,
                'read_only_host_request_required')
        require(all(isinstance(request[k],str) and request[k] for k in ('request_id','idempotency_key')),
                'host_request_identity_required')
        method=request['method'];require(method in METHODS,'read_only_host_method_required')
        expected={'operation_id'} if method in ('get_receipt','get_effect') else set()
        require(isinstance(request['args'],dict) and set(request['args'])==expected and
                all(isinstance(v,str) and v for v in request['args'].values()),'host_arguments_invalid')
        reply=dict(schema_version='automata-owned-host-response-1',request_id=request['request_id'],
            request_sha256=digest(request),owner=deepcopy(self.owner),read_only=True,
            status='rejected',payload=None,device_actions=0)
        if request['expected_owner'] != self.owner or self.owner_guard() is not True or self.stopped():
            reply['payload']={'reason':'host_stopped_or_owner_lost'}
            return reply
        try:
            # No args can name a filesystem path or select arbitrary code.
            if method=='capabilities':
                value=dict(methods=list(METHODS),device_dispatch=False,read_only=True,
                           publication_is_existing_snapshot=True)
            elif method=='status':value=self.status_reader()
            elif method=='read_latest_publication':value=self.publication_reader()
            else:
                operation=self.operation_reader(request['args']['operation_id'])
                require(operation is None or operation.get('operation_id')==request['args']['operation_id'],
                        'host_operation_mismatch')
                value=None if operation is None else operation.get('native_return' if method=='get_receipt' else 'effect')
            reply.update(status='unavailable' if value is None else 'returned',payload=deepcopy(value))
        except Exception as exc:
            reply.update(status='unavailable',payload=dict(reason=type(exc).__name__+':'+str(exc)))
        # Do not publish a successful old-owner response after lease transfer.
        if self.owner_guard() is not True or self.stopped():
            reply.update(status='rejected',payload=dict(reason='host_owner_lost_during_read'))
        require(len(json.dumps(reply,ensure_ascii=False,allow_nan=False).encode('utf-8')) <= MAX_BYTES,
                'host_response_too_large')
        return reply

    def serve_one(self, connected_socket, timeout=2):
        """One request only. Caller owns socket/loop and existing lifecycle."""
        require(0 < timeout <= 10,'host_timeout_out_of_range')
        require(connected_socket.family in (socket.AF_INET,socket.AF_INET6) and
                connected_socket.getpeername()[0] in ('127.0.0.1','::1'),'host_channel_must_be_local')
        connected_socket.settimeout(timeout)
        data=bytearray()
        while b'\n' not in data:
            chunk=connected_socket.recv(65536)
            require(chunk,'host_channel_disconnected');data.extend(chunk)
            require(len(data) <= MAX_BYTES,'host_request_too_large')
        line,extra=bytes(data).split(b'\n',1)
        require(not extra,'host_pipelining_not_supported')
        request=json.loads(line.decode('utf-8'),object_pairs_hook=unique_object,
                           parse_constant=lambda value: (_ for _ in ()).throw(ValueError('nonfinite_json')))
        response=self.handle(request)
        connected_socket.sendall(json.dumps(response,ensure_ascii=False,allow_nan=False).encode('utf-8')+b'\n')
        return response
