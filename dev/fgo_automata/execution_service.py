"""05/06 callable plan/task API. Explicit offline mode, production fails closed.

Uses PlanBridge (original 06 store) and NativeStepRunner supplied by one owner.
No background worker, model session, device, capture or automatic fake fallback.
"""
from copy import deepcopy
import hashlib
import json
from pathlib import Path

from execution_plan import PlanBridge, plan_preflight, capability_matrix, PRODUCTION_BLOCKERS
from turn_plan import load_plan
from script_input import digest


class GeneralPlanService:
    def __init__(self,directory,clock=None):
        self.directory=Path(directory).resolve()
        self.clock=clock
        self._owned_runtimes={}

    def capabilities(self):
        return capability_matrix()

    def device_capabilities(self, backend='mumu_adb'):
        """05/06 discovery only: does not allocate an owner or start a device."""
        from device_session import capabilities
        return capabilities(backend)

    def owned_runtime_capabilities(self):
        from execution_owned_runtime import capabilities
        return capabilities()

    def start_result_review(self, saved, scope, expected):
        """Explicit local review task in the SAME Store; never an input task."""
        import uuid
        report=self.preflight(saved,scope,expected)
        if not report.get('binding') or report['binding']!=expected:
            return dict(status='blocked',error='saved_binding_required',task_created=False)
        path=Path(saved).resolve();raw=path.read_bytes();plan=load_plan(path)
        if hashlib.sha256(raw).hexdigest()!=expected['file_sha256'] or digest(plan)!=expected['plan_sha256']:
            return dict(status='blocked',error='saved_binding_changed',task_created=False)
        task_id=uuid.uuid4().hex
        b=PlanBridge(self.directory/task_id,**({'clock':self.clock} if self.clock else {}))
        b.initialize_plan(plan,scope,expected['file_sha256'],result_review_only=True)
        with b.store.transaction() as db:
            s=b.store.state(db);s.update(task_id=task_id,saved_binding=deepcopy(expected));b.store.save(db,s)
        return dict(status='offline_result_review_created',task_id=task_id,task_created=True,
                    execution_eligible=False,device_dispatch=False,progress=self.task_status(task_id))

    def result_capabilities(self):
        from execution_results import capabilities
        return capabilities()

    def start_trial(self, saved, scope, expected):
        """Creates an inert bounded task; the EXISTING owner authorizes leaves.

        This is not start_task production acceptance, and never uses fake mode.
        """
        import uuid
        report=self.preflight(saved,scope,expected)
        if report.get('status')!='offline_ready' or not expected or report.get('binding')!=expected:
            return dict(report,status='blocked',task_created=False)
        raw=Path(saved).read_bytes();plan=load_plan(saved)
        if hashlib.sha256(raw).hexdigest()!=expected['file_sha256'] or digest(plan)!=expected['plan_sha256']:
            return dict(status='blocked',error='saved_binding_changed',task_created=False)
        task_id=uuid.uuid4().hex
        b=PlanBridge(self.directory/task_id,**({'clock':self.clock} if self.clock else {}))
        b.initialize_plan(plan,scope,expected['file_sha256'],task_mode='supervised_trial')
        with b.store.transaction() as db:
            s=b.store.state(db);s.update(task_id=task_id,saved_binding=deepcopy(expected));b.store.save(db,s)
        return dict(status='trial_created_authorization_required',task_id=task_id,task_created=True,
                    production_accepted=False,device_dispatch=False,mode='supervised_trial')

    def attach_owned_runtime(self, task_id, session, scope, mode='production'):
        """Original task holds the returned handle. Does not create/connect a device."""
        from execution_owned_runtime import OwnedRuntime
        runtime=OwnedRuntime(self._bridge(task_id),session,scope,mode=mode)
        self._owned_runtimes[task_id]=runtime
        return runtime

    def start_entry_continuation(self,parent_task_id,target_task_id,reconciliation):
        """06's durable intent calls this once; no new attempt or device."""
        from execution_entry_continue import start
        return start(self,parent_task_id,target_task_id,reconciliation)

    def start_unissued_entry_continuation(self,parent_task_id,target_task_id,review):
        """06's single explicit target for an original proven pre-leaf rejection."""
        from execution_entry_continue import start_unissued
        return start_unissued(self,parent_task_id,target_task_id,review)

    def _bridge(self,task_id):
        if not isinstance(task_id,str) or len(task_id)!=32 or any(c not in '0123456789abcdef' for c in task_id):
            raise ValueError('invalid_task_id')
        path=self.directory/task_id
        if not (path/'bridge.sqlite3').is_file():raise ValueError('unknown_task_id')
        return PlanBridge(path,**({'clock':self.clock} if self.clock else {}))

    def preflight(self,saved,scope,expected=None):
        path=Path(saved).resolve()
        try:
            raw=path.read_bytes();plan=load_plan(path)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            return dict(schema_version='automata-task-preflight-1',status='blocked',binding=None,
                errors=deepcopy(getattr(exc,'diagnostics',[dict(code='invalid_saved_plan',path=str(path),message=str(exc))])),
                task_created=False,device_dispatch=False,game_actions=0)
        binding=dict(saved_path=str(path),file_sha256=hashlib.sha256(raw).hexdigest(),
            plan_sha256=digest(plan),plan_id=plan['plan_id'],revision=plan.get('revision'),scope=deepcopy(scope))
        checked=plan_preflight(plan,scope)
        if expected is not None and expected!=binding:
            checked.update(status='blocked',diagnostics=checked['diagnostics']+[
                dict(code='saved_binding_changed',layer='binding',path='binding',message='Saved plan/range changed; preflight again')])
        return dict(schema_version='automata-task-preflight-1',binding=binding,review=checked,
            status=checked['status'],task_created=False,device_dispatch=False,game_actions=0,
            api_owner='01',task_entry_owner='06',model_connected=False)

    def start_task(self,saved,scope,expected,mode='production'):
        """Production never falls back. Offline creation is a separate explicit choice."""
        checked=self.preflight(saved,scope,expected)
        if checked['status']!='offline_ready':return checked
        if expected is None:
            return dict(checked,status='blocked',errors=[dict(code='saved_binding_required',path='expected')])
        if mode!='offline':
            return dict(checked,status='unsupported',errors=[dict(code='production_prerequisite',feature=x)
                for x in PRODUCTION_BLOCKERS],task_created=False)
        # Read again and compare bytes at creation, not just a preflight report.
        path=Path(saved).resolve();raw=path.read_bytes();plan=load_plan(path)
        if hashlib.sha256(raw).hexdigest()!=checked['binding']['file_sha256'] or digest(plan)!=checked['binding']['plan_sha256']:
            return dict(checked,status='blocked',errors=[dict(code='saved_binding_changed')])
        import uuid
        task_id=uuid.uuid4().hex
        b=PlanBridge(self.directory/task_id,**({'clock':self.clock} if self.clock else {}))
        b.initialize_plan(plan,scope,checked['binding']['file_sha256'])
        with b.store.transaction() as db:
            state=b.store.state(db);state['task_id']=task_id;state['saved_binding']=checked['binding']
            b.store.save(db,state)
        return dict(schema_version='automata-task-start-1',status='offline_created',task_id=task_id,
            binding=checked['binding'],mode='offline_fake_only',task_created=True,device_dispatch=False,
            model_connected=False,game_actions=0,progress=self.task_status(task_id))

    def task_status(self,task_id):
        b=self._bridge(task_id);s=b.get_state()
        pending=b.get_operation(s['pending_operation']) if s['pending_operation'] else None
        with b.store.connect() as db:
            last=db.execute('SELECT seq,body FROM events ORDER BY seq DESC LIMIT 1').fetchone()
        return dict(schema_version='automata-task-status-1',task_id=task_id,status=s['phase'],
            binding=s['saved_binding'],quest_attempt_id=s['quest_attempt_id'],turn_id=s['turn_id'],
            turn_index=s['turn_index'],wave=s['wave'],battle_turn=s['turn'],cursor=s['cursor'],
            used_actions=s['used_actions'],retry=s['retry'],frame_id=s['frame_id'],reason=s['reason'],
            pending_operation=pending,owned_runtime=deepcopy(s.get('owned_runtime')),
            result_checkpoints=deepcopy(s.get('result_checkpoints',{})),
            result_review_only=s.get('result_review_only',False),
            requires_reconciliation=bool(pending or s.get('owned_runtime',{}).get('reconciliation_required')
                                         or s.get('owned_runtime',{}).get('recovery_required')),
            pause_requested=s.get('pause_requested',False),pause_acknowledged=s['phase']=='paused',
            stop_latched=b.store.stop_file.exists(),runner_stop_observed=s['phase']=='stopped',
            last_event=dict(sequence=last[0],event=json.loads(last[1])) if last else None,
            mode=s['mode'],device_dispatch=s['mode']=='supervised_trial' and s['game_actions']>0,
            game_actions=s['game_actions'],live_observation=False,supervised_trial=deepcopy(s.get('supervised_trial')),
            native_v2_dispatches=s.get('native_v2_dispatches',0),entry_progress=deepcopy(s.get('entry_progress')))

    def pause_at_boundary(self,task_id):
        b=self._bridge(task_id)
        with b.store.transaction() as db:
            s=b.store.state(db);b._check_plan(s);b._sync_stop(db,s)
            s['pause_requested']=True;s['state_version']+=1
            if not s['pending_operation'] and s['phase'] not in ('stopped','succeeded','uncertain','reentry_required'):
                s.update(phase='paused',reason='pause_at_boundary')
            b.store.save(db,s);b.store.event(db,'pause_requested',pending_operation=s['pending_operation'])
        return self.task_status(task_id)

    def stop_task(self,task_id):
        # File latch is independent of SQLite status/confirmation; original STOP.
        b=self._bridge(task_id)
        runtime=self._owned_runtimes.get(task_id)
        # Set the session latch BEFORE waiting for the task's SQLite journal.
        # Cross-process callers still use the durable bridge STOP; the host
        # must retain this service/handle to interrupt its in-flight command.
        if runtime: runtime.session.stop()
        result=b.stop_session()
        return dict(result,task_id=task_id,runner_acknowledged=False,device_state='not_observed')
