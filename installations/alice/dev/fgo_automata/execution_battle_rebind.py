"""Entry-effect handoff into the SAME runtime event. No device/producer/ledger."""
from copy import deepcopy
from execution_native import require
from execution_pages import digest,identity
from execution_timing import CLOCK

VERSION='entry-battle-rebind01-20261104-1'
FIELDS=('scene','battle_context','party_slots','controls')


def prepare(runtime,entry_frame):
    """Validate already admitted current v2 fields BEFORE entry invalidates them."""
    runtime.validate_native_source(entry_frame)
    projection=entry_frame.get('battle_rebind_projection')
    if projection is None:
        return dict(status='blocked',version=VERSION,reason='battle_rebind_trusted_fields_missing',
            required_fields=list(FIELDS),source_frame_id=entry_frame['frame_id'])
    fid=entry_frame['frame_id'];raw=entry_frame['owned_frame']
    require(projection['owned_frame']==raw and projection['frame_id']==fid and
        projection['binding']==entry_frame['binding'],'battle_rebind_source_or_binding_changed')
    expected='synthetic_test_double' if runtime.mode=='offline' else 'verified_field_projection'
    require(projection['source']==expected and all(projection.get('field_evidence',{}).get(k)==fid for k in FIELDS),
        'battle_rebind_unverified_fields')
    identity(projection)
    members={m['party_member_id'] for m in runtime._check()['handoff']['plan']['party']}
    require(projection['scene']=='battle_attack_marker' and projection['battle_context']=={'wave':1,'turn':1} and
        set(projection['party_slots'])==members,'battle_rebind_scene_or_identity_unknown')
    party={m['party_member_id']:m['slot'] for m in entry_frame.get('party',[])}
    require(projection['party_slots']==party,'battle_rebind_entry_party_conflict')
    require(projection['resolution']==[2560,1440],'battle_rebind_layout_unsupported')
    controls=[c for c in projection['controls'] if c.get('role')=='inspect_cards' and
        c.get('binding')=={'purpose':'card_gate'} and c.get('enabled') is True and
        c.get('frame_id')==fid and c.get('evidence_id')]
    require(len(controls)==1 and len(controls[0].get('rect',[]))==4,'battle_rebind_layout_evidence_missing')
    x,y,x2,y2=controls[0]['rect']
    require(0<=x<x2<=2560 and 0<=y<y2<=1440,'battle_rebind_control_geometry_invalid')
    runtime.validate_frame(raw)
    return dict(status='prepared',version=VERSION,source_frame_id=fid,
        source_frame_sha256=raw['sha256'],source_projection_sha256=digest(projection),
        captured=deepcopy(raw['capture_started']),owner=deepcopy(runtime.session.lease.owner),
        device_session_id=raw['device_session_id'],device=deepcopy(raw['binding']),
        before_task=deepcopy(runtime.task_binding),scope=deepcopy(runtime.scope),
        collector_generation=runtime.generation,party_slots=deepcopy(projection['party_slots']),
        layout_id='alice-t1-jp-16x9-v1',source_kind=expected)


def consume(runtime):
    """Use only the committed entry handoff. No caller event/accepted/identity."""
    with runtime.session.mutex:
        s=runtime._check();handoff=s.get('battle_entry_handoff') or {}
        if runtime.event:
            old=s.get('battle_entry_rebound') or {}
            if old.get('handoff_sha256')==digest(handoff) and old.get('event')==runtime.event:
                return deepcopy(old)
            return dict(status='blocked',reason='battle_rebind_event_already_bound',device_dispatch=False)
        if handoff.get('status')!='prepared':
            return dict(status='blocked',reason=handoff.get('reason','battle_rebind_handoff_missing'),
                required_fields=list(FIELDS),device_dispatch=False)
        require(s['phase']=='awaiting_observation' and s['cursor']==0 and not s['used_actions'] and
            not s['pending_operation'] and not s.get('supervised_trial'),'battle_rebind_progress_or_old_trial')
        require(handoff['after_context']=={k:s[k] for k in handoff['after_context']} and
            handoff['owner']==runtime.session.lease.owner and handoff['scope']==runtime.scope and
            handoff['collector_generation']==runtime.generation==runtime.session.lifecycle_generation and
            handoff['device_session_id']==runtime.session.session_id and handoff['device']==runtime.session.binding,
            'battle_rebind_owner_or_context_changed')
        with runtime.bridge.store.connect() as db:
            rows=[__import__('json').loads(r[0]) for r in db.execute(
                "SELECT body FROM events WHERE body LIKE '%battle_entry_handoff%' ORDER BY seq DESC LIMIT 2")]
        require(rows and rows[0].get('event')=='battle_entry_handoff' and rows[0].get('handoff')==handoff,
            'battle_rebind_original_commit_required')
        now=runtime.session.clock();stamp=handoff['captured']
        require(all(now[k]==stamp[k] for k in CLOCK) and
            0<=now['now_ms']-stamp['now_ms']<=runtime.frame_max_age_ms(),'battle_rebind_frame_expired')
        # Action references are plan intent, while entities below come ONLY
        # from the admitted current party identity field. No card IDs are made.
        from execution_plan import _turn
        turn=_turn(s)
        refs=[a['action_id'] for a in turn['regular_actions']+turn['sl_actions']]+[g['group_id'] for g in turn['groups']]
        require(refs and len(refs)==len(set(refs)) and s['turn_id']==turn['turn_id'],'battle_rebind_action_refs_unknown')
        event=dict(event_id='entry-battle-'+digest(handoff),kind='t1',action_refs=refs,turn_id=s['turn_id'],
            layout_id=handoff['layout_id'],scene='battle_attack_marker',
            entities={member:member for member in handoff['party_slots']},
            identity_generation=s['party_generation'],party_generation=s['party_generation'],
            card_generation=s['card_generation'],collector_generation=runtime.generation)
        runtime.bind_event(event)  # Original binder/invalidations/journal, once.
        receipt=dict(status='rebound',version=VERSION,event=event,handoff_sha256=digest(handoff),
            clock=now,current_trial_required=runtime.mode!='offline',device_dispatch=False,
            card_entities_created=False,entity_namespace='verified_party_member_ref')
        with runtime.bridge.store.transaction() as db:
            state=runtime.bridge.store.state(db)
            require(state.get('battle_entry_handoff')==handoff,'battle_rebind_handoff_changed')
            state['battle_entry_rebound']=receipt;runtime.bridge.store.save(db,state)
            runtime.bridge.store.event(db,'battle_entry_rebound',receipt=receipt)
        return receipt


def consume_swap(runtime):
    """Rebind ONLY the original committed swap effect; never repeat its input."""
    return consume_effect(runtime,'swap')


def consume_success(runtime):
    """Only restore the saved read-only after-success observation context."""
    return consume_effect(runtime,'attack')


def consume_effect(runtime,kind):
    with runtime.session.mutex:
        state=runtime._check();f=state.get('native_v2_observation') or {}
        key='swap_event_rebound' if kind=='swap' else 'success_observation_rebound'
        op=runtime.bridge.get_operation(f.get('operation_id')) if f.get('operation_id') else None
        if not op or op.get('action',{}).get('kind')!=kind:
            return dict(status='blocked',reason='committed_'+kind+'_effect_required')
        if kind=='attack':
            require(state['handoff']['plan']['execution_scope'].get('after_stop')=='observe_front_only_no_T2_actions' and
                op.get('native_v2_commit',{}).get('receipt',{}).get('outcome')=='passed',
                'success_readonly_observation_not_configured_or_passed')
        receipt=op.get('native_v2_commit') or {};old=state.get(key) or {}
        if runtime.event:
            require(old.get('operation_id')==op['operation_id'] and old.get('event')==runtime.event,
                'swap_rebind_other_event_present')
            return deepcopy(old)
        require(op['status']=='effect_confirmed' and receipt.get('frame_sha')==digest(f) and
            receipt.get('receipt',{}).get('cursor')==state['cursor'] and
            state['phase']==('regular' if kind=='swap' else 'succeeded') and not state['pending_operation'] and
            (kind=='attack' or state['used_actions'][-1]==op['action']['source_action_id']), 'swap_rebind_original_commit_required')
        context=op['context'];raw=f['owned_frame']
        require(all(context[k]==state[k] for k in ('session_id','plan_sha256','quest_attempt_id','wave','turn')) and
            context['party_generation']+(1 if kind=='swap' else 0)==state['party_generation'] and
            context['card_generation']+1==state['card_generation'] and
            raw['owner']==runtime.session.lease.owner and raw['device_session_id']==runtime.session.session_id and
            raw['binding']==runtime.session.binding and raw['collector_generation']==runtime.generation,
            'swap_rebind_context_changed')
        stamp=raw['capture_started'];now=runtime.session.clock()
        require(all(stamp[k]==now[k] for k in CLOCK) and 0<=now['now_ms']-stamp['now_ms']<=1500,
            'swap_rebind_effect_expired')
        identity(f)
        require(f['field_evidence'].get('party_slots')==f['frame_id'],'swap_rebind_identity_unknown')
        event=deepcopy(op['runtime_event'])
        require(set(event['entities'])==set(f['party_slots']),'swap_rebind_entities_unknown')
        event.update(event_id=kind+'-effect-'+op['operation_id'],scene='battle_attack_marker',
            identity_generation=state['party_generation'],party_generation=state['party_generation'],
            card_generation=state['card_generation'],collector_generation=runtime.generation)
        runtime.bind_event(event)
        result=dict(status='rebound',operation_id=op['operation_id'],event=event,clock=now,
            party_slots=deepcopy(f['party_slots']),device_dispatch=False,card_entities_created=False)
        with runtime.bridge.store.transaction() as db:
            latest=runtime.bridge.store.state(db)
            require(latest['native_v2_observation']==f,'swap_rebind_commit_changed')
            latest[key]=result;runtime.bridge.store.save(db,latest)
            runtime.bridge.store.event(db,key,receipt=result,read_only=kind=='attack')
        return result
