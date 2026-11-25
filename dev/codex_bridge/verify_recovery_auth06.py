"""B6 authorization delta; guards precede imports, all Store roots are fixtures."""
import argparse,hashlib,json,os,sys,sqlite3,socket,subprocess,threading,unittest,time,traceback
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[2];APP=ROOT/'dev/fgo_automata';BRIDGE=Path(__file__).parent
HOME=BRIDGE/'evidence/t1_recovery_auth06_20261105'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def dump(p,v):p.write_text(json.dumps(v,ensure_ascii=False,indent=2),encoding='utf8')
def main():
    cli=argparse.ArgumentParser();cli.add_argument('--output',required=True);args=cli.parse_args()
    out=Path(args.output).resolve()
    if out.parent!=HOME.resolve() or out.exists():raise ValueError('new_isolated_recovery_run_required')
    out.mkdir(parents=True);denied=[]
    def deny(*a,**kw):denied.append(str(a[:1]));raise RuntimeError('offline_boundary')
    def writable(p):
        if isinstance(p,int):return
        if not Path(os.fsdecode(p)).resolve().is_relative_to(out):deny('outside-write:'+str(p))
    def audit(event,args):
        if event.startswith(('subprocess.','os.spawn','os.exec')) or event in ('os.system','os.startfile','socket.connect','socket.bind','socket.getaddrinfo'):deny(event)
        if event=='ctypes.dlopen' and any(x in str(args).lower() for x in ('mumu','adb','sdk')):deny(event)
        if event=='open':
            p,mode,flags=args
            if (isinstance(mode,str) and any(x in mode for x in 'wax+')) or (isinstance(flags,int) and flags&(os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC|os.O_APPEND)):writable(p)
        if event in ('os.mkdir','os.remove','os.rmdir','os.utime','os.chmod'):writable(args[0])
        if event=='os.rename':writable(args[0]);writable(args[1])
        if event in ('os.symlink','os.link'):deny(event)
        if event=='sqlite3.connect' and not Path(os.fsdecode(args[0])).resolve().is_relative_to(out):deny('real-sqlite')
    sys.addaudithook(audit);subprocess.Popen=deny;os.system=deny;socket.create_connection=deny
    sys.path[:0]=[str(BRIDGE),str(APP)]
    import recovery_auth01_candidate as candidate
    def protected():
        files=list((BRIDGE/'runs/tasks').rglob('*'))+list(APP.glob('*.py'))+list((APP/'plans').glob('alice-max-t1*.json'))
        return {str(p.relative_to(ROOT)):dict(sha256=sha(p),mtime_ns=p.stat().st_mtime_ns) for p in sorted(set(files)) if p.is_file()}
    before=protected();dump(out/'protected-before.json',before)
    pins=candidate.build(out/'candidate01');sys.path.insert(0,str(out/'candidate01'))
    import device_session,mumu_lifecycle
    device_session.DeviceSession.__init__=deny;device_session.OwnedAdbTransport.__init__=deny
    mumu_lifecycle.MuMuLifecycle.__init__=deny;device_session.command=deny;mumu_lifecycle.command=deny
    sys.modules['task_owner_host']=SimpleNamespace(LOCAL_T1_SCOPE_SCHEMA='automata-supervised-t1-local-1')
    # legacy.py legitimately inserts APP first. Load exact reviewed candidates,
    # not an ambiguous sys.path shadow, before constructing the public service.
    import importlib.util
    for filename in candidate.BASE:
        name=filename[:-3];spec=importlib.util.spec_from_file_location(name,out/'candidate01'/filename)
        module=importlib.util.module_from_spec(spec);sys.modules[name]=module;spec.loader.exec_module(module)
        assert Path(module.__file__).resolve().is_relative_to(out/'candidate01')
    from task_service import TaskService
    from task_bootstrap import prepare_local_grants,scope_template,validate_scope,RECOVERY_SCOPE_SCHEMA,with_recovery_authority
    from legacy import digest
    from turn_plan import load_plan
    import execution_trial as trial,execution_t1_recovery as life,recovery_auth06 as auth
    planpath=APP/'plans/alice-max-t1-independent-test-20261029.json'
    seq=0
    class Tests(unittest.TestCase):
        def setUp(self):
            nonlocal seq
            seq+=1;self.root=out/('case-'+str(seq));self.root.mkdir();self.service=TaskService(self.root/'service')
            self.plan=load_plan(planpath);scope=dict(first_turn=1,last_turn=1,plan_sha256=digest(self.plan))
            binding=self.service.executor.preflight(planpath,scope)['binding']
            budget=dict(max_inputs=60,timeout_ms=60000,close=2,launch=2,entries=1,retreats=1,support_refreshes=1,
                ap=5,refills=0,quartz=0,command_spells=0)
            t=self.service.start_t1_trial(planpath,scope,binding,'isolated-start',budget);self.id=t['task_id'];self.b=self.service._bridge(self.id)
            self.now=dict(host_id='fixture',boot_id='fixture',domain_id='fixture',unit='ms',now_ms=1000)
            self.held=True;self.calls=[];self.installs=[]
            self.session=SimpleNamespace(mutex=threading.RLock(),clock=lambda:deepcopy(self.now),
                lease=SimpleNamespace(owner={'id':'fixture-owner'},held=lambda:self.held),
                binding=dict(instance_identity='fixture',serial='fixture',android_boot_id='fixture',package='com.aniplex.fategrandorder',app_pids=['fixture']),
                session_id='fixture-device-session',lifecycle_generation=0)
            self.r=SimpleNamespace(bridge=self.b,session=self.session,scope=scope,generation=0,mode='offline',entry_session=None,
                frames={},native_publications={},event=None,lifecycle_timing=None,lifecycle_frame_id=None)
            def read():
                with self.b.store.connect() as db:return self.b.store.state(db)
            def check():
                s=read()
                if self.b.store.stop_file.exists() or not self.held:raise ValueError('fixture_STOP_or_lock_lost')
                return s
            self.r._state=read;self.r._check=check
            self.r.task_binding={k:read()[k] for k in ('session_id','plan_sha256','quest_attempt_id')}
            self.r.authorize_trial=lambda a:(self.installs.append('nav'),trial.install(self.r,a))[1]
            self.r.authorize_t1_recovery=lambda a:(self.installs.append('life'),life.authorize(self.r,a))[1]
            def controlled(action,expected,**kw):
                kw['before_dispatch']();self.calls.append('synthetic-'+action)
                self.session.binding['app_pids']=[] if action=='close' else ['fixture-relaunched']
                self.session.lifecycle_generation+=1
                return dict(status='app_closed_observed' if action=='close' else 'app_running_observed',binding=deepcopy(self.session.binding))
            self.session.controlled_app=controlled
            with patch('task_bootstrap.read_clock',return_value=self.now):self.scope=scope_template(self.service,self.id)
            folder=self.root/'install/nx_main';folder.mkdir(parents=True)
            for name in ('adb.exe','MuMuManager.exe'):(folder/name).write_bytes(b'non executable fixture')
            self.scope.update(schema=RECOVERY_SCOPE_SCHEMA,issued=deepcopy(self.now),expires=dict(self.now,now_ms=31000),
                permission='supervised_t1_local',operator='fixture-operator',user_authorization_ref='explicit-isolated-calibration',max_frames=20)
            self.scope['device_config']['install']=str(folder.parent)
            policy=dict(confidence=.95,stable_frames=2,stable_ms=100,max_gap_ms=200,max_age_ms=1000,
                deadline_ms=20000,exit_timeout_ms=5000,close_not_after_ms=20000)
            basis=dict(kind='bounded_calibration',reference='fixture-only-no-real-window',fields={k:dict(value=v,
                unit='ratio' if k=='confidence' else 'frames' if k=='stable_frames' else 'ms',source_ref='explicit fixture configuration:'+k) for k,v in policy.items()})
            costs={k:0 for k in auth.COSTS}
            ceiling=dict(schema=auth.CEILING,lifecycle=dict(close=2,launch=2,failure_branch='either',stop_at='reconciled',
                local_timing_policy=policy,timing_basis=basis),navigation=dict(max_inputs=2,leaf_limits={'recovery_continue':2},costs=costs,
                    initial_scene='continue_battle',stop_at={'kind':'scope_success'}),
                reentry=dict(max_inputs=10,leaf_limits={'open_battle_menu':1,'choose_retreat':1,'confirm_retreat':1,'open_same_quest':1,'enter_quest':1},
                    costs=dict(costs,ap=5,entries=1,retreats=1),initial_scene='battle_attack_marker',stop_at={'kind':'scope_success'}),
                post_enter='pause_reconcile_no_transfer')
            refs=[a['action_id'] for a in self.plan['turns'][0]['regular_actions']]+[g['group_id'] for g in self.plan['turns'][0]['groups']]
            self.scope['local_execution']=dict(trial=dict(max_inputs=20,leaf_limits={'skill':9,'target':9,'inspect_cards':2},costs=costs,
                action_refs=refs,initial_scene='battle_attack_marker',stop_at={'kind':'scope_success'}),
                lifecycle=dict(close=0,launch=0,failure_branch='either',stop_at='reconciled'),
                entry=dict(quest_label='synthetic original T1',entry_mode='player_selected_initial',region='JP',allow_apples=False),
                support_policy=None,ap_amendment_id=None,stop_at='T1_success_then_observe_T2_no_input',recovery_authority=ceiling)
            self.mutate(lambda s:s.update(owned_runtime=dict(owner=self.session.lease.owner,scope=scope,pending=None,requests={},generation=0)))
            legacy_scope=deepcopy(self.scope);legacy_scope['schema']='automata-task-owner-launch-scope-1'
            legacy_scope['local_execution'].pop('recovery_authority')
            self.scope=with_recovery_authority(self.service,self.id,legacy_scope,ceiling,self.now)
            self.grants=prepare_local_grants(self.service,self.id,self.r,self.scope);self.r.authorize_trial(self.grants['trial'])
            self.attack('attack-fixture')
            self.original=deepcopy(read()['supervised_trial'])
        def mutate(self,fn):
            with self.b.store.transaction() as db:s=self.b.store.state(db);fn(s);self.b.store.save(db,s)
        def attack(self,ident):
            group=self.plan['turns'][0]['groups'][0]
            with self.b.store.transaction() as db:
                op=dict(operation_id=ident,idempotency_key=ident,status='intent',action=dict(kind='attack',group_id=group['group_id'],
                    semantic=deepcopy(group['attack_sequence'])),native_steps=[])
                self.b.store.save_operation(db,op);s=self.b.store.state(db);s.update(pending_operation=ident,phase='regular');self.b.store.save(db,s)
        def req(self,purpose='recovery',ident='grant-1'):
            request=self.service.prepare_recovery_authorization(self.id,self.r,purpose)
            return request,self.service.request_recovery_authorization(self.id,ident,self.r,request)
        def reentry(self):
            with self.b.store.transaction() as db:
                s=self.b.store.state(db);op=self.b.store.operation(db,operation_id=s['pending_operation']);op['status']='effect_confirmed';self.b.store.save_operation(db,op)
                s.update(pending_operation=None,phase='reentry_required',reason='local_reentry_required_missing_cards');self.b.store.save(db,s)
        def failure_fixture(self):
            # EXPLICIT synthetic original-result fixture, not a visual acceptance.
            with self.b.store.transaction() as db:
                s=self.b.store.state(db);attack=s['pending_operation'];op=self.b.store.operation(db,operation_id=attack)
                op['status']='effect_confirmed';self.b.store.save_operation(db,op)
                restore=dict(operation_id='restore-fixture',idempotency_key='restore-fixture',status='intent',action={'kind':'restore'},native_steps=[])
                self.b.store.save_operation(db,restore)
                request=dict(captured_ms=self.now['now_ms'])
                s.update(phase='recovering',pending_operation='restore-fixture',t1_recovery=dict(attack_id=attack,restore_id='restore-fixture',
                    failure=dict(request=request),policy=deepcopy(s['t1_lifecycle_trial']['authorization']['local_timing_policy']),
                    close=None,launch=None,commit=None))
                self.b.store.save(db,s)
        def test_public_install_exact_policy_no_battle_mutation(self):
            request,receipt=self.req();self.assertEqual(receipt['status'],'installed')
            state=self.r._state();self.assertEqual(state['supervised_trial'],self.original)
            self.assertEqual(state['t1_lifecycle_trial']['authorization']['local_timing_policy'],request['allocation']['lifecycle']['local_timing_policy'])
            self.assertEqual(self.service.family_budget(self.id)['used']['max_inputs'],0)
            self.assertEqual(self.calls,[]);dump(self.root/'request.json',request);dump(self.root/'receipt.json',receipt)
        def test_same_id_conflict_and_reply_lost_inspect_only(self):
            req=self.service.prepare_recovery_authorization(self.id,self.r,'recovery');actual=self.r.authorize_trial
            def lost(a):actual(a);raise RuntimeError('synthetic reply lost after commit')
            self.r.authorize_trial=lost
            first=self.service.request_recovery_authorization(self.id,'lost',self.r,req);self.assertEqual(first['status'],'uncertain')
            count=len(self.installs);again=self.service.request_recovery_authorization(self.id,'lost',self.r,req)
            self.assertEqual(again['status'],'installed');self.assertEqual(len(self.installs),count)
            changed=deepcopy(req);changed['expires']['now_ms']-=1
            with self.assertRaises(ValueError):self.service.request_recovery_authorization(self.id,'lost',self.r,changed)
        def test_before_install_loss_no_retry(self):
            req=self.service.prepare_recovery_authorization(self.id,self.r,'recovery')
            def lost(a):raise RuntimeError('installer not known to have returned')
            self.r.authorize_t1_recovery=lost
            self.assertEqual(self.service.request_recovery_authorization(self.id,'lost',self.r,req)['status'],'uncertain')
            self.assertTrue(self.service.request_recovery_authorization(self.id,'lost',self.r,req)['reconciliation_required'])
            self.assertIsNone(self.r._state().get('t1_lifecycle_trial'))
        def test_old_trial_immutable_and_forged_installer(self):
            changed=deepcopy(self.original['authorization']);changed['leaf_limits']['recovery_continue']=1
            with self.assertRaisesRegex(ValueError,'trial_immutable'):self.r.authorize_trial(changed)
            changed['recovery_authority06']='forged';changed['recovery_kind06']='navigation'
            with self.assertRaises(ValueError):self.r.authorize_trial(changed)
            self.assertEqual(self.r._state()['supervised_trial'],self.original)
        def test_ordinary_T1_no_recovery_entitlement(self):
            trial.check(self.r,'skill',self.plan['turns'][0]['regular_actions'][0]['action_id'])
            for role in ('recovery_continue','confirm_retreat','enter_quest'):
                with self.assertRaises(ValueError):trial.check(self.r,role)
            with self.assertRaises(ValueError):life.check(self.r)
        def test_CAS_wrong_plan_owner_attempt_generation_and_budget(self):
            req=self.service.prepare_recovery_authorization(self.id,self.r,'recovery')
            for key in ('owner','task_binding','party_generation','binding','stop_stamp','family_stop_stamps'):
                bad=deepcopy(req);bad['context'][key]='wrong'
                with self.subTest(key=key),self.assertRaises(ValueError):self.service.request_recovery_authorization(self.id,'bad-'+key,self.r,bad)
            bad=deepcopy(req);bad['expected_family_budget_sha256']='0'*64
            with self.assertRaises(ValueError):self.service.request_recovery_authorization(self.id,'bad-budget',self.r,bad)
            self.assertFalse(self.r._state().get('recovery_requests06'))
        def test_expiry_STOP_lock_and_unresolved_rejected(self):
            req=self.service.prepare_recovery_authorization(self.id,self.r,'recovery')
            self.now['now_ms']=31001
            with self.assertRaises(ValueError):self.service.request_recovery_authorization(self.id,'expired',self.r,req)
            self.now['now_ms']=1000;self.held=False
            with self.assertRaises(ValueError):self.service.request_recovery_authorization(self.id,'lock',self.r,req)
            self.held=True;self.mutate(lambda s:s['owned_runtime'].update(pending='unknown'))
            with self.assertRaises(ValueError):self.service.request_recovery_authorization(self.id,'pending',self.r,req)
            self.mutate(lambda s:s['owned_runtime'].update(pending=None));self.b.store.stop_file.write_text('isolated STOP')
            with self.assertRaises(ValueError):self.service.request_recovery_authorization(self.id,'stop',self.r,req)
        def test_real_installers_coexist_original_reservation_accounting(self):
            self.reentry();req,row=self.req('reentry');self.assertEqual(row['status'],'installed')
            frame=dict(scene='battle_attack_marker',frame_id='synthetic-reentry-frame')
            aid=self.plan['turns'][0]['regular_actions'][0]['action_id']
            trial.reserve(self.r,'ordinary-1','skill',aid,frame,[0,0])
            trial.reserve(self.r,'retreat-1','confirm_retreat',None,frame,[0,0],{'retreats':1})
            trial.reserve(self.r,'enter-1','enter_quest',None,frame,[0,0],{'entries':1,'ap':5})
            shared=self.service.family_budget(self.id);self.assertEqual(shared['used']['max_inputs'],3)
            self.assertEqual(shared['used']['retreats'],1);self.assertEqual(shared['used']['entries'],1);self.assertEqual(shared['used']['ap'],5)
            self.assertEqual(self.r._state()['supervised_trial']['used'],1)
            for role in ('confirm_retreat','enter_quest'):
                with self.assertRaises(ValueError):trial.reserve(self.r,role+'-again',role,None,frame,[0,0])
            self.assertEqual(self.service.family_budget(self.id),shared)
        def test_close_launch_then_continue_counts_no_device(self):
            self.req();self.failure_fixture()
            life.lifecycle(self.r,'close');life.lifecycle(self.r,'launch')
            frame=dict(scene='continue_battle',frame_id='synthetic-continue')
            trial.reserve(self.r,'continue-1','recovery_continue',None,frame,[0,0])
            budget=self.service.family_budget(self.id)
            self.assertEqual((budget['used']['close'],budget['used']['launch'],budget['used']['max_inputs']),(1,1,1))
            self.assertEqual(self.calls,['synthetic-close','synthetic-launch'])
            life.lifecycle(self.r,'close');life.lifecycle(self.r,'launch')
            self.assertEqual(len(self.calls),2)
            with self.assertRaises(ValueError):trial.reserve(self.r,'continue-1','recovery_continue',None,frame,[0,0])
            self.assertEqual(self.service.family_budget(self.id),budget)
        def test_lifecycle_reply_lost_charged_once_no_redispatch(self):
            self.req();self.failure_fixture()
            def lost(action,expected,**kw):
                kw['before_dispatch']();self.calls.append('synthetic-lost-'+action)
                raise RuntimeError('synthetic lifecycle reply unavailable')
            self.session.controlled_app=lost
            with self.assertRaises(RuntimeError):life.lifecycle(self.r,'close')
            self.assertEqual(self.r._state()['phase'],'uncertain')
            before=self.service.family_budget(self.id)
            self.assertEqual(before['used']['close'],1)
            with self.assertRaises(ValueError):life.lifecycle(self.r,'close')
            self.assertEqual(self.calls,['synthetic-lost-close'])
            self.assertEqual(self.service.family_budget(self.id),before)
            self.assertTrue(self.service.inspect_recovery_authorization(self.id,'grant-1',self.r)['reconciliation_required'])
        def test_generation_cannot_be_relabelled_without_close_receipt(self):
            self.req();self.failure_fixture();self.mutate(lambda s:s.update(party_generation=s['party_generation']+1))
            with self.assertRaises(ValueError):life.lifecycle(self.r,'close')
            self.assertEqual(self.calls,[])
        def test_overallocation_no_new_intent(self):
            req=self.service.prepare_recovery_authorization(self.id,self.r,'recovery')
            self.mutate(lambda s:s['supervised_trial']['authorization'].update(max_inputs=60))
            with self.assertRaises(ValueError):self.service.request_recovery_authorization(self.id,'too-many',self.r,req)
            self.assertFalse(self.r._state().get('recovery_requests06'))
        def test_timing_sources_units_and_production_block(self):
            c=self.scope['local_execution']['recovery_authority'];a=c['lifecycle'];p=a['local_timing_policy'];b=a['timing_basis']
            self.assertTrue(auth.timing(p,b,self.now,31000)['config_valid'])
            with self.assertRaisesRegex(ValueError,'actual_window'):auth.timing(p,b,self.now,31000,production=True)
            for key,value in (('max_age_ms',1501),('close_not_after_ms',1000),('deadline_ms',float('nan')),('stable_frames',True)):
                changed=deepcopy(p);changed[key]=value
                with self.subTest(key=key),self.assertRaises(ValueError):auth.timing(changed,b,self.now,31000)
            bad=deepcopy(b);bad['fields']['stable_ms']['unit']='seconds'
            with self.assertRaises(ValueError):auth.timing(p,bad,self.now,31000)
        def test_scope_v1_zero_compatible_nonzero_explicit_error(self):
            scope=deepcopy(self.scope);scope['schema']='automata-task-owner-launch-scope-1';scope['local_execution'].pop('recovery_authority')
            validate_scope(self.service,self.id,scope,self.now)
            scope['local_execution']['lifecycle'].update(close=1,launch=1)
            with self.assertRaisesRegex(ValueError,'independent_scope_v2'):validate_scope(self.service,self.id,scope,self.now)
        def test_scope_helper_no_renewal_aggregate_or_apple_or_support_escalation(self):
            original=deepcopy(self.scope);ceiling=deepcopy(original['local_execution']['recovery_authority'])
            result=with_recovery_authority(self.service,self.id,original,ceiling,self.now)
            self.assertEqual(original,self.scope);self.assertEqual(result,self.scope)
            for change in ('over_inputs','apple','reborrow'):
                bad=deepcopy(ceiling)
                if change=='over_inputs':bad['reentry']['max_inputs']=60
                elif change=='apple':bad['reentry']['costs']['refills']=1
                else:bad['reentry']['leaf_limits']['select_support']=1
                with self.subTest(change=change),self.assertRaises(ValueError):
                    with_recovery_authority(self.service,self.id,original,bad,self.now)
            self.assertEqual(self.scope,original)
        def test_missing_01_consumer_refuses_before_intent(self):
            req=self.service.prepare_recovery_authorization(self.id,self.r,'recovery')
            with patch.object(trial,'RECOVERY_AUTH06_SCHEMA',None),self.assertRaisesRegex(ValueError,'consumer_missing'):
                self.service.request_recovery_authorization(self.id,'missing',self.r,req)
            self.assertFalse(self.r._state().get('recovery_requests06'))
        def test_after_install_owner_expiry_STOP_inspect_and_no_dispatch(self):
            self.req();before=self.service.family_budget(self.id);n=len(self.installs)
            self.session.lease.owner={'id':'wrong-owner'}
            self.assertEqual(self.service.inspect_recovery_authorization(self.id,'grant-1',self.r)['status'],'blocked')
            self.session.lease.owner={'id':'fixture-owner'};self.now['now_ms']=31001
            self.assertEqual(self.service.inspect_recovery_authorization(self.id,'grant-1',self.r)['status'],'blocked')
            self.now['now_ms']=1000;self.b.store.stop_file.write_text('isolated STOP')
            self.assertEqual(self.service.inspect_recovery_authorization(self.id,'grant-1',self.r)['status'],'blocked')
            self.assertEqual(self.installs.__len__(),n);self.assertEqual(self.calls,[])
            self.assertEqual(self.service.family_budget(self.id),before)
        def test_original_enter_receipt_expires_without_new_attempt_grant(self):
            self.reentry();self.req('reentry');trial.reserve(self.r,'enter-final','enter_quest',None,
                dict(scene='battle_attack_marker',frame_id='synthetic'),[0,0],{'entries':1,'ap':5})
            s=self.r._state();before=deepcopy(s);after=dict(quest_attempt_id='new-attempt',party_generation=s['party_generation']+1,card_generation=s['card_generation']+1)
            h=dict(after_context=after,entry_effect=dict(action=dict(kind='enter_quest',action_id='enter-final'),effect_verified=True,frame_id='original-effect-fixture',after_context=after))
            auth.note_enter(self.r,s,h);self.assertFalse(s['recovery_post_enter06']['automatic_transfer'])
            self.assertEqual(s['supervised_trial'],before['supervised_trial']);self.assertEqual(s['recovery_trials06'],before['recovery_trials06'])
            self.mutate(lambda state:state.update(s,quest_attempt_id='new-attempt'))
            self.r.task_binding['quest_attempt_id']='new-attempt'
            with self.assertRaises(ValueError):trial.check(self.r,'enter_quest')
            import owned_task_loop
            self.assertEqual(owned_task_loop.capture_context_reason(self.r),'reentry_scope_ended_reconcile_new_authority')
        def test_exported_schema_and_public_requests(self):
            # Reuse already installed pure schema package; no installation/network.
            sys.path.append(str(BRIDGE/'.venv/Lib/site-packages'))
            from jsonschema import Draft202012Validator,ValidationError
            import recovery_schema06
            schemas=recovery_schema06.build()
            for name,schema in schemas.items():
                self.assertEqual(json.loads((BRIDGE/'schemas'/name).read_text(encoding='utf8')),schema)
                Draft202012Validator.check_schema(schema)
            Draft202012Validator(schemas['task-owner-launch-scope-v2.schema.json']).validate(self.scope)
            validate=Draft202012Validator(schemas['t1-recovery-request.schema.json']).validate
            for purpose in ('recovery','reentry'):
                if purpose=='reentry':self.reentry()
                req=self.service.prepare_recovery_authorization(self.id,self.r,purpose);validate(req)
                dump(self.root/(purpose+'-request.json'),req)
                bad=deepcopy(req);bad['arbitrary_device_command']='not allowed'
                with self.assertRaises(ValidationError):validate(bad)
            dump(self.root/'scope-v2.json',self.scope)
        def test_consumer_hooks_use_service_and_no_repeated_arm_install(self):
            import owned_t1_recovery_loop as host
            result=host.ensure_authority(self.r,'recovery');self.assertEqual(result['status'],'installed')
            n=len(self.installs);host.ensure_authority(self.r,'recovery');self.assertEqual(len(self.installs),n)
            op=self.b.get_operation('attack-fixture')
            self.mutate(lambda s:s.update(t1_recovery=dict(attack_id='attack-fixture')))
            op['native_steps']=[dict(role='card_1')]
            host.arm_before_leaf(self.r,op,{}) # already armed: must not create another request/card action
            self.assertEqual(len(self.installs),n)
    start=time.perf_counter();log=out/'tests.log'
    with log.open('w',encoding='utf8') as stream:run=unittest.TextTestRunner(stream=stream,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Tests))
    after=protected();dump(out/'protected-after.json',after)
    changed=[k for k in sorted(set(before)|set(after)) if before.get(k)!=after.get(k)]
    files=[BRIDGE/n for n in ('recovery_auth06.py','recovery_auth01_candidate.py','task_bootstrap.py','task_service.py','verify_recovery_auth06.py','recovery_schema06.py')]
    files.extend(BRIDGE/'schemas'/n for n in ('t1-recovery-ceiling.schema.json','t1-recovery-request.schema.json','task-owner-launch-scope-v2.schema.json','task-owner-launch-scope.schema.json'))
    dump(out/'pins.json',{str(p.relative_to(ROOT)):sha(p) for p in files})
    result=dict(tests=run.testsRun,failures=len(run.failures),errors=len(run.errors),elapsed_s=time.perf_counter()-start,
        protected_count=len(before),changed=changed,denied=denied,real_device_connections=0,real_captures=0,game_inputs=0,
        real_lifecycle=0,model_calls=0,real_task_scope_writes=0,original_installers='isolated candidate from pinned original source',
        original_01_modified=False,timing_acceptance=False,synthetic_lifecycle_only=True)
    dump(out/'result.json',result);print(json.dumps(result,ensure_ascii=False))
    return 0 if run.wasSuccessful() and not changed and not denied else 1
if __name__=='__main__':raise SystemExit(main())
