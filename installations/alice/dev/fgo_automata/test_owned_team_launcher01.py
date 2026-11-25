"""Launcher configuration only; no owner launch, device or game input."""
from contextlib import redirect_stdout
import importlib.util,io,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from task_service import TaskService
from task_bootstrap import validate_local_execution
from turn_plan import load_plan
from legacy import digest

ROOT=Path(__file__).resolve().parents[2]
spec=importlib.util.spec_from_file_location('team_launcher_under_test',ROOT/'tools/run_owned_team01.py')
launcher=importlib.util.module_from_spec(spec);spec.loader.exec_module(launcher)
PLAN=ROOT/'dev/fgo_automata/plans/bbc-basic-np-np-q-20261105.draft.json'


class TeamLauncherTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name)
        install=self.root/'nx_main';install.mkdir()
        for name in ('adb.exe','MuMuManager.exe'):(install/name).touch()
        self.service=TaskService(self.root/'tasks');self.plan=load_plan(PLAN)
        scope=dict(first_turn=1,last_turn=1,plan_sha256=digest(self.plan))
        checked=self.service.preflight(PLAN,scope)
        budget=dict(max_inputs=50,timeout_ms=600000,close=0,launch=0,entries=1,retreats=0,
            support_refreshes=1,ap=0,refills=0,quartz=0,command_spells=0)
        self.task=self.service.start_t1_trial(PLAN,scope,checked['binding'],'synthetic-team-launch',budget)
        self.tid=self.task['task_id']
        self.now=dict(host_id='synthetic-host',boot_id='synthetic-boot',domain_id='synthetic-domain',
            source='synthetic-clock',unit='ms',now_ms=1000)
        self.end=dict(self.now,now_ms=61000)

    def select(self):
        return self.service.select_support_policy(self.tid,'explicit-strict-405900','strict',
            dict(kind='current_user_choice',text='SYNTHETIC strict 405900',reference='offline-test',run_generation=0),
            {},self.now,self.end)

    def launch_configuration(self):
        argv=['run_owned_team01.py','--task-id',self.tid,'--authorization-ref','SYNTHETIC',
            '--operator','offline-test','--output',str(self.root/'output'),'--install',str(self.root),
            '--instance','2','--role','team_open_master_equipment','--capture-encoding','mumu_native_rgba_v1',
            '--root',str(self.service.directory),'--validate-only']
        original_row=self.service._row
        def fixture_continuation(db,task_id):
            # Only the configuration precondition is synthetic. This test does
            # not claim a reviewed checkpoint or construct an OwnedRuntime.
            row=original_row(db,task_id);row['continuation_parent']={'task_id':'synthetic-parent'};return row
        with patch.object(launcher,'TaskService',return_value=self.service),\
                patch.object(launcher,'read_clock',return_value=self.now),\
                patch('task_bootstrap.read_clock',return_value=self.now),\
                patch.object(launcher,'reader'),patch.object(launcher,'request_owner') as launch,\
                patch.object(self.service,'_row',side_effect=fixture_continuation),\
                patch('sys.argv',argv),redirect_stdout(io.StringIO()):
            launcher.main();launch.assert_not_called()
        return json.loads((self.root/'output/scope.json').read_bytes())

    def test_current_strict_405900_configuration_passes_without_changing_policy(self):
        selected=self.select();scope=self.launch_configuration();local=scope['local_execution']
        self.assertEqual(local['support_policy'],dict(schema='automata-run-support-reference06-1',
            request_id='explicit-strict-405900'))
        self.assertNotIn('temporary_support',local)
        self.assertEqual(local['trial']['leaf_limits'],{'team_open_master_equipment':1})
        self.assertEqual(local['trial']['max_inputs'],1);self.assertFalse(any(local['trial']['costs'].values()))
        state=self.service._bridge(self.tid).get_state()
        self.assertEqual(state['support_policy06'],selected)
        self.assertEqual(selected['snapshot']['conditions']['servant_id']['value'],405900)
        self.assertEqual(selected['mode'],'strict');self.assertEqual(selected['overrides'],{})

    def test_no_current_selection_is_an_explicit_error(self):
        with self.assertRaisesRegex(ValueError,'choice_required_before_team_preparation'):
            self.launch_configuration()
        self.assertNotIn('support_policy06',self.service._bridge(self.tid).get_state())

    def test_expired_or_shorter_policy_is_not_renewed(self):
        selected=self.select()
        with self.assertRaisesRegex(ValueError,'support_policy_expired'):
            launcher.selected_support_reference(self.service,self.tid,self.end,dict(self.end,now_ms=70000))
        with self.assertRaisesRegex(ValueError,'support_policy_expires_before_scope'):
            launcher.selected_support_reference(self.service,self.tid,self.now,dict(self.end,now_ms=62000))
        self.assertEqual(self.service._bridge(self.tid).get_state()['support_policy06'],selected)

    def test_parent_bound_policy_is_not_reused_for_this_task(self):
        selected=self.select();selected['task_id']='parent-task'
        selected['sha256']=digest({k:v for k,v in selected.items() if k!='sha256'})
        bridge=self.service._bridge(self.tid)
        with bridge.store.transaction() as db:
            state=bridge.store.state(db);state['support_policy06']=selected;bridge.store.save(db,state)
        with self.assertRaisesRegex(ValueError,'support_policy_binding_changed'):
            launcher.selected_support_reference(self.service,self.tid,self.now,self.end)
        self.assertEqual(bridge.get_state()['support_policy06'],selected)

    def test_implemented_return_does_not_grant_return_in_an_open_only_scope(self):
        self.select();scope=self.launch_configuration()
        scope['local_execution']['trial']['leaf_limits']['team_return_master_equipment']=1
        scope['local_execution']['trial']['max_inputs']=2
        with self.service.registry.connect() as db:task=self.service._row(db,self.tid)
        task['continuation_parent']={'task_id':'synthetic-parent'}
        with self.assertRaisesRegex(ValueError,'team_preparation_single_open_only'):
            validate_local_execution(self.service,task,scope)


if __name__=='__main__':unittest.main()
