"""01 Python36 endpoint / actual 06 client, loopback-only synthetic providers."""
from copy import deepcopy
import ast
from pathlib import Path
import socket
import tempfile
import threading
import unittest

from test_execution_native import Bridge  # path bootstrap only, no Harness/device
from contract_examples import examples
from host_transport import ReadOnlyHostClient, LocalJSONChannel
from execution_host_readonly import OwnedReadOnlyEndpoint, METHODS, unique_object


class ReadOnlyEndpointTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.bridge=Bridge(self.tmp.name);self.bridge.initialize()
        self.owner=examples()['request']['owner'];self.held=True;self.stopped=False;self.reads=[]
        def status():self.reads.append('status');return dict(connected=False,source='SYNTHETIC')
        def publication():self.reads.append('publication');return None
        def operation(ident):
            self.reads.append(ident)
            return dict(operation_id=ident,native_return={'scheduled':True,'effect_confirmed':False},effect=None)
        self.endpoint=OwnedReadOnlyEndpoint(self.owner,lambda:self.held,lambda:self.stopped,status,publication,operation)
        self.client=ReadOnlyHostClient(self.bridge.store,self.endpoint.handle,self.owner,lambda:self.held)

    def test_actual_06_client_all_methods_and_idempotency(self):
        cap=self.client.call('capabilities');self.assertEqual(cap['response']['payload']['methods'],list(METHODS))
        status=self.client.call('status',idempotency_key='same')
        self.assertEqual(status,self.client.call('status',idempotency_key='same'))
        self.assertEqual(self.reads,['status'])
        self.assertEqual(self.client.call('read_latest_publication')['response']['status'],'unavailable')
        r=self.client.call('get_receipt',{'operation_id':'op1'})
        self.assertTrue(r['response']['payload']['scheduled']);self.assertFalse(r['response']['payload']['effect_confirmed'])
        self.assertEqual(self.client.call('get_effect',{'operation_id':'op1'})['response']['status'],'unavailable')
        self.assertEqual(self.bridge.get_state()['game_actions'],0)

    def test_local_json_socket_roundtrip_is_not_bbc_connection(self):
        errors=[]
        with socket.socket() as listener:
            listener.bind(('127.0.0.1',0));listener.listen(1);listener.settimeout(2)
            with socket.create_connection(listener.getsockname(),timeout=2) as client_socket:
                server_socket,_=listener.accept()
                def server():
                    with server_socket:
                        try:self.endpoint.serve_one(server_socket)
                        except Exception as exc:errors.append(str(exc))
                worker=threading.Thread(target=server);worker.start()
                client=ReadOnlyHostClient(self.bridge.store,LocalJSONChannel(client_socket),self.owner,lambda:True)
                answer=client.call('status');worker.join(timeout=3)
                self.assertFalse(worker.is_alive());self.assertEqual(errors,[])
                self.assertEqual(answer['status'],'returned');self.assertEqual(answer['response']['device_actions'],0)
                self.assertFalse(answer['response']['payload']['connected'])

    def test_unknown_methods_owner_stop_and_extra_args_rejected(self):
        for method in ('touch','release','launch','close','execute','eval'):
            with self.assertRaises(ValueError):self.client.call(method)
        for args in ({'path':'secret'},{'operation_id':'op','extra':1}):
            with self.assertRaises(ValueError):self.client.call('get_receipt',args)
        self.stopped=True;r=self.client.call('status');self.assertEqual(r['response']['status'],'rejected')
        self.assertEqual(self.reads,[])
        self.stopped=False
        wrong=deepcopy(self.owner);wrong['lease_id']='different'
        request=self.client.call('capabilities')['request'];request['expected_owner']=wrong
        self.assertEqual(self.endpoint.handle(request)['status'],'rejected')

    def test_lost_read_reply_is_uncertain_and_not_reissued(self):
        calls=[]
        def lost(request):calls.append(request);self.endpoint.handle(request);raise TimeoutError('synthetic lost reply')
        client=ReadOnlyHostClient(self.bridge.store,lost,self.owner,lambda:True)
        result=client.call('status',idempotency_key='lost')
        self.assertEqual(result['status'],'uncertain')
        self.assertEqual(client.call('status',idempotency_key='lost'),result)
        self.assertEqual(len(calls),1);self.assertEqual(self.reads,['status'])

    def test_python36_syntax_and_duplicate_json_rejected(self):
        path=Path(__file__).with_name('execution_host_readonly.py')
        ast.parse(path.read_text(encoding='utf-8'),feature_version=(3,6))
        with self.assertRaisesRegex(ValueError,'duplicate_json_key'):unique_object([('method','status'),('method','touch')])


if __name__=='__main__':unittest.main()
