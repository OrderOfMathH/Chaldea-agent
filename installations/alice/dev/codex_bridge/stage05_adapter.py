"""Consume 01's already-owned runtime. No session construction or device commands.

Candidate bytes and owner declarations are not verified visual facts. Only 01
commits an effect; a model continue decision grants no dispatch permission.
"""
from copy import deepcopy
import hashlib
from legacy import digest
from status_rules import required_checks,checkpoint_gate,GATE_KEYS


class Stage05Adapter:
    def __init__(self,service,task_id,runtime):
        from execution_owned_runtime import OwnedRuntime
        if type(runtime) is not OwnedRuntime:raise ValueError('01_owned_runtime_required')
        self.service,self.task_id,self.runtime=service,task_id,runtime
        if runtime.bridge.store.path.resolve()!=(service.path(task_id)/'bridge.sqlite3').resolve():
            raise ValueError('runtime_store_mismatch')
        self.snapshot()  # Local state only; never attach/connect/capture.

    def snapshot(self):
        s=self.runtime._state();self.runtime.bridge._check_plan(s)
        with self.service.registry.connect() as db:t=self.service._row(db,self.task_id)
        plan=s['handoff']['plan'];binding=t['binding'];description=self.runtime.describe()
        if (digest(plan)!=binding['plan_sha256'] or plan['plan_id']!=binding['plan_id'] or
            plan.get('revision')!=binding['revision'] or self.runtime.scope!=binding['scope'] or
            any(s[k]!=v for k,v in self.runtime.task_binding.items()) or
            hashlib.sha256(self.service.path(self.task_id).joinpath('frozen-plan.json').read_bytes()).hexdigest()!=binding['file_sha256']):
            raise ValueError('frozen_runtime_binding_changed')
        return dict(schema_version='automata-stage05-context-1',binding=deepcopy(binding),
            task_binding=deepcopy(self.runtime.task_binding),turn_id=s['turn_id'],wave=s['wave'],battle_turn=s['turn'],
            state_version=s['state_version'],phase=s['phase'],owner=description['owner'],
            generations=description['generations'],runtime_event=description['event'],
            runtime=description['runtime'],result_review_only=s.get('result_review_only',False),
            layers=dict(reference_data='not_runtime_evidence',expectations=deepcopy(plan),
                        pixel_candidates='candidate_only',verified_facts=None),
            declaration_is_visual_fact=False,device_dispatch=False)

    def call(self,method,**args):
        # No capture, lifecycle, native_step, close, shell or coordinates in this facade.
        if method not in ('ingest_result_candidates','evaluate_checkpoint','result_recovery_preview',
                          'review_enemy_selection','commit_result_effect','reconciliation_status'):
            raise ValueError('stage05_method_not_allowed')
        self.snapshot()
        if method=='commit_result_effect':self.revalidate(args['checkpoint_key'])
        try:result=self.runtime.call(method,**args)
        except Exception:
            self.service.pause_at_boundary(self.task_id)
            self.service._event(dict(task_id=self.task_id),'stage05_api_exception',method=method,retry_allowed=False)
            raise
        if result.get('status')!='returned':self.service.pause_at_boundary(self.task_id)
        self.service._event(dict(task_id=self.task_id),'stage05_api_returned',method=method,response=deepcopy(result))
        return result

    def revalidate(self,key):
        """Do not use an idempotent evaluate reply as fresh authorization.

        01 validates the ORIGINAL owner frame again; 02 recomputes the required
        set/all gate on 01's immutable journal. No new context or clock is made.
        """
        context=self.snapshot();r=self.runtime
        with r.session.mutex:
            s=r._check()
            record=deepcopy(s.get('result_checkpoints',{}).get(key))
            if not record:raise ValueError('result_checkpoint_missing')
            r.validate_frame(record['owned_frame'])
            current,clock,_=r.results()._frame_context(s,record['owned_frame'],record['checkpoint'])
            if current!=record['checkpoint'] or clock!=record['clock']:raise ValueError('checkpoint_context_changed')
            if s.get('result_pause_latched') or s.get('pause_requested'):raise ValueError('01_result_pause_requires_reconciliation')
            cp=record['checkpoint'];plan=s['handoff']['plan']
            ids=required_checks(plan,s['turn_id'],cp['event_kind'],cp.get('group_id'),cp['checkpoint_id'],cp.get('action_ref'))
            binding={k:cp.get(k) for k in GATE_KEYS};gate=checkpoint_gate(ids,record['results'],binding)
            if cp.get('stage')!='settled_event' or gate!=record['gate'] or gate['outcome']!='pass':
                raise ValueError('01_required_checks_not_all_pass')
            return dict(context=context,record=record,revalidated_by='01.validate_frame + 02.required_checks/checkpoint_gate',
                        revalidated_clock=deepcopy(r.session.clock()),execution_eligible=False)

    def checkpoint_view(self,key):
        context=self.snapshot();s=self.runtime._state();record=deepcopy(s.get('result_checkpoints',{}).get(key))
        if not record:raise ValueError('result_checkpoint_missing')
        return dict(context=context,result=record,result_sha256=digest(record),
            layers=dict(reference_data='display/reference only',expectations=context['layers']['expectations'],
                pixel_candidates=record['results'] if record['evidence_scope']=='unverified_candidate' else [],
                verified_facts=None,offline_assertions=record['results'] if record['evidence_scope']=='offline_fixture' else []),
            allowed_choices=['continue_local','pause','stop'] if record['gate']['outcome']=='pass' else ['pause','stop'],
            owner='01',cursor_advanced=False,execution_eligible=False)
