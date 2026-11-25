"""Map existing 03 components to v3 event candidates and ORIGINAL field values.

No inference, collection, clock creation, plan expectations or source acceptance.
01 supplies its original frame/operation/binder history; 04 accepts fields later.
"""
from copy import deepcopy
from alice_t1_vision import critical_text_box_candidate,map_box
from t1_event_evidence03 import get,attack_window,boss_change,recovery_compare

VERSION='t1-component-events03-3'


def close_observations(frames,operation,cards,*,max_gap_ms,expected_damage_sha256):
    """Original local schemas, still candidates until independent field review.

    Fusion calibration/coverage are explicit calibrated leaves, NOT raw model
    scores or three result booleans. No clock, authority or entity is allocated.
    """
    attack=attack_window(frames,operation,cards,max_gap_ms=max_gap_ms,damage_model_sha256=expected_damage_sha256)
    out=dict(critical_observation=None,completion_observation=None,accepted=False,reasons=[])
    errors=[x for x in attack['reasons'] if x!='complete_attack_or_Extra_window_missing']
    if errors:out['reasons']=errors;return out
    index={f['frame_id']:i for i,f in enumerate(frames)}
    def coverage(f,key):
        v=get(f,key)
        if not isinstance(v,dict) or v.get('complete') is not True or v.get('occluded') is not False:return None
        a,b=index.get(v.get('start_frame_id')),index.get(v.get('end_frame_id'))
        if a is None or b is None or a>=b or b!=index[f['frame_id']]:return None
        gaps=[frames[i]['clock']['captured_ms']-frames[i-1]['clock']['captured_ms'] for i in range(a+1,b+1)]
        if type(v.get('max_gap_ms')) not in (int,float) or not max(gaps)<=v['max_gap_ms']<=max_gap_ms:return None
        return deepcopy(v)
    def confidence(f,key):
        v=get(f,key)
        return v if type(v) in (int,float) and .95<=v<=1 else None
    def common(f,schema):
        c=f['context']
        return dict(schema_version=schema,source='pixel_candidate',session_id=c['session_id'],
            attempt_id=operation['operation_id'],wave=c['wave'],turn=c['turn'],frame_id=f['frame_id'],
            captured_ms=f['clock']['captured_ms'],phase=get(f,'battle.phase'))
    reliable={}
    for f in frames:
        position=get(f,'attack.ordinal')
        if type(position)is not int or position not in (1,2,3):continue
        card=cards[position-1];cov=coverage(f,'attack.coverage');conf=confidence(f,'attack.fusion_confidence')
        if (cov is None or conf is None or get(f,'battle.phase')!='player_attack' or
                get(f,'attack.kind')!='normal' or get(f,'attack.actor')!=card['owner'] or
                get(f,'attack.color')!=card['color'] or get(f,'attack.damage_region_visible') is not True or
                f.get('operation_id')!=operation['operation_id'] or
                f.get('evidence',{}).get('attack.damage_class',{}).get('model_sha256')!=expected_damage_sha256):continue
        window=frames[index[cov['start_frame_id']]:index[cov['end_frame_id']]+1]
        if (get(window[0],'attack.card_start') is not True or get(window[-1],'attack.card_end') is not True or
                any(get(w,'attack.ordinal')!=position or get(w,'attack.actor')!=card['owner'] or
                    get(w,'attack.color') not in (None,card['color']) or
                    get(w,'attack.kind')!='normal' or get(w,'attack.damage_region_visible') is not True for w in window)):continue
        positive=get(f,'attack.critical_text') is True and get(f,'attack.damage_class')=='critical'
        negative=get(f,'attack.noncritical_positive') is True and get(f,'attack.damage_class')=='normal'
        if any((positive and get(w,'attack.noncritical_positive') is True or
                negative and get(w,'attack.critical_text') is True) for w in window):continue
        validation=get(f,'attack.negative_validation_id')
        if positive==negative or negative and (not isinstance(validation,str) or not validation):continue
        o=common(f,'critical-observation-1')
        o.update(position=position,actor_id=card['owner'],card_entity_id=card['entity_id'],
            binding_evidence_id=operation['operation_id']+':card_'+str(position),evidence_id=f['frame_id'],
            value=positive,confidence=conf,damage_region_visible=True,coverage=cov,
            proof_kind='critical_damage_popup' if positive else 'validated_noncritical_damage',
            negative_validation_id=validation if negative else None)
        if position in reliable and reliable[position] is not None and reliable[position]['value']!=positive:
            out['reasons'].append('conflicting_reliable_hit:'+str(position));reliable[position]=None
        elif position not in reliable or reliable[position] is not None:reliable[position]=o
        if f is frames[-1] and reliable[position] is not None:out['critical_observation']=o
    last=frames[-1];cov=coverage(last,'completion.coverage');conf=confidence(last,'completion.fusion_confidence')
    bars=get(last,'enemy.remaining_bars');slot=get(last,'enemy.slot');boss=get(last,'enemy.binding_id')
    if (attack['attack_finished'] is True and attack['extra_finished'] is True and cov and conf is not None and
            cov['start_frame_id']==frames[0]['frame_id'] and get(last,'battle.phase')=='post_player_attack' and
            get(last,'enemy.count')==1 and boss and slot and type(bars)is int and bars>=0 and
            all(reliable.get(i) is not None for i in (1,2,3))):
        fact=lambda v:dict(value=v,confidence=conf,evidence_id=last['frame_id'])
        o=common(last,'battle-frame-1');o.update(enemy_binding_id=boss,coverage=cov,
            critical=[dict(value=reliable[i]['value'],confidence=reliable[i]['confidence'],evidence_id=reliable[i]['evidence_id']) for i in (1,2,3)],
            completion=dict(chain_resolved=fact(True),extra_resolved=fact(True)),enemies={slot:fact(bars)})
        out['completion_observation']=o
    if out['critical_observation'] is None:out['reasons'].append('current_reliable_hit_window_missing')
    if out['completion_observation'] is None:out['reasons'].append('complete_reliable_attack_Extra_Boss_window_missing')
    return out


def recovery_candidates(pixel,fields,roster,operations):
    """Same-frame visual facts joined to ORIGINAL committed operation semantics.

    No Store used_actions/cursor is accepted here. A completed operation alone
    never proves that its cooldown/effect survived a restart.
    """
    from t1_evidence_fields03 import evidence_fields
    facts=evidence_fields(pixel,roster);r=facts['recovery'];out={};missing=[]
    def field(name):
        leaf=fields.get(name) or {};e=leaf.get('evidence') or []
        if leaf.get('status') not in ('candidate','verified') or not e:return None
        if any(x.get('frame_id')!=pixel['frame_id'] or x.get('frame_sha256')!=pixel['frame_sha256'] for x in e):
            raise ValueError('recovery_packet_field_frame_changed:'+name)
        return deepcopy(leaf.get('value'))
    party=field('party_slots');cards=field('cards');skills=field('skills');targets=field('target_effects') or {}
    visible={x['member']:x for x in r['visible_members']}
    if not party or set(party)!=set(visible) or any(party[m]!=visible[m]['slot'] for m in visible):
        missing.append('current_complete_party_HP_NP_scope')
    for name in ('hp','np'):
        values={m:x[name]['value'] for m,x in visible.items()}
        if party and set(values)==set(party) and all(type(v)is int and v>=0 for v in values.values()):
            out[name]=dict.fromkeys(('member'+str(i) for i in range(1,7)))
            out[name].update(values)
        else:missing.append(name)
    quest=r['quest_identity']['value']
    if isinstance(quest,str) and quest:out['quest_identity']=quest
    else:missing.append('quest_identity')
    effects=r['effects']
    if party and {x['member'] for x in effects}==set(party) and all(x['content'] is not None for x in effects):
        out['effects']=[dict(member=x['member'],content=deepcopy(x['content'])) for x in sorted(effects,key=lambda x:x['member'])]
    else:missing.append('semantic_Buff_content_complete')
    cooldowns={k:v.get('cooldown') for k,v in (skills or {}).items()}
    if cooldowns and all(type(v)is int and v>=0 for v in cooldowns.values()):out['cooldowns']=cooldowns
    else:missing.append('complete_current_cooldowns')
    used=[];used_missing=[]
    for op in operations:
        a=op.get('action') or {};kind=a.get('kind');context=op.get('context') or {}
        if kind not in ('skill','sl_skill','swap'):continue
        if any(context.get(k)!=pixel['context'].get(k) for k in ('session_id','plan_sha256','quest_attempt_id','wave','turn')):
            used_missing.append('skill_history_attempt_mismatch');continue
        if op.get('status')!='effect_confirmed' or not (op.get('native_v2_commit') or {}).get('receipt',{}).get('effect_confirmed'):
            used_missing.append('skill_history_not_effect_committed');continue
        aid=a.get('source_action_id');semantic=a.get('semantic') or {};actor=semantic.get('actor_ref')
        slot=(party or {}).get(actor);cd=cooldowns.get(aid)
        if kind=='swap':
            # Current six-slot swap and master cooldown need independent optical
            # proof; a historical swap receipt cannot supply either value.
            expected=deepcopy((op.get('pre_observation') or {}).get('party_slots') or {})
            outgoing,incoming=semantic.get('out_ref'),semantic.get('in_ref')
            if outgoing in expected and incoming in expected:expected[outgoing],expected[incoming]=expected[incoming],expected[outgoing]
            else:expected={}
            good=(get(pixel,'master.skill.3.cooldown')==cd and type(cd)is int and cd>0 and
                len(expected)==6 and party==expected)
        else:
            good=(slot is not None and type(cd)is int and cd>0 and
                get(pixel,f'skill.{slot}.{semantic.get("skill")}.cooldown')==cd)
            target=semantic.get('target_ref')
            if target:
                evidence=targets.get(aid) or {}
                good=good and evidence.get('member')==target and evidence.get('frame_id')==pixel['frame_id'] and bool(evidence.get('evidence_id'))
        if not good or not aid or aid in used:used_missing.append('observed_skill_effect:'+str(aid))
        else:used.append(aid)
    if not used_missing:out['observed_used_skills']=used
    missing+=used_missing
    boss=field('enemy') or {};identity=get(pixel,'enemy.identity_ref');bars=get(pixel,'enemy.remaining_bars');slot=get(pixel,'enemy.slot')
    if (get(pixel,'enemy.count')==1 and boss.get('count')==1 and boss.get('binding_id')==get(pixel,'enemy.binding_id') and
            boss.get('binding_id') and identity and slot and type(bars)is int and bars>=0 and type(get(pixel,'enemy.hp'))is int):
        boss.update(identity_ref=identity,slot=slot,bars=bars,hp=get(pixel,'enemy.hp'),evidence_id=pixel['frame_id']);out['enemy']=boss
    else:missing.append('enemy_identity_slot_HP_remaining_bars')
    if not isinstance(cards,list) or len(cards)!=5 or any(not c.get('owner') or not c.get('color') or c.get('selectable') is not True for c in cards):
        missing.append('current_five_cards')
    out['recovery_complete']=not missing
    return dict(fields=out,missing=sorted(set(missing)),facts=facts,accepted=False)


def component_frame(packet,pixel,*,expected_damage_sha256):
    """Same-frame AliceT1Vision packet + owned calibrated_pixel diagnostic.

    Archived replay may have no clock/context; those values remain missing and
    the existing temporal reader will explicitly refuse its event conclusion.
    """
    f=packet['frame'];d=packet['diagnostics']['t1'];geometry=d['geometry']
    if f['frame_id']!=pixel['frame_id'] or f['sha256']!=pixel['frame_sha256'] or [f['width'],f['height']]!=pixel['size']:
        raise ValueError('component_and_owned_pixels_differ')
    if packet['context']!=pixel['context']:raise ValueError('component_attempt_or_generation_differs')
    out=deepcopy(pixel);out.setdefault('values',{});out.setdefault('evidence',{})
    for key in ('attack.damage_class','attack.critical_text','attack.noncritical_positive','enemy.break_popup'):
        out['values'].pop(key,None);out['evidence'].pop(key,None)
    out['component_mapping']=dict(version=VERSION,accepted=False,reasons=[],input_source=deepcopy(packet.get('source')))
    def put(key,value,method,boxes=(),model=None):
        if value is None:return
        out['values'][key]=value;out['evidence'][key]=dict(frame_id=f['frame_id'],frame_sha256=f['sha256'],method=method,
            model_sha256=model,rois_original_xyxy=[map_box(b,geometry['canonical_size'],geometry['viewport_xyxy']) for b in boxes])
    banner=d.get('attack_banner',{});ordinal=banner.get('position');damage=d.get('damage',{});legacy=damage.get('legacy',{})
    raw=damage.get('raw') or {};weights=raw.get('weights_sha256')
    # A banner supplies an ordinal, never an actor or ordinary-vs-NP assertion.
    if get(out,'attack.kind')=='normal' and banner.get('extra') is False and ordinal in (1,2,3):
        put('attack.ordinal',ordinal,'existing_attack_banner_position')
    if banner.get('extra') is True:put('attack.kind','extra','existing_positive_Extra_banner')
    model_ok=bool(expected_damage_sha256 and weights==expected_damage_sha256 and legacy.get('model_sha256')==weights)
    proof=critical_text_box_candidate(legacy,banner,damage.get('critical_word',{}))
    if not model_ok:out['component_mapping']['reasons'].append('v4_not_run_or_model_version_differs')
    elif legacy.get('conflict'):out['component_mapping']['reasons'].append('conflicting_damage_classes')
    elif proof['value'] is True:
        x,y,w,h=damage['critical_word']['box']
        put('attack.critical_text',True,'CRITICAL_glyph_and_spatial_damage_box',[[x,y,x+w,y+h]],weights)
        put('attack.damage_class','critical','v4_popup_plus_CRITICAL_shape',
            [b['xyxy'] for b in legacy['positive']],weights)
    elif legacy.get('negative'):
        boxes=[n['box']['xyxy'] for n in legacy['negative'] if n.get('appearance',{}).get('accepted') is True]
        if boxes:
            put('attack.damage_class','normal','v4_normal_number_plus_supported_blue_digit_shape',boxes,weights)
            put('attack.noncritical_positive',True,'explicit_normal_candidate_not_absence_of_CRITICAL',boxes,weights)
    else:out['component_mapping']['reasons'].append('explicit_actual_damage_evidence_missing')
    candidates=d.get('break',{}).get('candidates',[])
    if len(candidates)==1 and candidates[0].get('present') is True:
        put('enemy.break_popup',True,'existing_positive_Break_word',[candidates[0]['xyxy']],d['break'].get('template_sha256'))
    # These are optical leaves only; no copied caller/plan completion flags.
    for src,key in (('attack_finished','attack.complete'),('extra_finished','extra.complete')):
        leaf=d.get('fields',{}).get(src,{})
        if leaf.get('support')=='supported' and leaf.get('value') is True:
            put(key,True,'existing_explicit_'+src)
    for key in ('attack.actor','attack.kind','attack.ordinal'):
        if get(out,key) is None:out['component_mapping']['reasons'].append(key+'_unknown')
    from t1_evidence_fields03 import evidence_fields
    out['component_mapping']['visual_facts']=evidence_fields(out,[])['hit']
    return out


def event_fields(frames,operation,cards,*,before_boss,max_gap_ms,expected_damage_sha256):
    """Return original envelope field VALUES plus unaccepted diagnostics.

    Missing group/Boss binding cannot be replaced with a dummy string merely to
    pass the original schema. Individual results remain visible in diagnostics.
    """
    if any(not isinstance(f.get('clock'),dict) or not isinstance(f.get('lifecycle'),dict) for f in frames):
        raise ValueError('original_event_clock_and_owner_required_no_archival_retimestamp')
    attack=attack_window(frames,operation,cards,max_gap_ms=max_gap_ms,damage_model_sha256=expected_damage_sha256)
    if not any(r!='complete_attack_or_Extra_window_missing' for r in attack['reasons']):
        from attack_hit_evidence_candidate import actual_critical_for_card
        index={f['frame_id']:f for f in frames}
        for i,hits in enumerate(attack['hit_windows']):
            samples=[]
            for hit in hits:
                row=index[hit['frame_id']]
                samples.append(dict(observed_color=get(row,'attack.color'),
                    damage_class=get(row,'attack.damage_class'),
                    critical_text=get(row,'attack.critical_text'),
                    noncritical_positive=get(row,'attack.noncritical_positive')))
            attack['actual_critical'][i]=actual_critical_for_card(cards[i]['color'],samples)
        # Color belongs to the card timeline even before the first damage numeral.
        for row in frames:
            ordinal=get(row,'attack.ordinal')
            if type(ordinal) is not int or not 1<=ordinal<=len(cards):continue
            card=cards[ordinal-1]
            if (row.get('operation_id')==operation['operation_id'] and get(row,'attack.kind')=='normal' and
                    get(row,'attack.actor')==card['owner'] and get(row,'attack.color') not in (None,card['color'])):
                attack['actual_critical'][ordinal-1]=None
    boss=boss_change(before_boss,frames[-1]) if frames and before_boss is not None else dict(break_observed=None,reasons=['Boss_before_frame_missing'])
    first_break=(True if boss['break_observed'] is True and get(before_boss,'enemy.bar_index')==0 else None)
    fields={};reason=[];last=frames[-1] if frames else {};identity=get(last,'enemy.binding_id')
    binding_errors=[r for r in attack['reasons'] if r!='complete_attack_or_Extra_window_missing']
    if identity and not boss['reasons'] and operation['action'].get('group_id') and not binding_errors:
        fields['attack_result']=dict(operation_id=operation['operation_id'],group_id=operation['action']['group_id'],
            slots=[c['slot'] for c in cards],enemy_binding_id=identity,attack_finished=attack['attack_finished'],
            extra_finished=attack['extra_finished'],actual_critical=attack['actual_critical'],damage=[None]*3)
        fields['enemy']=dict(count=1,binding_id=identity,hp=get(last,'enemy.hp'),bar_index=get(last,'enemy.bar_index'),break_observed=first_break)
    else:reason.append('original_group_or_complete_unique_Boss_binding_missing')
    return dict(version=VERSION,fields=fields,attack=attack,boss=boss,first_break=first_break,reasons=reason,
        accepted=False,critical_observation=None,completion_observation=None,device_dispatch=False)


def recovery_frame(envelope,pixel):
    """Map same-frame original leaves; no used_actions/cursor/quest prediction."""
    if envelope['frame']['frame_id']!=pixel['frame_id'] or envelope['frame']['sha256']!=pixel['frame_sha256']:
        raise ValueError('recovery_field_frame_differs')
    if envelope['binding']!=pixel['context']:raise ValueError('recovery_field_context_differs')
    out=deepcopy(pixel);out.setdefault('values',{});out.setdefault('evidence',{})
    def put(key,value,original_evidence):
        out['values'][key]=value;out['evidence'][key]=dict(frame_id=pixel['frame_id'],frame_sha256=pixel['frame_sha256'],
            method='same_original_field_projection',original_evidence=deepcopy(original_evidence))
    for name,leaf in envelope['fields'].items():
        if leaf['status']=='unknown' or leaf['value'] is None:continue
        evidence=leaf['evidence']
        if not evidence or any(e.get('frame_id')!=pixel['frame_id'] or e.get('frame_sha256')!=pixel['frame_sha256'] for e in evidence):
            raise ValueError('recovery_leaf_not_same_original_frame:'+name)
        v=leaf['value']
        if name in ('hp','np','party_slots','effects','enemy','battle_context','quest_identity','observed_used_skills','cooldowns'):put(name,v,evidence)
        if name=='party_slots':put('party',sorted(v),evidence)
        if name=='skills' and get(out,'cooldowns') is None:put('cooldowns',{k:s.get('cooldown') for k,s in v.items()},evidence)
        if name=='cards':
            put('cards',[c['owner']+':'+c['color'] if c.get('owner') and c.get('color') else None for c in v],evidence)
    return out


def recovery_fields(before_envelope,before_pixel,after_envelope,after_pixel,*,max_gap_ms,lifecycle_transition=None):
    return recovery_compare(recovery_frame(before_envelope,before_pixel),recovery_frame(after_envelope,after_pixel),
        max_gap_ms=max_gap_ms,lifecycle_transition=lifecycle_transition)
