"""OFFLINE TEST HOST only: original 01 injected device/fields, no real executables.

Not used by session_cli or production. Fixture helper methods produce test
observations; request/native_step/check_effect all pass through actual 01 APIs.
"""
import argparse
import time
from pathlib import Path
from types import SimpleNamespace
from legacy import ROOT,digest
from test_execution_t1_recovery import T1RecoveryTests
from test_execution_owned_runtime import LifecycleFake
from task_service import TaskService
from task_session import SessionHost
from turn_plan import load_plan
from execution_trial import LEAVES

COPY=ROOT/'dev/fgo_automata/plans/alice-max-t1-independent-test-20261029.json'
BUDGET=dict(max_inputs=100,close=2,launch=2,entries=0,retreats=0,support_refreshes=0,ap=0,refills=0,quartz=0,command_spells=0,timeout_ms=600000)


class FixtureHost(SessionHost):
    def install_fixture(self):
        if self.phase=='reconciliation_required':return
        c=T1RecoveryTests();c.setUp();self.case=c
        # Keep fake PNGs, original 01 command receipts and lease identity inside
        # the test root so the final flat archive contains the actual bytes.
        c.root=self.service.directory/'fixture-owner';(c.root/'nx_main').mkdir(parents=True,exist_ok=True)
        for name in ('adb.exe','MuMuManager.exe'):(c.root/'nx_main'/name).touch()
        c.config['install']=str(c.root)
        c.fake=LifecycleFake();c.fake.size=(320,180)
        # The ORIGINAL 01 fixture is the only device factory in this test program.
        c.s=c.session();c.s.connect();c.plan=load_plan(COPY)
        scope=dict(first_turn=1,last_turn=1,plan_sha256=digest(c.plan));pre=self.service.executor.preflight(COPY,scope)
        task=self.service.start_t1_trial(COPY,scope,pre['binding'],'fixture-T1',BUDGET,mode='offline_t1')
        c.r=self.service.executor.attach_owned_runtime(task['task_id'],c.s,scope,mode='offline')
        b=c.r.bridge
        def state():
            with b.store.connect() as db:return b.store.state(db)
        c.h=SimpleNamespace(b=b,state=state,plan=c.plan);c.sequence=0;c.colors='QABAA';c.bind()
        now=c.s.clock();c.r.authorize_trial(dict(schema='automata-supervised-trial-1',task_binding=c.r.task_binding,
            scope=scope,owner=c.s.lease.owner,device=c.s.binding,clock={k:now[k] for k in ('host_id','boot_id','domain_id','unit')},
            expires_ms=now['now_ms']+500000,operator='offline-fixture',authorization_ref='synthetic-not-real-permission',
            evidence_kind='offline_fixture',leaf_limits={k:100 for k in LEAVES if k not in
                ('refresh_support','enter_quest','open_battle_menu','choose_retreat','confirm_retreat','open_same_quest','select_support','support_details','support_return','support_scroll')},max_inputs=100,
            action_refs=c.event['action_refs'],costs={k:0 for k in ('ap','entries','retreats','refills','quartz','command_spells')},
            initial_scene='battle_attack_marker',stop_at=dict(kind='scope_success')))
        self.accept_owner(task['task_id'],c.r)

    def _dispatch(self,method,args):
        c=getattr(self,'case',None)
        if method.startswith('fixture_'):
            if not c or self.phase!='active':raise ValueError('fixture_paused')
            if method=='fixture_frame':
                if c.r.event is None:c.bind()
                op=c.r.bridge.get_operation(args['operation_id']) if args.get('operation_id') else None
                return c.frame(op,scene=args.get('scene','battle_attack_marker'))
            if method=='fixture_effect':return c.effect(c.r.bridge.get_operation(args['operation_id']))
            if method=='fixture_recovery_contract':
                now=c.s.clock()
                return dict(authorization=dict(schema='automata-t1-lifecycle-trial-1',task_binding=c.r.task_binding,
                    scope=c.r.scope,owner=c.s.lease.owner,device=c.s.binding,
                    clock={k:now[k] for k in ('host_id','boot_id','domain_id','unit')},expires_ms=now['now_ms']+400000,
                    operator='offline',authorization_ref='synthetic-not-permission',evidence_kind='offline_fixture',
                    limits=dict(close=1,launch=1),stop_at='reconciled',failure_branch='probe'),
                    policy=dict(confidence=.95,stable_frames=2,stable_ms=10,max_gap_ms=1000,max_age_ms=1500,
                        deadline_ms=120000,exit_timeout_ms=1000,close_not_after_ms=now['now_ms']+60000))
            if method=='fixture_checkpoint':
                return c.complete_fields(c.frame(c.r.bridge.get_operation(args['operation_id'])))
            if method=='fixture_recovered':return c.recover_frame()
            if method=='fixture_lost_intent':
                op=c.r.request_native('lost-response-intent',c.frame())
                time.sleep(.25);return op
            if method=='fixture_counters':return dict(commands=len(c.fake.calls),device_session_id=c.s.session_id,
                                                      owner=c.s.lease.owner,lease_held=c.s.lease.held())
        return super()._dispatch(method,args)

    def close(self):
        try:super().close()
        finally:
            if hasattr(self,'case'):self.case.doCleanups()


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--root',required=True);p.add_argument('--lease-ms',type=int,default=5000);a=p.parse_args()
    host=FixtureHost(TaskService(a.root),client_lease_ms=a.lease_ms).start()
    try:host.install_fixture();host.serve()
    finally:
        if host.owner_context:host.close()
