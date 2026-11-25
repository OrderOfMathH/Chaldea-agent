"""01 task-held adapter over an EXISTING DeviceSession and original Bridge Store.

No device construction, connection, worker, model, or alternative ADB channel.
Production input/lifecycle acceptance cannot be enabled with a caller flag.
"""
from copy import deepcopy
from contextlib import contextmanager
import hashlib
import io
import json
from pathlib import Path

from device_session import DeviceError, OwnedAdbTransport, command
from execution_timing import TimingReceiptLog, CLOCK, valid_clock
from execution_native import NativeStepRunner


def capabilities():
    return dict(schema='automata-owned-runtime-1', owner='01',
        task_attachment=True, current_frame_candidates=True, v2_journal_adapter=True,
        v2_snapshot='owned_ms_current_fields', v2_native_steps='skill_swap_attack_trial_scoped',
        v2_effect_check='atomic_original_cursor_commit',
        controlled_lifecycle='offline_expected_transition_only',
        production_ready=False, input_accepted=False, lifecycle_accepted=False,
        reliable_absence_accepted=False, complete_np_recipients_accepted=False,
        result_consumer='automata-result-consumer-1',result_production_accepted=False,
        supervised_trial='automata-supervised-trial-1',
        entry_context='entry_navigation_no_battle_entities',
        battle_projection='fixed03_diagnostic_then_original06_verified_source',
        entry_battle_rebind='committed_current_projection_to_original_event_current_trial_required',
        player_selected_first_entry='declaration_not_visual_identity',
        apple_recovery='unsupported_current_visual_and_refill_leaves',
        t1_recovery='supervised_restore_operation_commit',
        t1_lifecycle='same_owner_bounded_trial_only',
        unsupported=['unaccepted_visual_fields','runtime_NP_visual_acceptance','v3_failure_close','automatic_resume'],
        automatic_retry=False)


class OwnedRuntime:
    def __init__(self, bridge, session, scope, *, mode='production'):
        # Attach only. Never acquire/connect as a side effect.
        if mode not in ('production','offline'): raise DeviceError('runtime_mode_invalid')
        with session.mutex:
            session._check()
            if session.phase != 'connected': raise DeviceError('connected_owner_required')
            if session.runtime_holder is not None: raise DeviceError('runtime_owner_already_attached')
            if mode == 'offline' and session.runner is command:
                raise DeviceError('offline_requires_injected_device')
            self.bridge, self.session, self.mode = bridge, session, mode
            self.scope = deepcopy(scope)
            self.event = None
            self.frames, self.receipts = {}, {}
            self.native_publications = {}
            self.recognition_calls = 0
            self.hotpath_spans = []
            self.lifecycle_timing = None
            self.lifecycle_frame_id = None
            self.generation = session.lifecycle_generation
            with bridge.store.transaction() as db:
                s = bridge.store.state(db); bridge._check_plan(s); bridge._sync_stop(db,s)
                if bridge.store.stop_file.exists() or s['phase'] == 'stopped': raise DeviceError('stopped')
                if mode == 'offline' and s['mode'] != 'offline_fake_only':
                    raise DeviceError('explicit_offline_task_required')
                expected = s.get('saved_binding',{}).get('scope', s.get('handoff',{}).get('requested_scope'))
                if expected is None: expected = s.get('requested_scope')
                if scope != expected or not scope: raise DeviceError('task_scope_mismatch', expected)
                prior = s.get('owned_runtime')
                if prior: raise DeviceError('runtime_reattach_requires_reconciliation', prior)
                if s.get('continuation_parent'):
                    if s.get('battle_continuation_checkpoint'):
                        from execution_battle_continue import attach
                        attach(self,s)
                    else:
                        from execution_entry_continue import attach_entry
                        attach_entry(self,s)
                self.task_binding = {k:deepcopy(s[k]) for k in ('session_id','plan_sha256','quest_attempt_id')}
                s['owned_runtime'] = dict(owner=deepcopy(session.lease.owner), scope=deepcopy(scope),
                    mode=mode, generation=self.generation, requests={}, pending=None,
                    reconciliation_required=False, last_frame=None)
                bridge.store.save(db,s)
                bridge.store.event(db,'owned_runtime_attached',binding=self.task_binding,
                    owner=session.lease.owner, scope=scope, mode=mode, clock=session.clock())
            session.runtime_holder = self
        self.runner = NativeStepRunner(bridge, OwnedAdbTransport(session,
            session.resolution or [1,1], synthetic=mode=='offline'))

    def _state(self):
        with self.bridge.store.connect() as db: return self.bridge.store.state(db)

    def _check(self, allow_pending=False):
        s = self.session
        try:
            s._check()
            state = self._state()
            if self.bridge.store.stop_file.exists() or state['phase']=='stopped': raise DeviceError('stopped')
            self.bridge._check_plan(state)
            if any(state[k] != v for k,v in self.task_binding.items()):
                raise DeviceError('task_binding_changed_rebind_required')
            expected_scope = state.get('saved_binding',{}).get('scope',
                state.get('handoff',{}).get('requested_scope',state.get('requested_scope')))
            if expected_scope != self.scope or state['owned_runtime']['scope'] != self.scope:
                raise DeviceError('task_scope_changed_rebind_required')
            if state['owned_runtime']['owner'] != s.lease.owner:
                raise DeviceError('persisted_owner_changed')
            if s.runtime_holder is not self: raise DeviceError('runtime_holder_changed')
            if s.phase == 'faulted': raise DeviceError('device_fault_reconcile_required')
            if not allow_pending and state['owned_runtime']['reconciliation_required']:
                raise DeviceError('runtime_reconciliation_required')
            now=s.clock()
            if not valid_clock(now) or any(now[k]!=s.lease.owner[k] for k in CLOCK):
                raise DeviceError('owner_clock_domain_changed')
            return state
        except Exception:
            self.frames.clear(); self.event=None
            raise

    def describe(self):
        state=self._state()
        return dict(capabilities=capabilities(), task_binding=deepcopy(self.task_binding),
            scope=deepcopy(self.scope), owner=deepcopy(self.session.lease.owner),
            device_binding=deepcopy(self.session.binding), event=deepcopy(self.event),
            generations=dict(collector=self.generation,identity=state['party_generation'],
                party=state['party_generation'],card=state['card_generation']),
            runtime=deepcopy(state['owned_runtime']), production_ready=False)

    def call(self, method, **arguments):
        """Bounded public facade for 05/06. No raw device/adapter access.

        Arguments for recognition include preloaded local03 objects (Python
        API); this is not a new network service or a JSON model tool.
        """
        allowed={'describe','bind_event','capture','recognize','prepare_native_intent',
            'declare_entry','declare_temporary_support',
            'ingest_result_candidates','evaluate_checkpoint','result_recovery_preview','result_close',
            'review_enemy_selection','commit_result_effect',
            'reconcile_result_recovery',
            'register_result_baseline',
            'native_frame','native_step','record_card_snapshot','check_effect','lifecycle',
            'authorize_trial','supervised_frame','verified_native_frame','request_native',
            'observe_native','recognize_t1','trial_status','project_current_battle_frame','rebind_after_entry','rebind_after_swap','rebind_after_success',
            'begin_entry','observe_entry','dispatch_entry',
            'observe_success_front',
            'authorize_t1_recovery','arm_t1_recovery','feed_t1_recovery',
            'launch_t1_recovery','navigate_t1_recovery','commit_t1_recovery','t1_recovery_status',
            'probe_t1_recovery',
            'rebind_entry_support',
            'record_recovery_checkpoint','recovery_review','reconciliation_status','timing_report','stop'}
        if method not in allowed:
            return dict(status='unsupported',error='owned_method_unsupported',method=method,retry_allowed=False)
        try:
            return dict(status='returned',method=method,result=getattr(self,method)(**arguments),
                        execution_eligible=False,retry_allowed=False)
        except (DeviceError,ValueError,TypeError,KeyError) as exc:
            code=getattr(exc,'code',str(exc))
            result=exc.receipt() if isinstance(exc,DeviceError) else dict(
                status='blocked',error=code,retry_allowed=False)
            if 'unsupported' in code or 'acceptance_pending' in code or 'not_accepted' in code:
                result['status']='unsupported'
            return dict(result,method=method,execution_eligible=False)

    def results(self):
        from execution_results import ResultConsumer
        return ResultConsumer(self)

    def ingest_result_candidates(self, **args):return self.results().ingest_candidates(**args)
    def evaluate_checkpoint(self, **args):return self.results().evaluate_checkpoint(**args)
    def result_recovery_preview(self, **args):return self.results().recovery_preview(**args)
    def result_close(self, **args):return self.results().request_close(**args)
    def review_enemy_selection(self, **args):return self.results().review_selection(**args)
    def commit_result_effect(self, **args):return self.results().commit_effect(**args)
    def reconcile_result_recovery(self, **args):return self.results().reconcile_recovery(**args)
    def register_result_baseline(self, **args):return self.results().register_baseline(**args)

    def bind_event(self, event):
        """Declared correlation, not a visual observation. No narrative IDs/PTS."""
        with self.session.mutex:
            s=self._check()
            required={'event_id','kind','action_refs','turn_id','layout_id','scene','entities',
                      'identity_generation','party_generation','card_generation','collector_generation'}
            if not isinstance(event,dict) or set(event)!=required:
                raise DeviceError('explicit_event_context_required', sorted(required))
            navigation=event.get('kind')=='entry_navigation'
            recovery=event.get('kind')=='recovery_navigation'
            if recovery:
                row=s.get('t1_recovery') or {}
                if (s['phase']!='recovering' or not row.get('launch') or
                        event['entities']!={} or event['action_refs']!=[] or
                        event['turn_id']!=s['turn_id'] or event['scene']!='recovery_unknown' or
                        event['event_id']!='recovery:'+str(row.get('restore_id'))):
                    raise DeviceError('recovery_intent_context_required')
            if navigation:
                # Entry has a task/attempt correlation but no observed battle
                # entities, turn or skill action. Do not invent any of them.
                reviewed_start=(event['scene']=='entry_start_pending' and
                    (s.get('continuation_checkpoint') or {}).get('outcome')=='quest_entered_start_verified' and
                    getattr(self,'entry_session',None) and self.entry_session.state.get('phase')=='verify_start')
                if (event['turn_id'] is not None or event['entities']!={} or event['action_refs']!=[] or
                    event['scene'] not in ('quest_list','support_list','support_details','team_confirmation',
                        'team_master_equipment_details','team_formation_configuration','support_refresh_confirmation','support_selection_expired','title_screen','ap_refill','ap_refill_confirm','battle_result','login_bonus_popup','home','main_interlude_list','crown_class_selection') and not reviewed_start):
                    raise DeviceError('navigation_context_cannot_claim_battle_identity')
                if s['pending_operation'] or s['used_actions'] or s['cursor']!=0 or s['phase'] not in ('awaiting_observation','regular','entry'):
                    raise DeviceError('navigation_context_cannot_replace_battle_progress')
            if any(not event[k] for k in ('event_id','kind','layout_id','scene')) or (not navigation and not event['turn_id']):
                raise DeviceError('event_entity_layout_pending')
            if not (navigation or recovery) and (not isinstance(event['entities'],dict) or not event['entities'] or any(
                    not isinstance(x,str) or not x for x in event['entities'].values())):
                raise DeviceError('runtime_entities_missing')
            if len(set(event['entities'].values()))!=len(event['entities']):
                raise DeviceError('runtime_entity_ambiguous')
            if (event['identity_generation']!=s['party_generation'] or event['party_generation']!=s['party_generation'] or
                    event['card_generation']!=s['card_generation'] or event['collector_generation']!=self.generation):
                raise DeviceError('event_generation_mismatch')
            if navigation or recovery:
                self.frames.clear();self.native_publications.clear()
                self.event=deepcopy(event)
                self._journal('runtime_navigation_event_bound',runtime_event=self.event,visual_verified=False)
                return self.describe()
            turns=s['handoff']['plan']['turns'][self.scope['first_turn']-1:self.scope['last_turn']]
            turn=next((t for t in turns if t['turn_id']==event['turn_id']),None)
            if event['turn_id']!=s.get('turn_id'): raise DeviceError('event_turn_not_current')
            refs={a['action_id'] for t in ([turn] if turn else []) for a in t.get('regular_actions',[])+t.get('sl_actions',[])}
            refs.update(g['group_id'] for t in ([turn] if turn else []) for g in t.get('groups',[]))
            if not turn or not isinstance(event['action_refs'],list) or not event['action_refs'] or any(r not in refs for r in event['action_refs']):
                raise DeviceError('event_action_reference_outside_scope')
            self.frames.clear()
            self.event=deepcopy(event)
            self._journal('runtime_event_bound', runtime_event=self.event, visual_verified=False)
            return self.describe()

    def _journal(self, name, **fields):
        with self.bridge.store.transaction() as db:
            self.bridge.store.event(db,name,clock=self.session.clock(),owner=self.session.lease.owner,**fields)

    def _claim(self, request_id, kind):
        if not isinstance(request_id,str) or not request_id or len(request_id)>160:
            raise DeviceError('request_id_required')
        self._check()
        with self.bridge.store.transaction() as db:
            s=self.bridge.store.state(db); r=s['owned_runtime']
            if request_id in r['requests']: raise DeviceError('duplicate_request_rejected')
            if r['pending']: raise DeviceError('runtime_command_pending')
            r['requests'][request_id]=dict(kind=kind,status='intent',clock=self.session.clock())
            r['pending']=request_id
            self.bridge.store.save(db,s)
            self.bridge.store.event(db,'owned_intent',request_id=request_id,kind=kind,clock=self.session.clock())

    @contextmanager
    def cost_span(self,name):
        begin=self.session.clock();outcome='completed'
        try:yield
        except BaseException:
            outcome='failed';raise
        finally:
            end=self.session.clock()
            valid=all(begin[k]==end[k] for k in CLOCK) and end['now_ms']>=begin['now_ms']
            self.hotpath_spans.append(dict(name=name,started=begin,completed=end,
                elapsed_ms=end['now_ms']-begin['now_ms'] if valid else None,clock_valid=valid,outcome=outcome))
            if not valid:raise DeviceError('hotpath_clock_domain_changed')

    def _finish(self, request_id, result=None, error=None, *, frame=None):
        with self.bridge.store.transaction() as db:
            s=self.bridge.store.state(db); r=s['owned_runtime']
            failed_read=(r['requests'][request_id]['kind']=='capture' and
                isinstance(error,DeviceError) and str(error)=='capture_probe_deadline_insufficient')
            r['requests'][request_id].update(status='failed_readonly' if failed_read else ('uncertain' if error else 'returned'),
                result=deepcopy(result),error=str(error) if error else None,clock=self.session.clock())
            r['pending']=None if error is None or failed_read else request_id
            if error:
                r['reconciliation_required']=True
                r['last_frame']=None
            elif frame is not None:
                if r['requests'][request_id]['kind']!='capture' or result!={'frame_id':frame['frame_id'],'sha256':frame['sha256']}:
                    raise DeviceError('capture_receipt_frame_mismatch')
                r['last_frame']=deepcopy(frame)
            self.bridge.store.save(db,s)
            self.bridge.store.event(db,'owned_receipt',request_id=request_id,
                error=str(error) if error else None,result=result,clock=self.session.clock())
        if error: self.frames.clear(); self.event=None

    def capture(self, request_id, *, _local_pixels=None):
        with self.session.mutex:
            self._check()
            if not self.event: raise DeviceError('event_context_not_bound')
            self._claim(request_id,'capture')
            event=deepcopy(self.event)
            timing=TimingReceiptLog(self.session.directory/('timing-'+hashlib.sha256(request_id.encode()).hexdigest()+'.jsonl'),
                dict(owner_id=self.session.owner_id,device_session_id=self.session.session_id,
                    lease_id=self.session.lease.owner['lease_id'],plan_sha256=self.task_binding['plan_sha256'],
                    quest_attempt_id=self.task_binding['quest_attempt_id'],event_id=event['event_id']), self.session.clock)
            level='synthetic' if self.session.runner is not command else 'supervised_host'
            try:
                frame=(self.session.capture(timing,level,_local_pixels=_local_pixels)
                       if _local_pixels is not None else self.session.capture(timing,level))
                # AFTER PNG, sidecar and device logs are written and the caller receives them.
                published=timing.record('published',evidence_level=level,
                    details=dict(frame_id=frame['frame_id'],sha256=frame['sha256']))
                readable=published['clock']
                frame.update(consumer_readable=readable, runtime_event=event,
                    owner=deepcopy(self.session.lease.owner),task_binding=deepcopy(self.task_binding),
                    scope=deepcopy(self.scope),collector_generation=self.generation,
                    evidence_level=level, png_hash_domain=frame.get('png_hash_domain','original_png_bytes_sha256'))
                self.frames={frame['frame_id']:deepcopy(frame)}
                self.receipts={frame['frame_id']:timing}
                # One original FULL SQLite transaction commits both the
                # capture return and its frame. No gap or second durability
                # barrier, and no success receipt if that transaction fails.
                with self.cost_span('capture_receipt_and_frame_commit'):
                    self._finish(request_id,dict(frame_id=frame['frame_id'],sha256=frame['sha256']),frame=frame)
            except Exception as exc:
                self._finish(request_id,error=exc);raise
            self._check()
            return frame

    def frame_max_age_ms(self):
        from plan_semantics import frame_max_age_ms
        return frame_max_age_ms(self._state()['handoff']['plan'])

    def validate_frame(self, frame, max_age_ms=None):
        return self._validated_frame(frame,max_age_ms)[0]

    def _validated_frame(self, frame, max_age_ms=None):
        """Return bytes and the fresh state used by this same validation."""
        # The immutable plan's scope owns this policy; callers may only tighten.
        s=self._check()
        from plan_semantics import frame_max_age_ms
        limit=frame_max_age_ms(s['handoff']['plan'])
        if max_age_ms is None:max_age_ms=limit
        if type(max_age_ms) not in (int,float) or not 0<max_age_ms<=limit: raise DeviceError('freshness_bound_invalid')
        if self.frames.get(frame.get('frame_id'))!=frame: raise DeviceError('frame_not_current_owner_publication')
        if self.session.last_frame is None or self.session.last_frame['frame_id']!=frame['frame_id']:
            raise DeviceError('device_frame_invalidated')
        if frame['collector_generation']!=self.session.lifecycle_generation or frame['runtime_event']!=self.event:
            raise DeviceError('frame_generation_or_event_changed')
        ev=self.event
        if any(ev[k]!=s[v] for k,v in [('identity_generation','party_generation'),('party_generation','party_generation'),('card_generation','card_generation')]):
            raise DeviceError('identity_card_party_generation_changed')
        now=self.session.clock()
        stamps=[frame[k] for k in ('capture_requested','capture_started','capture_completed','consumer_readable')]+[now]
        if any(not valid_clock(c) or any(c[k]!=now[k] for k in CLOCK) for c in stamps):
            raise DeviceError('frame_clock_domain_changed')
        if any(a['now_ms']>b['now_ms'] for a,b in zip(stamps,stamps[1:])):
            raise DeviceError('frame_clock_order_invalid')
        if now['now_ms']-frame['capture_started']['now_ms']>max_age_ms: raise DeviceError('frame_expired')
        sealed=self.session.sealed_png(frame)
        if sealed is not None:return sealed,s
        data=Path(frame['original_path']).read_bytes()
        if hashlib.sha256(data).hexdigest()!=frame['sha256']: raise DeviceError('original_png_hash_changed')
        provenance=frame.get('capture_provenance')
        if provenance:
            if hashlib.sha256(Path(provenance['raw_original_path']).read_bytes()).hexdigest()!=provenance['raw_sha256']:
                raise DeviceError('raw_original_hash_changed')
            if provenance.get('transport_original_path') and hashlib.sha256(Path(provenance['transport_original_path']).read_bytes()).hexdigest()!=provenance['transport_sha256']:
                raise DeviceError('compressed_transport_hash_changed')
        return data,s

    def recognize(self, frame, references, appearance_matcher=None):
        """Call original 03 pixel APIs on THIS frame. Temporal media track unsupported.

        refs must be PixelReferences loaded from the original03 manifest. No
        labels/PTS are used as clock, identity, current scene or a success proof.
        """
        with self.session.mutex:
            data=self.validate_frame(frame)
            if self.event['layout_id']!='fsr-16:9': raise DeviceError('recognition_layout_unsupported')
            timing=self.receipts[frame['frame_id']];level=frame['evidence_level']
            if frame.get('frame_id') in getattr(self,'recognized',set()): raise DeviceError('duplicate_recognition_rejected')
            self.recognized=getattr(self,'recognized',set());self.recognized.add(frame['frame_id'])
            timing.record('recognition_started',evidence_level=level,details=dict(frame_id=frame['frame_id'],first_call=self.recognition_calls==0))
            try:
                from PIL import Image
                import vision03_event_gaps as gaps
                rgb_image=Image.open(io.BytesIO(data)).convert('RGB')
                pixel_sha=hashlib.sha256(rgb_image.tobytes()).hexdigest()
                rgb=gaps.canonical(rgb_image)
                panels=gaps.detect_panel_candidates(rgb,references)
                status=gaps.saber_status_search(rgb,panels['enemy_names'],appearance_matcher) if appearance_matcher else None
                result=dict(schema='automata-owned-pixel-candidate-1',frame_id=frame['frame_id'],
                    original_png_sha256=frame['sha256'],decoded_RGB_sha256=pixel_sha,
                    pixel_hash_domain='original_resolution_row_major_RGB_bytes',
                    context=deepcopy(frame['runtime_event']),owner=deepcopy(frame['owner']),
                    task_binding=deepcopy(frame['task_binding']),clock=deepcopy(frame['capture_started']),
                    panels=panels,status_search=status,
                    title=references.glyphs(rgb,'np_title',[0,0,1280,720]),
                    hit_cues=gaps.hit_scene_cues(rgb),
                    algorithm=dict(version=gaps.VERSION,sha256=gaps.sha(gaps.__file__),
                        references_sha256=references.manifest_sha256,canonical_size=[1280,720],
                        original_size=frame['resolution']),
                    first_call=self.recognition_calls==0,
                    blockers=['runtime_entity_fusion_not_accepted','reliable_absence_not_accepted',
                        'complete_np_recipients_not_accepted','runtime_NP_track_unsupported'],
                    formal_result='unknown',execution_eligible=False)
                # Keep diagnostic ROIs in both the algorithm's canonical grid
                # and the original PNG grid. No crop is a recognition template.
                rois=[]
                def collect(value,path):
                    if isinstance(value,dict):
                        for key,child in value.items():
                            if key=='canonical_roi' and isinstance(child,list) and len(child)==4:
                                rois.append(dict(path=path+'.'+key,canonical_xywh=child,
                                    original_xywh=gaps.original_roi(child,*frame['resolution'])))
                            else:collect(child,path+'.'+key)
                    elif isinstance(value,list):
                        for i,child in enumerate(value):collect(child,path+'['+str(i)+']')
                collect(result['panels'],'panels');collect(result['title'],'title')
                for i,roi in enumerate(panels['bar_components']):
                    rois.append(dict(path='panels.bar_components['+str(i)+']',canonical_xywh=roi,
                        original_xywh=gaps.original_roi(roi,*frame['resolution'])))
                result['roi_mapping']=rois
                if appearance_matcher:
                    import vision03_status
                    result['algorithm']['appearance_module_sha256']=gaps.sha(vision03_status.__file__)
                self.recognition_calls+=1
                if status and status.get('canonical_status_roi'):
                    result['status_original_roi_xywh']=gaps.original_roi(status['canonical_status_roi'],*frame['resolution'])
                timing.record('recognition_completed',evidence_level=level,details=dict(frame_id=frame['frame_id'],algorithm=result['algorithm']))
                try: self.validate_frame(frame)
                except DeviceError as exc: result['blockers'].append(exc.code)
                dest=self.session.directory/(frame['frame_id']+'.candidate.json')
                dest.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
                timing.record('decision',evidence_level=level,details=dict(frame_id=frame['frame_id'],value='unknown',evidence_refs=[str(dest)]))
                self._journal('owned_pixel_candidate',path=str(dest),frame_id=frame['frame_id'],result='unknown')
                return result
            except Exception as exc:
                self.frames.clear();self.event=None
                with self.bridge.store.transaction() as db:
                    s=self.bridge.store.state(db);s['owned_runtime']['reconciliation_required']=True
                    self.bridge.store.save(db,s)
                    self.bridge.store.event(db,'recognition_failed',error=str(exc),clock=self.session.clock())
                raise

    def native_frame(self, frame, operation_id, fields):
        """Offline contract seam only. No acceptance of caller-asserted live fields."""
        with self.session.mutex:
            self.validate_frame(frame)
            if self.mode!='offline': raise DeviceError('production_visual_fields_not_accepted')
            return self._make_native_frame(frame,operation_id,fields,'synthetic_test_double')

    def _make_native_frame(self, frame, operation_id, fields, source):
        from native_observation import binding_from_state
        state=self._state()
        if operation_id is not None:
            op=self.bridge.get_operation(operation_id)
            if op is None or state['pending_operation']!=operation_id: raise DeviceError('pending_operation_required')
            if not op.get('native_timing'): raise DeviceError('v2_intent_timing_required_before_capture')
        protected={'schema_version','source','operation_id','binding','clock','frame_id','resolution','owned_frame','captured_at'}
        if protected.intersection(fields): raise DeviceError('native_header_override_forbidden')
        clock={k:frame['capture_started'].get(k) for k in (*CLOCK,'source','unit')}
        clock.update(captured_ms=frame['capture_started']['now_ms'],published_ms=frame['consumer_readable']['now_ms'])
        value=dict(deepcopy(fields),schema_version='automata-native-observation-2',
            source=source,operation_id=operation_id,binding=binding_from_state(state),
            clock=clock,frame_id=frame['frame_id'],resolution=frame['resolution'],owned_frame=deepcopy(frame))
        self.runner.transport.resolution=list(frame['resolution'])
        return value

    def _pin_native(self, frame):
        self.native_publications={frame['frame_id']:deepcopy(frame)}

    def validate_native_source(self, frame):
        self.validate_frame(frame['owned_frame'])
        if self.mode=='offline':
            if frame.get('source')!='synthetic_test_double':raise DeviceError('explicit_v2_fixture_required')
        elif self.native_publications.get(frame['frame_id'])!=frame:
            raise DeviceError('native_fields_not_from_owned_verified_source')
        return frame

    def recognize_t1(self, frame, reader, list_generation=None, observation_capture=None):
        from alice_t1_vision import consume_owned
        return consume_owned(self,frame,reader,list_generation=list_generation,observation_capture=observation_capture)

    def inspect_current_candidates(self, frame, operation_id, *, stage='inspect_effect'):
        from owned_task_loop import read_initial_inspect
        return read_initial_inspect(self,frame,operation_id,stage=stage)

    def verified_native_frame(self, frame, operation_id=None, required_fields=None):
        """Reread 06's actual file and registry; never accept a caller review/flag."""
        from monitor_reader import read_monitor
        from native_observation import binding_from_state, project_native
        from entity_binding import bind_entities
        from alice_t1_vision import validate_owner_projection
        with self.session.mutex:
            _,s=self._validated_frame(frame);attachment=s.get('collector_binding')
            if not attachment or not self.bridge.monitor_directory or attachment['directory']!=str(Path(self.bridge.monitor_directory).resolve()):
                raise DeviceError('native_collector_directory_unbound')
            required_fields=required_fields or ['scene','battle_context','party_slots']
            from plan_semantics import frame_max_age_ms
            review=read_monitor(self.bridge.monitor_directory,binding_from_state(s),attachment['identity'],
                s.get('collector_watermark'),self.session.clock(),required_fields,max_age_ms=frame_max_age_ms(s['handoff']['plan']))
            if not review.get('fresh'):
                raise DeviceError('trusted_current_v2_observation_not_fresh',review.get('blockers'))
            validate_owner_projection(frame,review['candidate'])
            if not review.get('live_observation'):
                raise DeviceError('trusted_current_v2_fields_unavailable',dict(
                    field_review=review.get('field_review'),required_fields=required_fields))
            entities=bind_entities(review['candidate'],review,s.get('entity_bindings'))
            value=project_native(review,operation_id,entities)
            from execution_native_v2 import adapt_verified_projection
            value=adapt_verified_projection(value,self.bridge.get_operation(operation_id) if operation_id else None)
            value['owned_frame']=deepcopy(frame)
            self.validate_frame(frame);self._pin_native(value)
            self.runner.transport.resolution=list(frame['resolution'])
            with self.bridge.store.transaction() as db:
                s=self.bridge.store.state(db);s['entity_bindings']=entities['book']
                s['collector_watermark']=review['next_watermark'];self.bridge.store.save(db,s)
                self.bridge.store.event(db,'native_verified_projection',frame=value)
            return value

    def project_current_battle_frame(self, frame):
        """Fixed 03 diagnostics + original verified v2 source; no capture/input."""
        from owned_task_loop import project_current_battle_frame
        return project_current_battle_frame(self,frame)

    def rebind_after_entry(self):
        from execution_battle_rebind import consume
        return consume(self)

    def rebind_after_swap(self):
        from execution_battle_rebind import consume_swap
        return consume_swap(self)

    def rebind_after_success(self):
        from execution_battle_rebind import consume_success
        return consume_success(self)

    def authorize_trial(self, authorization):
        from execution_trial import install
        return install(self,authorization)

    def trial_status(self):return deepcopy(self._state().get('supervised_trial'))

    def begin_entry(self, frame, initial=False):
        from execution_entry import begin
        return begin(self,frame,initial)

    def declare_entry(self, declaration):
        from execution_entry import declare
        return declare(self,declaration)

    def declare_temporary_support(self, declaration):
        from support_debug_scope import install
        return install(self,declaration)

    def observe_entry(self, frame):
        from execution_entry import observe
        return observe(self,frame)

    def dispatch_entry(self, action_id):
        from execution_entry import dispatch
        return dispatch(self,action_id)

    def prepare_team(self, frame, role):
        from execution_entry import prepare_team
        return prepare_team(self,frame,role)

    def prepare_entry_notice(self, frame):
        from execution_entry import prepare_notice
        return prepare_notice(self,frame)

    def prepare_entry_navigation(self, frame, role):
        from execution_entry import prepare_navigation
        return prepare_navigation(self,frame,role)

    def rebind_entry_support(self, frame):
        from execution_entry import navigation_frame
        from support_debug_scope import effective
        from execution_native import require
        with self.session.mutex:
            self._check();f=navigation_frame(self,frame)
            require(effective(self)['sha256']==self.entry_session.state['contract']['support_snapshot']['sha256'],
                'entry_effective_support_policy_changed')
            result=self.entry_session.rebind_support_preview(f,self.session.clock()['now_ms'])
            self._entry_frame=f
            with self.bridge.store.transaction() as db:
                s=self.bridge.store.state(db);s['entry_progress']=deepcopy(result)
                if result['phase'] in ('paused','stopped'):s.update(phase=result['phase'],reason=result['reason'])
                self.bridge.store.save(db,s);self.bridge.store.event(db,'entry_support_rebound',result=result)
            return result

    def observe_success_front(self, frame):
        """Saved after-stop observation only; never a retirement or SL condition."""
        from execution_native import require
        with self.session.mutex:
            s=self._check();self.validate_native_source(frame)
            scope=s['handoff']['plan'].get('execution_scope',{})
            require(s['phase']=='succeeded' and scope.get('after_stop')=='observe_front_only_no_T2_actions',
                    'after_success_observation_not_configured')
            require(frame.get('field_evidence',{}).get('party_slots')==frame['frame_id'], 'observed_front_unknown')
            front=frame.get('front') or {}
            require(len(front)==3 and sorted(front.values())==[1,2,3], 'observed_front_unknown')
            observed=[m for m,slot in sorted(front.items(),key=lambda row:row[1])]
            report=dict(frame_id=frame['frame_id'],observed_front=observed,expected_front=scope['expected_next_front'],
                matches=observed==scope['expected_next_front'],read_only=True,sl_condition=False)
            with self.bridge.store.transaction() as db:
                s=self.bridge.store.state(db);s['after_success_observation']=report
                self.bridge.store.save(db,s);self.bridge.store.event(db,'after_success_front_observed',result=report)
            return report

    def supervised_frame(self, frame, operation_id, review):
        from execution_trial import supervised_frame
        return supervised_frame(self,frame,operation_id,review)

    def observe_native(self, frame):
        from execution_native_v2 import observe
        return observe(self.runner,self,frame)

    def request_native(self, request_id, frame, purpose='next', observation_policy=None):
        from execution_native_v2 import request_intent
        return request_intent(self.runner,self,request_id,frame,purpose,observation_policy)

    def prepare_native_intent(self, operation_id):
        return self.runner.prepare_v2_intent(self,operation_id)

    def authorize_t1_recovery(self, authorization):
        from execution_t1_recovery import authorize
        return authorize(self,authorization)

    def arm_t1_recovery(self, operation_id, frame, policy):
        from execution_t1_recovery import arm
        return arm(self,operation_id,frame,policy)

    def feed_t1_recovery(self, frame, kind):
        from execution_t1_recovery import feed
        return feed(self,frame,kind)

    def launch_t1_recovery(self):
        from execution_t1_recovery import lifecycle
        return lifecycle(self,'launch')

    def probe_t1_recovery(self, frame):
        from execution_t1_recovery import probe
        return probe(self,frame)

    def navigate_t1_recovery(self, request_id, frame):
        from execution_t1_recovery import navigate
        return navigate(self,request_id,frame)

    def commit_t1_recovery(self, operation_id, frame):
        from execution_t1_recovery import commit
        return commit(self,operation_id,frame)

    def t1_recovery_status(self):
        s=self._state()
        return dict(recovery=deepcopy(s.get('t1_recovery')),trial=deepcopy(s.get('t1_lifecycle_trial')),
            phase=s['phase'],cursor=s['cursor'],retry=deepcopy(s['retry']),production_accepted=False)

    def native_step(self, frame):
        return self.runner.advance_v2(self,frame)

    def record_card_snapshot(self, frame):
        return self.runner.record_v2_snapshot(self,frame)

    def check_effect(self, operation_id, frame):
        return self.runner.check_v2_effect(self,operation_id,frame)

    def lifecycle(self, request_id, action, expected):
        with self.session.mutex:
            state=self._check()
            if self.mode!='offline': raise DeviceError('independent_lifecycle_acceptance_pending')
            if action not in ('close','launch'): raise DeviceError('lifecycle_semantics_unsupported')
            if state['pending_operation']: raise DeviceError('pending_native_operation_reconcile_first')
            self._claim(request_id,action)
            if action=='close':
                self.lifecycle_timing=next(iter(self.receipts.values()),None)
                self.lifecycle_frame_id=next(iter(self.frames),None)
            timing=self.lifecycle_timing
            self.frames.clear();self.event=None
            with self.bridge.store.transaction() as db:
                s=self.bridge.store.state(db)
                s['card_snapshot']=None;s['native_v2_snapshot']=None;s['entity_bindings']=None
                s['owned_runtime']['recovery_required']=True
                s['collector_watermark']=None
                self.bridge.store.save(db,s)
                self.bridge.store.event(db,'owned_tracking_invalidated',reason=action,clock=self.session.clock())
            try:
                result=self.session.controlled_app(action,expected,synthetic=True,
                    before_dispatch=lambda:self._check(allow_pending=True),timing=timing,frame_id=self.lifecycle_frame_id)
                self.generation=self.session.lifecycle_generation
                self._finish(request_id,result)
                with self.bridge.store.transaction() as db:
                    s=self.bridge.store.state(db);s['owned_runtime']['generation']=self.generation
                    s['owned_runtime']['last_frame']=None
                    # Invalid from close onward; original recovery expects ONE
                    # identity/card increment for a completed close/launch pair.
                    if action=='launch': s['party_generation']+=1;s['card_generation']+=1
                    s['state_version']+=1
                    self.bridge.store.save(db,s)
                return result
            except Exception as exc:
                self._finish(request_id,error=exc);raise

    def record_recovery_checkpoint(self, frame, checkpoint):
        """Freeze an offline pre-close checkpoint in the ORIGINAL store.

        Current pixel semantics are not accepted in production. Caller fields
        are explicitly synthetic; they cannot establish a live recovery point.
        """
        with self.session.mutex:
            self.validate_frame(frame)
            if self.mode!='offline': raise DeviceError('live_recovery_adapter_not_accepted')
            from critical_monitor import verify_recovery
            s=self._state()
            if s['pending_operation']: raise DeviceError('pending_native_operation_reconcile_first')
            if checkpoint.get('evidence_kind')!='synthetic_test_double':
                raise DeviceError('explicit_recovery_fixture_required')
            if (checkpoint.get('frame_id')!=frame['frame_id'] or
                checkpoint.get('captured_ms')!=frame['capture_started']['now_ms'] or
                any(checkpoint.get(k)!=s[k] for k in ('session_id','plan_sha256','quest_attempt_id',
                    'party_generation','card_generation','wave','turn'))):
                raise DeviceError('recovery_checkpoint_context_mismatch')
            if not verify_recovery(checkpoint,checkpoint,self.session.clock()['now_ms'])['verified']:
                raise DeviceError('recovery_checkpoint_incomplete')
            with self.bridge.store.transaction() as db:
                s=self.bridge.store.state(db)
                if s['owned_runtime'].get('recovery_checkpoint'):
                    raise DeviceError('recovery_checkpoint_already_bound')
                saved=dict(checkpoint=deepcopy(checkpoint),frame=deepcopy(frame),
                    collector_generation=self.generation,
                    progress={k:deepcopy(s[k]) for k in ('cursor','used_actions','retry')})
                s['owned_runtime']['recovery_checkpoint']=saved
                self.bridge.store.save(db,s)
                self.bridge.store.event(db,'owned_recovery_checkpoint',checkpoint=saved,
                    evidence_level='synthetic',clock=self.session.clock())
            return deepcopy(saved)

    def recovery_review(self, frame, before, after, progress_before, progress_after):
        with self.session.mutex:
            self.validate_frame(frame)
            if self.mode!='offline': raise DeviceError('live_recovery_adapter_not_accepted')
            from execution_local import recovery_review
            if after.get('frame_id')!=frame['frame_id'] or after.get('captured_ms')!=frame['capture_started']['now_ms']:
                raise DeviceError('recovery_frame_binding_mismatch')
            state=self._state()
            saved=state['owned_runtime'].get('recovery_checkpoint')
            if not saved or before!=saved['checkpoint'] or progress_before!=saved['progress']:
                raise DeviceError('persisted_recovery_checkpoint_required')
            if self.generation!=saved['collector_generation']+2 or self.lifecycle_timing is None:
                raise DeviceError('close_launch_pair_required')
            if state['owned_runtime'].get('recovery_review'):
                raise DeviceError('duplicate_recovery_review_rejected')
            if after.get('evidence_kind')!='synthetic_test_double':
                raise DeviceError('explicit_recovery_fixture_required')
            if any(after.get(k)!=state.get(k) for k in ('session_id','plan_sha256','quest_attempt_id','party_generation','card_generation')):
                raise DeviceError('recovery_current_context_mismatch')
            if progress_after!={k:state[k] for k in ('cursor','used_actions','retry')}:
                raise DeviceError('recovery_progress_not_current')
            log=self.lifecycle_timing or self.receipts[frame['frame_id']]
            log.record('recovery_observed',evidence_level='synthetic',details=dict(frame_id=frame['frame_id']))
            result=recovery_review(before,after,self.session.clock()['now_ms'],progress_before,progress_after)
            log.record('recovery_reconciled',evidence_level='synthetic',details=dict(verifier='execution_local.recovery_review',
                verified=result['verified'],evidence_ref=frame['original_path'],progress_before=progress_before,progress_after=progress_after))
            result=dict(result,automatic_resume=False,execution_eligible=False,evidence_level='synthetic')
            with self.bridge.store.transaction() as db:
                s=self.bridge.store.state(db);s['owned_runtime']['recovery_review']=result
                self.bridge.store.save(db,s)
                self.bridge.store.event(db,'owned_recovery_review',review=result,clock=self.session.clock())
            return result

    def stop(self):
        result=self.session.stop()
        self.bridge.stop_session()
        self.frames.clear();self.event=None
        return result

    def reconciliation_status(self):
        """Read original logs only. Does not clear uncertainty/STOP or redispatch."""
        return dict(self.describe(),session=self.session.status(),
                    recovery_state='unknown',automatic_resume=False)

    def timing_report(self, frame_id):
        from execution_timing import audit_trace, STAGES
        log=self.lifecycle_timing if frame_id==self.lifecycle_frame_id else self.receipts.get(frame_id)
        if log is None: raise DeviceError('timing_frame_not_retained')
        rows=[json.loads(x) for x in log.path.read_text(encoding='utf-8').splitlines()]
        return dict(audit_trace(rows),stage_ms={stage:next((r['clock']['now_ms'] for r in rows
            if r['stage']==stage),None) for stage in STAGES})
