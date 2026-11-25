"""01 result consumer over the existing owner, Store and 02 formal contracts.

No device, worker, model, inferred evidence, alternate cursor or close reason.
Offline assertions are simulation data, never production trust credentials.
"""
from copy import deepcopy
from device_session import DeviceError
from script_input import digest
from status_rules import (evaluate_rule,required_checks,checkpoint_gate,recovery_preview,
                          GATE_KEYS,EVENT_PHASES)

DOMAINS={'after_skill_effect':'after_skill','after_player_attack':'after_player_attack',
         'after_break_trigger':'after_break_trigger','after_enemy_action':'after_enemy_action'}


def capabilities():
    return dict(schema='automata-result-consumer-1',candidate_ingestion=True,
        checkpoint_gate='offline_fixture_only',enemy_layout='offline_verified_evidence_only',
        recovery_domains='offline_preview_only',legacy_effect_commit='original_contract_only',
        v2_effect_commit='unsupported',v3_close='unsupported',early_v3_failure='unsupported',
        production_accepted=False,automatic_resume=False)


def candidate_review(plan,rule_id,evidence):
    # Never add context/clock to media. Original03 deliberately defaults unknown.
    from vision03_status import consume_v3
    if (plan.get('status_rules',{}).get('schema_version')!='automata-status-rules-3' or
        evidence.get('schema_version')!='automata-status-evidence-3'):
        return dict(rule_id=rule_id,outcome='unknown',evidence_scope='unverified_candidate',
                    reasons=['formal_v3_candidate_binding_pending'],execution_eligible=False)
    return consume_v3(plan,rule_id,deepcopy(evidence),mode='candidate')


def guard_effect_commit(state,operation_id):
    rows=list(state.get('result_checkpoints',{}).values())
    relevant=[r for r in rows if r['checkpoint'].get('operation_id')==operation_id or
              r['checkpoint'].get('attack_id')==operation_id]
    if not relevant or any(r['gate']['outcome']!='pass' or r.get('committed') for r in relevant):
        raise DeviceError('result_gate_not_complete_for_operation')
    if state.get('result_pause_latched'):raise DeviceError('result_pause_requires_reconciliation')


class ResultConsumer:
    def __init__(self,runtime):self.r=runtime;self.b=runtime.bridge

    def _state(self):return self.r._check()

    def _plan(self,s):return s['handoff']['plan']

    def _conflict(self,db,s,code):
        s['result_pause_latched']=True
        if s['phase'] not in ('stopped','succeeded','uncertain'):s['phase']='paused'
        s['reason']=code;self.b.store.save(db,s)
        self.b.store.event(db,'result_conflict',error=code,clock=self.r.session.clock())
        return dict(status='blocked',error=code,outcome='unknown',execution_eligible=False,cursor_advanced=False)

    def _request(self,s,request_id,payload,db):
        if not isinstance(request_id,str) or not request_id or len(request_id)>160:
            raise DeviceError('result_request_id_required')
        old=s.get('result_requests',{}).get(request_id)
        if old:
            if old['sha256']!=digest(payload):return self._conflict(db,s,'result_request_conflict')
            return deepcopy(old['result'])

    def _save(self,db,s,request_id,payload,result,event,pause=False):
        self.r.session._check();self.b._sync_stop(db,s)
        if s['phase']=='stopped':raise DeviceError('stopped')
        s.setdefault('result_requests',{})[request_id]=dict(sha256=digest(payload),result=deepcopy(result))
        if pause:
            s['result_pause_latched']=True
            if s['phase'] not in ('stopped','succeeded','uncertain'):s['phase']='paused'
            s['reason']='result_'+result.get('outcome',result.get('gate',{}).get('outcome','unknown'))
        s['state_version']+=1
        self.b.store.save(db,s)
        self.b.store.event(db,event,request_id=request_id,result=result,clock=self.r.session.clock(),
            owner=self.r.session.lease.owner,production_accepted=False)
        return deepcopy(result)

    def ingest_candidates(self,request_id,candidates):
        """Historical or current candidates stay unknown regardless of flags."""
        with self.r.session.mutex,self.b.store.transaction() as db:
            s=self._state();old=self._request(s,request_id,candidates,db)
            if old:return old
            if not isinstance(candidates,list) or not candidates:raise DeviceError('candidate_list_required')
            plan=self._plan(s);rows=[]
            for row in candidates:
                if not isinstance(row,dict):raise DeviceError('candidate_packet_required')
                ev=row.get('evidence',row)
                decision=candidate_review(plan,row.get('rule_id'),ev)
                rows.append(dict(raw_sha256=digest(row),decision=decision))
            result=dict(outcome='unknown',candidates=rows,execution_eligible=False,cursor_advanced=False)
            return self._save(db,s,request_id,candidates,result,'result_candidates_unknown',pause=True)

    def _frame_context(self,s,frame,checkpoint):
        self.r.validate_frame(frame)
        ev=frame['runtime_event'];now=self.r.session.clock()
        context=dict(checkpoint,plan_sha256=s['plan_sha256'],attempt_id=s['quest_attempt_id'],
            collector_generation=frame['device_session_id']+':'+str(frame['collector_generation']),
            identity_generation=s['party_generation'],turn_id=s['turn_id'],wave=s['wave'],battle_turn=s['turn'])
        if (checkpoint.get('event_id')!=ev['event_id'] or checkpoint.get('event_kind')!=ev['kind'] or
            checkpoint.get('phase')!=EVENT_PHASES.get(ev['kind']) or not checkpoint.get('checkpoint_id')):
            raise DeviceError('result_event_context_mismatch')
        for k in ('action_ref','group_id'):
            if checkpoint.get(k) is not None and checkpoint[k] not in ev['action_refs']:
                raise DeviceError('result_action_reference_mismatch')
        party={m['party_member_id'] for m in self._plan(s)['party']}
        context['party_entities']={k:v for k,v in ev['entities'].items() if k in party}
        context['enemy_entities']={k:v for k,v in ev['entities'].items() if k not in party}
        if checkpoint.get('context') is not None:raise DeviceError('caller_context_override_forbidden')
        clock=dict(host_id=now['host_id'],boot_id=now['boot_id'],domain=now['domain_id'],unit='ms')
        return context,clock,now['now_ms']

    def _fixture(self,s,frame,source):
        return (source=='offline_fixture' and self.r.mode=='offline' and s['mode']=='offline_fake_only'
                and frame['source']=='synthetic_test_double')

    def _provenance(self,frame,evidence):
        sample=evidence.get('sampling',{})
        if (sample.get('frame_id')!=frame['frame_id'] or sample.get('frame_sha256')!=frame['sha256'] or
            sample.get('captured_ms')!=frame['capture_started']['now_ms'] or
            sample.get('published_ms')!=frame['consumer_readable']['now_ms'] or
            not str(sample.get('evidence_id','')).startswith('SYNTHETIC:') or
            not str(sample.get('algorithm_revision','')).startswith('SYNTHETIC:')):
            return False
        roi=sample.get('roi');w,h=frame['resolution']
        return (isinstance(roi,list) and len(roi)==4 and all(type(v) is int for v in roi)
                and min(roi[:2])>=0 and min(roi[2:])>0 and roi[0]+roi[2]<=w and roi[1]+roi[3]<=h)

    def register_baseline(self,frame,evidence):
        with self.r.session.mutex,self.b.store.transaction() as db:
            s=self._state();self.r.validate_frame(frame)
            if not self._fixture(s,frame,'offline_fixture') or not self._provenance(frame,evidence):
                raise DeviceError('baseline_current_offline_provenance_required')
            ref=digest(evidence)
            s.setdefault('result_baselines',{})[ref]=deepcopy(evidence)
            self.b.store.save(db,s);self.b.store.event(db,'result_baseline_registered',baseline_ref=ref,
                frame_id=frame['frame_id'],clock=self.r.session.clock(),execution_eligible=False)
            return dict(baseline_ref=ref,execution_eligible=False)

    def evaluate_checkpoint(self,request_id,frame,checkpoint,evidence_rows,legacy_checks=None,source='candidate'):
        payload=dict(frame=frame,checkpoint=checkpoint,evidence_rows=evidence_rows,
                     legacy_checks=legacy_checks or [],source=source)
        with self.r.session.mutex,self.b.store.transaction() as db:
            s=self._state();old=self._request(s,request_id,payload,db)
            if old:return old
            context,clock,now=self._frame_context(s,frame,checkpoint);plan=self._plan(s)
            binding={k:context.get(k) for k in GATE_KEYS}
            key=digest(binding)
            if key in s.get('result_checkpoints',{}):return self._conflict(db,s,'checkpoint_already_recorded_reconcile')
            ids=required_checks(plan,s['turn_id'],context['event_kind'],checkpoint.get('group_id'),
                                checkpoint['checkpoint_id'],checkpoint.get('action_ref'))
            fixture=self._fixture(s,frame,source);results=[]
            for packet in evidence_rows:
                rule_id=packet.get('rule_id');evidence=packet.get('evidence',{})
                mode='offline_fixture' if fixture and self._provenance(frame,evidence) else 'candidate'
                baseline=s.get('result_baselines',{}).get(packet.get('baseline_ref'))
                if packet.get('baseline') is not None:mode='candidate'
                decision=evaluate_rule(plan,rule_id,evidence,baseline=baseline,
                    context=context,clock=clock,now_ms=now,mode=mode)
                results.append(decision)
            for check in legacy_checks or []:
                check=deepcopy(check);ident=check.get('check_id','');prefix=ident.split(':')[0]
                proofs={'critical':'actual_card_critical','break':'break_resolution',
                        'attack_end':'attack_resolution','extra_resolution':'extra_resolution'}
                valid=fixture and check.get('proof_kind')==proofs.get(prefix) and check.get('gate_binding')==binding
                valid=valid and self._provenance(frame,check) and check.get('attack_id')==context.get('attack_id')
                if prefix=='critical':
                    group=next((g for t in plan['turns'] for g in t['groups'] if g['group_id']==checkpoint.get('group_id')),None)
                    try:
                        index=int(ident.rsplit(':',1)[1]);card=group['attack_sequence'][index]
                        valid=valid and 0<=index<3
                        actual=checkpoint['card_entities'][index]
                        valid=valid and card['card_kind']=='normal' and check.get('actor_ref')==card['owner_ref']
                        valid=valid and actual and check.get('card_entity_id')==actual and len(set(checkpoint['card_entities']))==3
                    except (TypeError,IndexError,KeyError,ValueError):valid=False
                if prefix=='break':
                    valid=valid and check.get('target_entity_id')==checkpoint.get('break_entity_id')
                    valid=valid and check.get('target_entity_id') in context['enemy_entities'].values()
                check['evidence_scope']='offline_fixture' if valid else 'unverified_candidate'
                if not valid:check['outcome']='unknown'
                results.append(check)
            gate=checkpoint_gate(ids,results,binding)
            # V3 formal contract requires settlement; never synthesize it for
            # a local NP/clothing/HUD cue observed before event completion.
            if checkpoint.get('stage')!='settled_event':
                gate.update(outcome='unknown',may_advance_offline=False)
                gate['reasons'].append('early_v3_validation_unsupported')
            result=dict(checkpoint_key=key,checkpoint=deepcopy(context),gate=gate,results=results,
                frame_id=frame['frame_id'],owned_frame=deepcopy(frame),clock=clock,evaluated_ms=now,evidence_scope='offline_fixture' if fixture else 'unverified_candidate',
                execution_eligible=False,cursor_advanced=False,committed=False)
            # Record repeated *results*, never count a preview as an SL or
            # borrow the card RetryCursor's budget for another recovery domain.
            counted=set()
            for decision in results:
                if decision.get('rule_id') and decision.get('outcome')=='fail' and decision['rule_id'] not in counted:
                    rid=decision['rule_id']
                    counted.add(rid)
                    counter=s.setdefault('result_recovery_domains',{}).setdefault(rid,
                        dict(attempts_used=0,same_result_count=0))
                    fingerprint=digest(dict(target=decision.get('target'),conditions=decision.get('conditions')))
                    counter['same_result_count']=counter['same_result_count']+1 if counter.get('fingerprint')==fingerprint else 1
                    counter['fingerprint']=fingerprint
            s.setdefault('result_checkpoints',{})[key]=deepcopy(result)
            return self._save(db,s,request_id,payload,result,'result_checkpoint_evaluated',gate['outcome']!='pass')

    def recovery_preview(self,request_id,checkpoint_key,rule_id,window):
        payload=dict(checkpoint_key=checkpoint_key,rule_id=rule_id,window=window)
        with self.r.session.mutex,self.b.store.transaction() as db:
            s=self._state();old=self._request(s,request_id,payload,db)
            if old:return old
            record=s.get('result_checkpoints',{}).get(checkpoint_key)
            if not record:raise DeviceError('result_checkpoint_missing')
            if record['gate']['outcome']!='fail':raise DeviceError('confirmed_checkpoint_failure_required')
            decisions=[d for d in record['results'] if d.get('rule_id')==rule_id]
            if len(decisions)!=1:raise DeviceError('recovery_rule_decision_ambiguous')
            decision=decisions[0];plan=self._plan(s)
            rule=next(r for r in plan['status_rules']['rules'] if r['rule_id']==rule_id);rec=rule['recovery']
            counters=s.setdefault('result_recovery_domains',{}).setdefault(rule_id,dict(attempts_used=0,same_result_count=0))
            now=self.r.session.clock()['now_ms'];context=deepcopy(record['checkpoint'])
            if (context['attempt_id']!=s['quest_attempt_id'] or context['identity_generation']!=s['party_generation'] or
                context['collector_generation']!=self.r.session.session_id+':'+str(self.r.generation)):
                raise DeviceError('recovery_trigger_generation_changed')
            context.update(rule_id=rule_id,trigger_checkpoint_id=context['checkpoint_id'],
                failure_evidence_id=decision.get('evidence_id'),target_entity_id=decision.get('target',{}).get('entity_id'),
                domain=rec.get('domain'),checkpoint_ref=rec.get('checkpoint_ref'),clock=record['clock'],now_ms=now,
                elapsed_ms=now-context.get('event_ms',now),recoverable=window.get('recoverable'),
                applied_action_refs=deepcopy(s['used_actions']),stopped=False,
                attempts_used=counters['attempts_used'],same_result_count=counters['same_result_count'])
            mode='offline_fixture' if self.r.mode=='offline' and record['evidence_scope']=='offline_fixture' else 'candidate'
            preview=recovery_preview(plan,rule_id,decision,context,mode=mode)
            if rec.get('domain')!=DOMAINS.get(context['event_kind']):
                preview.update(status='blocked',proposal=None)
                preview['reasons'].append('recovery_domain_not_trigger_domain')
            # A plan's window flag is not an actual accepted device window.
            preview.update(window=dict(earliest_proven_ms=window.get('earliest_proven_ms'),
                latest_rollback_ms=window.get('latest_rollback_ms'),rollback_checkpoint=rec.get('checkpoint_ref')),
                close_status='unsupported',close_blocker='v3_close_window_and_reason_not_accepted',automatic_resume=False)
            from math import isfinite
            if (any(type(window.get(k)) not in (int,float) or not isfinite(window[k]) for k in ('latest_rollback_ms','earliest_proven_ms')) or
                now>window['latest_rollback_ms'] or window['earliest_proven_ms']>now):
                preview.update(status='blocked',proposal=None)
                preview['reasons'].append('explicit_current_rollback_window_required')
            return self._save(db,s,request_id,payload,preview,'result_recovery_preview')

    def request_close(self,checkpoint_key,rule_id,controller=None):
        # Do NOT relabel a new v3 reason as noncritical/no_break. The existing
        # LocalCloseController accepts neither this reason nor its window yet.
        s=self._state()
        existing_validation=None
        if controller is not None:
            from critical_close import LocalCloseController
            if (self.r.mode!='offline' or type(controller) is not LocalCloseController or
                controller.dry_run is not True or controller.adapter is not self.r.session.adapter):
                raise DeviceError('same_owner_offline_close_controller_required')
            record=s.get('result_checkpoints',{}).get(checkpoint_key)
            if not record or record['gate']['outcome']!='fail':raise DeviceError('confirmed_checkpoint_failure_required')
            # Probe the ORIGINAL validator: it must reject this unsupported
            # semantic reason. Do not rewrite it to a legacy critical failure.
            existing_validation=controller.request(dict(controller.context,reason='status_v3_failure',
                value=False,required=True,confidence=1,captured_ms=self.r.session.clock()['now_ms'],
                evidence_id=checkpoint_key,rule_id=rule_id))
        return dict(status='unsupported',error='v3_local_close_adapter_not_accepted',
                    controller='LocalCloseController',checkpoint_key=checkpoint_key,rule_id=rule_id,
                    retry_allowed=False,execution_eligible=False,game_actions=0,legacy_validation=existing_validation)

    def reconcile_recovery(self,checkpoint_key,rule_id,frame,before,after,progress_before,progress_after):
        with self.r.session.mutex:
            s=self._state();record=s.get('result_checkpoints',{}).get(checkpoint_key)
            if not record or record['gate']['outcome']!='fail':raise DeviceError('recovery_failure_record_required')
            rule=next((r for r in self._plan(s).get('status_rules',{}).get('rules',[]) if r['rule_id']==rule_id),None)
            if not rule or before.get('checkpoint_ref')!=rule['recovery']['checkpoint_ref']:
                raise DeviceError('recovery_point_not_configured_checkpoint')
            result=self.r.recovery_review(frame,before,after,progress_before,progress_after)
            self.r._journal('result_recovery_reconciled',checkpoint_key=checkpoint_key,rule_id=rule_id,
                domain=rule['recovery']['domain'],review=result,ordinary_skill_replay=False)
            return dict(result,domain=rule['recovery']['domain'],resume_status='unsupported',
                        reason_next='original_restore_effect_commit_not_accepted')

    def review_selection(self,frame,selection_id,evidence,checkpoint,source='candidate'):
        from enemy_targets import resolve_selection
        with self.r.session.mutex:
            s=self._state();context,clock,now=self._frame_context(s,frame,checkpoint)
            context['max_age_ms']=1500
            fixture=self._fixture(s,frame,source) and self._provenance(frame,evidence)
            rows=evidence.get('enemies') or []
            if not 1<=len(rows)<=6 or any(type(e.get('screen_position')) is not int or not 1<=e['screen_position']<=6 for e in rows):
                fixture=False
            result=resolve_selection(self._plan(s),selection_id,evidence,context,now_ms=now,clock=clock,
                                     mode='offline_fixture' if fixture else 'candidate')
            self.r._journal('result_target_review',result=result)
            return result

    def commit_effect(self,checkpoint_key,operation_id,effect):
        """Only the ORIGINAL effect API can move its cursor. No v2->seconds."""
        with self.r.session.mutex:
            s=self._state();guard_effect_commit(s,operation_id)
            record=s['result_checkpoints'].get(checkpoint_key)
            if not record or record['gate']['outcome']!='pass':raise DeviceError('result_gate_not_passed')
            if operation_id not in (record['checkpoint'].get('operation_id'),record['checkpoint'].get('attack_id')):
                raise DeviceError('result_operation_binding_mismatch')
            self.r.validate_frame(record['owned_frame'])
            if s.get('result_review_only') or self.r.mode!='offline':
                raise DeviceError('result_effect_adapter_not_accepted')
            op=self.b.get_operation(operation_id)
            if op.get('native_timing'):raise DeviceError('v2_result_effect_commit_unsupported')
            # NativeStepRunner checks the final leaf/frame/semantic effect;
            # PlanBridge checks the unchanged pending operation and RetryCursor.
            result=self.r.runner.confirm_effect(operation_id,effect)
            with self.b.store.transaction() as db:
                current=self.b.store.state(db);current['result_checkpoints'][checkpoint_key]['committed']=True
                self.b.store.save(db,current)
            return result
