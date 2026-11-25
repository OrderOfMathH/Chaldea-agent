"""Strict native T1 field joins. No device, cursor, acceptance or new protocol."""
from copy import deepcopy

VERSION='t1-native-readers03-20261105-2'


def support_projection(report,plan,*,frame_sha256,list_generation):
    """Return diagnostic leaves and the existing envelope-2 support_list value.

    Requirements select templates, never supply pixel values. The existing
    same-row validator also rejects append-panel values and cross-row evidence.
    No physical selection permission or stable friend track is manufactured.
    """
    from support_policy import freeze_support
    from alice_t1_vision import support_fields
    snapshot=freeze_support(plan)
    if report.get('frame_sha256')!=frame_sha256 or report.get('frame_id')!=frame_sha256:
        raise ValueError('support_original_pixel_hash_changed')
    if report.get('list_generation')!=list_generation:raise ValueError('support_list_generation_changed')
    if report.get('original_size')!=[2560,1440]:raise ValueError('native_support_geometry_required')
    rows=support_fields(report,snapshot)
    ids=[r['row_id'] for r in rows]
    if len(ids)!=len(set(ids)):raise ValueError('duplicate_support_row')
    for row in rows:
        # The old reader reports normalized ROI. Explicit original coordinates
        # are diagnostic evidence, never executable coordinates.
        for leaf in row['fields'].values():
            box=leaf.get('roi')
            leaf['roi_native_xywh']=[v*2 for v in box] if box else None
        original=next(r for r in report['support_rows'] if r['row_id']==row['row_id'])
        eid=original.get('selection_evidence_id');ev=report['evidence'].get(eid,{})
        valid=(original.get('selectable') is True and original.get('candidate_id')==eid and
            ev.get('frame_id')==frame_sha256 and ev.get('list_generation')==list_generation and
            ev.get('row_id')==row['row_id'] and ev.get('field')=='selectable' and ev.get('value') is True)
        row['candidate_id']=eid if valid else None
        row['selectable']=True if valid else None
    if report.get('scene')!='support_list' or not isinstance(list_generation,str) or not list_generation:
        return rows,None
    value=dict(list_generation=list_generation,rows=[])
    for row in rows:
        known={k:f['value'] for k,f in row['fields'].items() if f['value'] is not None}
        evidence={k:f['evidence_id'] for k,f in row['fields'].items() if f['value'] is not None}
        value['rows'].append(dict(row_id=row['row_id'],candidate_id=row['candidate_id'],selectable=row['selectable'],
            values=deepcopy(known),field_evidence_ids=evidence))
    return rows,value


def master_equipment_context(pixel,bound_master=None):
    """Visible equipment or original entry fact; never add hidden pixel keys."""
    from t1_event_evidence03 import get
    visible={key:get(pixel,'master.'+key) for key in ('id','level')}
    if bound_master is not None:
        if any(visible[key] is not None and visible[key]!=bound_master[key] for key in visible) or get(pixel,'master.equipped') is False:
            raise ValueError('visible_master_conflicts_with_original_entry')
        return {key:bound_master[key] for key in ('id','level')}
    if (type(visible['id'])is int and type(visible['level'])is int and
            get(pixel,'master.equipped') is True):return visible
    return None


def calibrated_projection(pixel,party,roster,actions,*,bound_action=None,bound_master=None,bound_card_party=None):
    """Translate actual calibrated pixels into original field VALUES only.

    Physical identities are Atlas appearances; aliasing never uses initial_slot.
    Card entity IDs and selection acceptance remain original binder's concern.
    """
    from t1_event_evidence03 import get
    out={};diagnostics=dict(selected_order=[],unknown=[],action_effects='separate_original_operation_join')
    if pixel.get('domain')!='native' or pixel.get('size')!=[2560,1440]:
        return out,dict(diagnostics,reason='reference_or_synthetic_domain_not_native_projection')
    def member(atlas):
        matches=[r['party_member_id'] for r in roster if atlas is not None and (r.get('data_ref') or {}).get('svt_id')==atlas]
        return matches[0] if len(matches)==1 else None
    party=party or {};skills={};master=master_equipment_context(pixel,bound_master)
    if bound_action is not None:
        semantic=bound_action['semantic']
        actions=[a for a in actions if a['action_id']==bound_action['source_action_id'] and
            all(a.get(k)==semantic.get(k) for k in ('actor_ref','skill','target_ref','editor_special_option'))]
    scene=get(pixel,'scene')
    held_card_party=(scene=='battle_cards' and bound_card_party is not None and
        bound_card_party.get('basis')=='original_returned_card_open' and bound_card_party.get('current_pixels') is False and
        bound_card_party.get('party_slots')==party and bound_card_party.get('current_frame_id')==pixel['frame_id'])
    def front_card_member(slot):
        who=member(get(pixel,f'card.{slot}.atlas_id'))
        return who if party.get(who) in (1,2,3) else None
    def np_member(slot):
        observed=member(get(pixel,f'np_card.{slot}.atlas_id'))
        if observed is not None:return observed
        if held_card_party and get(pixel,f'np_card.{slot}.atlas_id') is None:
            selected=[r for r in bound_card_party.get('selected_np',[]) if r['slot']==slot and
                party.get(r['owner'])==slot and r['order']==get(pixel,f'np_card.{slot}.order')]
            if len(selected)==1:return selected[0]['owner']
        return None
    def current_np(name,slot):
        identities=[member(get(pixel,f'{stem}.{slot}.atlas_id')) for stem in ('ally','np_card')]
        if not (name in identities or held_card_party) or any(m not in (None,name) for m in identities):return None
        charge=get(pixel,f'ally.{slot}.np')
        return charge if type(charge)is int and 0<=charge<=500 else None
    if scene in ('battle_attack_marker','battle_cards','target_selection','swap_selection','master_menu','skill_confirmation','special_option_selection','battle_animation','battle_result','quest_reward'):
        out['scene']=scene
    wave,turn=get(pixel,'battle.wave'),get(pixel,'battle.turn')
    if type(wave)is int and wave>0 and type(turn)is int and turn>0:
        out['battle_context']=dict(wave=wave,turn=turn)
    for a in actions:
        if a.get('kind')=='swap':
            if get(pixel,'master.menu') is True and get(pixel,'master.id')==210:
                stem=f'master.skill.{a.get("master_skill")}'
                ready=get(pixel,stem+'.ready');enabled=get(pixel,stem+'.enabled');cd=get(pixel,stem+'.cooldown')
                if (ready is True and enabled is True) or (type(cd)is int and cd>0):
                    skills[a['action_id']]=dict(available=None if ready is True and cd else ready is True and enabled is True,
                        cooldown=cd,target_semantics_confirmed=None)
            continue
        if a.get('kind') not in ('skill','sl_skill'):continue
        slot=party.get(a.get('actor_ref'));stem=f'skill.{slot}.{a.get("skill")}'
        identity=member(get(pixel,f'ally.{slot}.atlas_id'))
        if a.get('actor_ref')=='master':
            if not master or master['id']!=210 or a.get('skill')!=1:continue
            stem='master.skill.1'
        elif slot not in (1,2,3) or identity!=a.get('actor_ref'):continue
        cd=get(pixel,stem+'.cooldown');ready=get(pixel,stem+'.ready');enabled=get(pixel,stem+'.enabled')
        available=None
        if type(cd)is int and cd>0:available=False if ready is not True else None
        elif ready is True and enabled is True:available=True
        if cd is not None or available is not None:
            target_mode=get(pixel,stem+'.target_semantics_confirmed')
            skills[a['action_id']]=dict(available=available,cooldown=cd,target_semantics_confirmed=target_mode if type(target_mode)is bool else None)
    if skills:out['skills']=skills
    confirmation=get(pixel,'input.skill_confirmation')
    if type(confirmation)is bool:
        out['input_profile']=dict(skill_confirmation=confirmation,special_option=None)
    if master and master['id']==210:
        out['mystic_code']=dict(master,order_change_ready=None)
    if scene=='battle_cards':
        buttons={};unavailable={}
        for slot in (1,2,3):
            stem=f'np_card.{slot}';who=np_member(slot)
            if who is None:
                name=next((name for name,position in party.items() if position==slot),None)
                charge=current_np(name,slot) if name else None
                if (type(charge)is int and charge<100 and get(pixel,stem+'.enabled') is not True and
                        get(pixel,stem+'.order') in (None,0) and get(pixel,stem+'.atlas_id') is None):
                    unavailable[slot]=dict(owner=name,charge=charge,basis='current_readable_NP_below_100',
                        frame_id=pixel['frame_id'],evidence=deepcopy(pixel['evidence'][f'ally.{slot}.np']))
                continue
            if party.get(who)!=slot:continue
            enabled=get(pixel,stem+'.enabled');sealed=get(pixel,stem+'.sealed');order=get(pixel,stem+'.order')
            available=(True if enabled is True and sealed is False and order==0 else
                       False if enabled is False or sealed is True or type(order)is int and order>0 else None)
            buttons[who]=dict(owner=who,slot=slot,selectable=available,entity_id=None,frame_id=pixel['frame_id'],order=order)
        if buttons:out['np_cards']=buttons
        diagnostics['unavailable_np_slots']=unavailable
        if get(pixel,'cards.complete') is True and get(pixel,'cards.selection_complete') is True and len(buttons)+len(unavailable)==3:
            selected=[];complete=True
            for kind,slots in (('normal',range(1,6)),('np',range(1,4))):
                for slot in slots:
                    if kind=='np' and slot in unavailable:continue
                    stem=f'card.{slot}' if kind=='normal' else f'np_card.{slot}'
                    order=get(pixel,stem+'.order');who=np_member(slot) if kind=='np' else front_card_member(slot)
                    if type(order)is not int or not 0<=order<=3 or who not in party:complete=False;continue
                    if order:selected.append((order,dict(kind=kind,slot=slot,owner=who)))
            selected.sort(key=lambda r:r[0])
            if complete and [r[0] for r in selected]==list(range(1,len(selected)+1)):
                out['card_selection']=[r[1] for r in selected]
    for a in actions:
        if a.get('editor_special_option')!='不付与即死':continue
        stem='special_option.no_instant_death'
        if (scene=='special_option_selection' and get(pixel,'special_option.actor_atlas_id')==405900 and
                member(get(pixel,'special_option.actor_atlas_id'))==a.get('actor_ref') and a.get('skill')==3 and
                get(pixel,'special_option.skill')==3 and get(pixel,stem+'.label')=='不付与即死'):
            leaf=pixel.get('evidence',{}).get(stem+'.label',{})
            if leaf.get('evidence_id'):
                out.setdefault('special_options',{})[a['action_id']]=dict(option='不付与即死',selectable=get(pixel,stem+'.enabled'),
                    frame_id=pixel['frame_id'],evidence_id=leaf['evidence_id'])
    for field in ('hp','np'):
        values={'member'+str(i):None for i in range(1,7)}
        for name,slot in party.items():
            if slot in (1,2,3) and (member(get(pixel,f'ally.{slot}.atlas_id'))==name or field=='np' and current_np(name,slot) is not None):
                value=get(pixel,f'ally.{slot}.{field}')
                if type(value)is int and value>=0 and (field!='np' or value<=500):values[name]=value
        if any(v is not None for v in values.values()):out[field]=values
    if get(pixel,'cards.complete') is True:
        rows=[];orders=[]
        for slot in range(1,6):
            stem=f'card.{slot}';color=get(pixel,stem+'.color');order=get(pixel,stem+'.order')
            enabled=get(pixel,stem+'.enabled');disabled=get(pixel,stem+'.disabled')
            selectable=(True if enabled is True and disabled is False and order==0 else
                        False if disabled is True and enabled is False or type(order)is int and order>0 else None)
            rows.append(dict(slot=slot,owner=front_card_member(slot),color=color if color in ('Q','A','B') else None,
                selectable=selectable,entity_id=None))
            if type(order)is int and order in (1,2,3):orders.append(dict(slot=slot,order=order))
        if len({r['order'] for r in orders})!=len(orders):
            diagnostics['unknown'].append('conflicting_card_order');orders=[]
            for row in rows:row['selectable']=None
        out['cards']=rows;diagnostics['selected_order']=orders
    if get(pixel,'target.window') is True:
        slot=get(pixel,'target.selected_slot')
        who=member(get(pixel,f'target.{slot}.atlas_id')) if slot in (1,2,3) else None
        if who:out['selected_members']=[who]
    if get(pixel,'swap.window') is True and get(pixel,'swap.complete') is True:
        members=[member(get(pixel,f'swap.{i}.atlas_id')) for i in range(1,7)]
        selected=get(pixel,'swap.selected_slots')
        if all(members) and len(set(members))==6:
            out['party_slots']={name:i for i,name in enumerate(members,1)}
            if isinstance(selected,list) and len(selected)==2 and len(set(selected))==2 and all(type(i)is int and 1<=i<=6 for i in selected):
                out['selected_members']=[members[i-1] for i in selected]
    diagnostics['effect_target_member']=member(get(pixel,'effect.target_atlas_id'))
    diagnostics['attack_actor_member']=member(get(pixel,'attack.actor_atlas_id'))
    if get(pixel,'buffs.complete') is True:
        effects=[];complete=bool(party)
        for name,slot in party.items():
            if slot not in (1,2,3):complete=False;continue
            icons=get(pixel,f'ally.{slot}.buffs')
            if member(get(pixel,f'ally.{slot}.atlas_id'))!=name or icons is None:complete=False;continue
            effects.append(dict(member=name,visual_icons=icons,frame_id=pixel['frame_id']))
        if complete:out['effects']=effects
    controls=calibrated_controls(pixel,party,roster,actions,bound_action=bound_action,bound_master=bound_master)
    # Physical cards and NPs share ordinal markers, not a screen-slot namespace.
    if 'card_selection' in out and len(out['card_selection'])<3:
        role='card_'+str(len(out['card_selection'])+1)
        for kind,rows in (('normal',out.get('cards') or []),('np',(out.get('np_cards') or {}).values())):
            for row in rows:
                if row.get('selectable') is not True or not row.get('owner'):continue
                key=('card.' if kind=='normal' else 'np_card.')+str(row['slot'])+'.control'
                leaf=pixel.get('evidence',{}).get(key,{})
                rect=leaf.get('roi_original_xyxy')
                if get(pixel,key) is not True or not leaf.get('evidence_id') or not isinstance(rect,list) or len(rect)!=4:continue
                binding=dict(kind=kind,owner=row['owner'],slot=row['slot'],entity_id=None)
                if kind=='normal':binding['color']=row['color']
                controls.append(dict(role=role,binding=binding,rect=rect,frame_id=pixel['frame_id'],enabled=True,evidence_id=leaf['evidence_id']))
    if controls:out['controls']=controls
    return out,diagnostics


def calibrated_controls(pixel,party,roster,actions,*,bound_action=None,bound_master=None):
    """Original role/rect/binding shapes; only POSITIVE whole-button evidence.

    Current Atlas identity plus observed position supplies binding. A fixed ROI,
    expected plan slot or visible face alone cannot produce a control. Master
    equipment is deliberately not proven here, so its menu leaf stays separate.
    """
    import hashlib,json
    from t1_event_evidence03 import get
    controls=[];party=party or {}
    if pixel.get('domain')!='native' or pixel.get('size')!=[2560,1440]:return controls
    master=master_equipment_context(pixel,bound_master)
    def member(atlas):
        ids=[r['party_member_id'] for r in roster if atlas is not None and (r.get('data_ref') or {}).get('svt_id')==atlas]
        return ids[0] if len(ids)==1 else None
    def add(key,role,binding):
        evidence=pixel.get('evidence',{}).get(key,{})
        rect=evidence.get('roi_original_xyxy')
        if get(pixel,key) is not True or not isinstance(rect,list) or len(rect)!=4 or any(type(x)is not int for x in rect):return
        if not 0<=rect[0]<rect[2]<=2560 or not 0<=rect[1]<rect[3]<=1440:return
        eid=hashlib.sha256(json.dumps([pixel['frame_sha256'],key,rect,binding],sort_keys=True).encode()).hexdigest()
        controls.append(dict(role=role,rect=rect,frame_id=pixel['frame_id'],binding=binding,evidence_id=eid,enabled=True))
    if get(pixel,'scene')=='battle_cards':
        add('cards.back.control','back_from_cards',dict(purpose='card_gate'))
    if get(pixel,'scene')=='battle_attack_marker':
        seen=set()
        for a in actions:
            slot=party.get(a.get('actor_ref'));stem=f'skill.{slot}.{a.get("skill")}'
            if a.get('kind') not in ('skill','sl_skill') or slot not in (1,2,3):continue
            if member(get(pixel,f'ally.{slot}.atlas_id'))!=a.get('actor_ref'):continue
            cd=get(pixel,stem+'.cooldown')
            if get(pixel,stem+'.ready') is not True or get(pixel,stem+'.enabled') is not True or (type(cd)is int and cd>0):continue
            if stem in seen:continue
            seen.add(stem);add(stem+'.control','skill',dict(actor=a['actor_ref'],skill=a['skill'],slot=slot))
        if master and master['id']==210:
            add('master.menu.control','master_menu',dict(mystic_code=master,skill=None))
    if get(pixel,'scene')=='master_menu' and master and master['id']==210:
        add('master.menu.close.control','master_menu_close',dict(mystic_code=master,skill=None))
        if get(pixel,'master.skill.1.ready') is True and get(pixel,'master.skill.1.enabled') is True:
            add('master.skill.1.control','skill',dict(actor='master',skill=1,slot=None))
    if (bound_action is not None and get(pixel,'scene')=='skill_confirmation' and get(pixel,'skill.confirmation') is True and
            get(pixel,'skill.confirmation.enabled') is True):
        actor_id=get(pixel,'skill.confirmation.actor_atlas_id');master_id=get(pixel,'skill.confirmation.master_id')
        if actor_id is not None and master_id is not None:return controls
        actor=member(actor_id)
        skill=get(pixel,'skill.confirmation.skill');seen=set()
        for a in actions:
            if a.get('kind') not in ('skill','sl_skill') or type(skill)is not int or a.get('skill')!=skill:continue
            if (a['action_id']!=bound_action['source_action_id'] or
                    any(a.get(k)!=bound_action['semantic'].get(k) for k in ('actor_ref','skill'))):continue
            who=a.get('actor_ref');slot=party.get(who)
            if slot is None:slot=bound_action['semantic'].get('observed_front_slot')
            if who=='master':
                if get(pixel,'skill.confirmation.master_id')!=210:continue
                slot=None
            elif actor!=who or slot not in (1,2,3):continue
            binding=dict(actor=who,skill=skill,slot=slot);key=(who,skill,slot)
            if key in seen:continue
            seen.add(key);add('skill.confirmation.control','skill_confirm',binding)
    if bound_action is not None and get(pixel,'scene')=='special_option_selection' and get(pixel,'special_option.actor_atlas_id')==405900 and get(pixel,'special_option.skill')==3:
        for a in actions:
            if (a['action_id']==bound_action['source_action_id'] and a.get('actor_ref')==member(get(pixel,'special_option.actor_atlas_id')) and
                    a.get('skill')==3 and all(a.get(k)==bound_action['semantic'].get(k) for k in ('actor_ref','skill','editor_special_option')) and
                    a.get('editor_special_option')=='不付与即死' and get(pixel,'special_option.no_instant_death.label')=='不付与即死' and get(pixel,'special_option.no_instant_death.enabled') is True):
                add('special_option.no_instant_death.control','special_option',dict(actor=a['actor_ref'],skill=3,option='不付与即死'))
    if get(pixel,'scene')=='target_selection' and get(pixel,'target.window') is True and get(pixel,'target.complete') is True:
        identities=[member(get(pixel,f'target.{i}.atlas_id')) for i in (1,2,3)]
        if all(identities) and len(set(identities))==3:
            for i,who in enumerate(identities,1):
                if party.get(who)==i and get(pixel,f'target.{i}.enabled') is True:
                    add(f'target.{i}.control','target',dict(member=who,slot=i))
    if get(pixel,'scene')=='swap_selection' and get(pixel,'swap.window') is True and get(pixel,'swap.complete') is True:
        identities=[member(get(pixel,f'swap.{i}.atlas_id')) for i in range(1,7)]
        if all(identities) and len(set(identities))==6 and all(party.get(who)==i for i,who in enumerate(identities,1)):
            for i,who in enumerate(identities,1):
                if get(pixel,f'swap.{i}.enabled') is True:
                    add(f'swap.{i}.control','swap_out' if i<=3 else 'swap_in',dict(member=who,slot=i))
            chosen=get(pixel,'swap.selected_slots')
            if isinstance(chosen,list) and len(chosen)==2 and chosen[0] in (1,2,3) and chosen[1] in (4,5,6):
                add('swap.confirm.control','swap_confirm',dict(members=[identities[i-1] for i in chosen]))
    return controls


def ce_resource_audit(metadata,*,identity=9402100):
    """Inventory only, never downloads or converts Faces into EquipFaces."""
    from pathlib import Path
    from t1_pixel_evidence03 import sha
    accepted=[];rejected=[]
    expected=f'https://static.atlasacademy.io/JP/EquipFaces/f_{identity}0.png'
    for e in metadata:
        item=dict(e)
        if e.get('url')!=expected or e.get('size')!=[150,68]:item['reason']='display_or_wrong_asset_kind';rejected.append(item);continue
        if not e.get('local_path'):item['reason']='local_asset_path_missing';rejected.append(item);continue
        path=Path(e['local_path'])
        if not path.is_file() or sha(path)!=e.get('sha256'):item['reason']='missing_or_changed_local_asset';rejected.append(item);continue
        accepted.append(item)
    return dict(usable_local_candidates=accepted,rejected=rejected,required_url=expected,
        required_size=[150,68],downloaded=False,live_equipment=None,accepted=False)
