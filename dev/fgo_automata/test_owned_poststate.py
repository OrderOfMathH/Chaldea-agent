"""Original service/store/session with injected device bytes; no real device."""
import hashlib,json,struct,unittest,uuid
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from test_task_bootstrap import BootstrapTests,COPY,BUDGET
from test_execution_entry_trial import EntryTrialTests as E
from test_capture_cost import BundleDevice
from execution_owned_runtime import OwnedRuntime
from owned_task_loop import consume_native,record
from task_owner_host import capture_entry_poststate,ENTRY_POSTSTATE_SCOPE_SCHEMA
from task_bootstrap import write
from device_session import DeviceSession


class RawBundle(BundleDevice):
    def __call__(self,args,timeout=5):
        if 'screencap' in args:
            self.calls.append(args)
            if self.on_capture:self.on_capture()
            return struct.pack('<IIII',320,180,1,1)+bytes([1,20,200,255])*(320*180)
        return super().__call__(args,timeout)


class PoststateTests(unittest.TestCase):
    bind=E.bind;frame=E.frame;nav=E.nav;good=E.good;authorization=E.authorization;start_entry=E.start_entry

    def setUp(self):
        self.f=BootstrapTests();self.f.setUp();self.addCleanup(self.f.doCleanups)
        self.service=self.f.service;self.c=self.f.c;self.c.fake=RawBundle();self.fake=self.c.fake
        self.t=self.service.start_t1_trial(COPY,self.f.scope,self.f.binding,'offline-poststate',BUDGET,mode='offline_t1')
        self.ident=self.t['task_id'];bridge=self.service._bridge(self.ident)
        self.plan=self.f.plan;self.s=self.factory(install=str(self.c.root),instance=2,directory=self.c.root/'old-owner',
            command_timeout_seconds=5,binding_query='bundled_v1',capture_encoding='adb_raw_rgba_v1',deadline=None)
        self.r=OwnedRuntime(bridge,self.s,self.f.scope,mode='offline')
        self.h=SimpleNamespace(b=bridge,state=lambda:bridge.get_state(),plan=self.plan)
        self.sequence=0;self.colors='QABAA';self.bind()
        self.r.authorize_trial(self.authorization('support_list'));self.start_entry()
        consume_native(self.r,self.nav('support_list','select_support'))
        frame=self.r.capture('fake-poststate')
        record(self.r,'support_after_input_captured',action=self.r.entry_session.state['pending'],frame=frame,effect_verified=False)
        self.r.stop();self.s.disconnect();self.service.stop_task(self.ident)
        write(self.service.directory/'session-host/state.json',dict(task_id=self.ident,phase='stopped',owner_released=True,lease_held=False,device_connected=False))
        entry=Path(self.h.state()['entry_session_path'])/'state.json';now=self.c.now()
        self.scope=dict(schema=ENTRY_POSTSTATE_SCOPE_SCHEMA,scope_id=uuid.uuid4().hex,root=str(self.service.directory),task_id=self.ident,
            action_id=self.r.entry_session.state['pending']['action_id'],entry_sha256=hashlib.sha256(entry.read_bytes()).hexdigest(),binding=self.t['binding'],
            device_config=dict(install=str(self.c.root),instance=2,command_timeout_seconds=5,binding_query='bundled_v1',capture_encoding='adb_raw_rgba_v1'),
            operator='OFFLINE',authorization_ref='SYNTHETIC-not-user-permission',issued=now,expires=dict(now,now_ms=now['now_ms']+30000),max_frames=2)
        self.path=self.c.root/'poststate-scope.json';self.factory_calls=0

    def factory(self,**config):
        directory=config.pop('directory');config.pop('deadline',None)
        s=DeviceSession(config,directory,'offline-poststate',runner=self.fake,clock_source=self.c.now,
            conflicts=lambda:[],lease_root=self.c.root/'same-lease')
        self.addCleanup(s.disconnect);s.connect();self.latest=s;return s

    def call(self):
        write(self.path,self.scope)
        with patch('clock_contract.read_clock',side_effect=self.c.now):
            return capture_entry_poststate(self.path,session_factory=self.factory)

    def test_two_readonly_frames_preserve_STOP_ticket_cursor_budget_and_duplicate(self):
        before=self.h.state();budget=self.service.family_budget(self.ident)
        entry=(Path(before['entry_session_path'])/'state.json').read_bytes();taps=sum('tap' in a for a in self.fake.calls)
        result=self.call();after=self.h.state()
        self.assertEqual(len(result['frames']),2);self.assertFalse(result['effect_verified']);self.assertFalse(result['executor_attached'])
        self.assertEqual((Path(before['entry_session_path'])/'state.json').read_bytes(),entry)
        self.assertTrue(self.h.b.store.stop_file.exists());self.assertEqual(after['cursor'],before['cursor'])
        self.assertEqual(self.service.family_budget(self.ident)['used']['timeout_ms']-budget['used']['timeout_ms'],30000)
        self.assertEqual(sum('tap' in a for a in self.fake.calls),taps)
        n=len(self.fake.calls);self.assertEqual(self.call()['status'],'already_reserved_no_automatic_reconnect');self.assertEqual(len(self.fake.calls),n)

    def test_stale_scope_and_wrong_ticket_do_not_connect(self):
        for key,value in [('action_id','wrong'),('entry_sha256','changed')]:
            old=self.scope[key];self.scope[key]=value;n=len(self.fake.calls)
            with self.assertRaisesRegex(ValueError,'exact_returned'):self.call()
            self.assertEqual(len(self.fake.calls),n);self.scope[key]=old
        self.scope['expires']['now_ms']=self.scope['issued']['now_ms']
        with self.assertRaisesRegex(ValueError,'expired'):self.call()

    def test_changed_binding_and_new_STOP_reject_without_input(self):
        self.fake.ps='PID NAME\n111 com.aniplex.fategrandorder'
        with self.assertRaisesRegex(ValueError,'binding_changed'):self.call()
        self.assertIsNone(self.latest.runtime_holder)

    def test_new_STOP_while_capturing_is_not_old_STOP_bypass(self):
        self.fake.on_capture=lambda:self.h.b.store.stop()
        with self.assertRaisesRegex(ValueError,'new_STOP'):self.call()
        self.assertIsNone(self.latest.runtime_holder)


if __name__=='__main__':unittest.main()
