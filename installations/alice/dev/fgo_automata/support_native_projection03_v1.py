"""Exact native SDK support projection. Frozen pixels/generations/policy unchanged."""
from copy import deepcopy
from pathlib import Path
from support_navigation03_v2 import SupportNavigation03,sha,digest
from team_native_projection03_v1 import native_source_evidence
APP=Path(__file__).resolve().parent
VERSION='support-native-projection03-1'

def project_native_support(runtime,frame,reader,*,expected_code_sha256,expected_assets_sha256):
    """Only servant-only supervised trial. Does not accept caller visual fields.

    Pinning is a bounded 01 navigation observation, not global model acceptance.
    Caller must pin both hashes in its runtime integration, not derive them from
    an untrusted packet. No archived frame or diagnostic generation is accepted.
    """
    from execution_entry import vision_generation
    from execution_trial import check
    from support_debug_scope import effective
    from native_observation import binding_from_state
    with runtime.session.mutex:
        png=runtime.validate_frame(frame);state=runtime._check();check(runtime)
        if runtime.mode!='production':
            raise ValueError('current_real_owned_navigation_required')
        if expected_code_sha256!=sha(__file__):raise ValueError('navigation_code_pin_mismatch')
        if type(reader) is not SupportNavigation03:raise ValueError('fixed_support_pixel_reader_required')
        if sha(APP/'support_navigation03_v2.py')!='abe5bcd623df2ce54c2fa5df3011f61c7880249d62a50b5f8b3d0ac7bfd030b7':raise ValueError('frozen_support_pixel_reader_changed')
        if sha(APP/'team_native_projection03_v1.py')!='7a37c9f667c62160e15ad401d5d2bde9e425d32abc814a529beedd6951258214':raise ValueError('frozen_native_source_verifier_changed')
        source=native_source_evidence(runtime.session,frame,png)
        if expected_assets_sha256!=reader.assets_sha256:raise ValueError('navigation_asset_pin_mismatch')
        if not state.get('temporary_support_policy'):raise ValueError('explicit_temporary_support_declaration_required')
        policy=effective(runtime)
        if any(v['mode']!='any' for k,v in policy['conditions'].items() if k!='servant_id') or policy['conditions']['servant_id']!={'mode':'eq','value':205400}:
            raise ValueError('only_servant_205400_trial_supported')
        declaration=state.get('player_entry_declaration',{}).get('declaration',{})
        if declaration.get('entry_mode')!='player_selected_initial':raise ValueError('player_selected_entry_declaration_required')
        generation=vision_generation(runtime)
        report=reader.analyze(frame['original_path'],state['handoff']['plan'],list_generation=generation,support_snapshot=policy)
        if report['frame_sha256']!=frame['sha256']:raise ValueError('navigation_original_frame_hash_mismatch')
        report['source_representation']={k:deepcopy(frame.get(k)) for k in ('source','png_hash_domain','capture_encoding','capture_provenance')}
        runtime.validate_frame(frame)
        if generation!=vision_generation(runtime):raise ValueError('entry_generation_changed')
        if report['scene']!='support_list' or not report['navigation03']['refresh']['present']:raise ValueError('support_navigation_page_or_overlay_unknown')
        # Frozen route alias follows execution_entry.navigation_frame. It is
        # a player-selected route declaration, never OCR quest-name truth.
        quest=state['handoff']['plan']['quest_reentry']['quest_identity'];fid=frame['frame_id'];scale=frame['resolution'][0]/1280
        def rect(box):
            x,y,w,h=box
            return [round(x*scale),round(y*scale),round((x+w)*scale),round((y+h)*scale)]
        rows=deepcopy(report['support_rows']);controls=[]
        for r in rows:
            if r['selectable'] is True:
                controls.append(dict(role='select_support',binding=dict(quest_identity=quest,list_generation=generation,
                    row_id=r['row_id'],candidate_id=r['candidate_id']),frame_id=fid,
                    evidence_id=r['field_evidence_ids']['servant_id'],enabled=True,rect=rect(r['selection_rect'])))
        if generation:
            controls.append(dict(role='refresh_support',binding=dict(quest_identity=quest,list_generation=generation),
                frame_id=fid,evidence_id=digest(report['navigation03']['refresh']),enabled=True,rect=rect(report['navigation03']['refresh']['box'])))
            gesture=report['navigation03']['scroll']['gesture']
            if gesture:
                controls.append(dict(role='support_scroll',binding=dict(quest_identity=quest,list_generation=generation),
                    frame_id=fid,evidence_id=digest(report['navigation03']['scroll']),enabled=True,
                    rect=rect([980,580,40,40]),gesture=dict(start=[round(v*scale) for v in gesture['start']],
                        end=[round(v*scale) for v in gesture['end']],duration_ms=gesture['duration_ms'])))
        clock={k:frame['capture_started'][k] for k in ('host_id','boot_id','domain_id','source','unit')}
        clock.update(captured_ms=frame['capture_started']['now_ms'],published_ms=frame['consumer_readable']['now_ms'])
        value=dict(schema_version='automata-native-observation-2',frame_id=fid,owned_frame=deepcopy(frame),
            binding=binding_from_state(state),clock=clock,scene='support_list',region='JP',resolution=deepcopy(frame['resolution']),
            quest_identity=quest,quest_identity_visually_verified=False,list_generation=generation,
            quest_identity_source=dict(kind='player_selected_initial_entry',visual_verified=False,
                declaration_sha256=state['player_entry_declaration'].get('sha256')),
            support_rows=rows if generation else [],controls=controls,
            support_scroll_available=bool(generation and report['navigation03']['scroll']['gesture']),
            field_evidence=dict(scene=fid,support_rows=fid),source='supervised_navigation03',
            production_accepted=False,algorithm_report=report)
        value['support_route']=dict(
            status='list_candidates' if generation else 'page_candidate_only',
            reason='entry_list_generation_bound' if generation else 'entry_list_generation_missing',
            list_generation=generation,full_borrow_evidence=False,
            policy_scope='explicit_servant_only_trial_not_original_strict_plan')
        value['support_search']=dict(status='bounded_navigation_proposal' if generation and not any(r['selectable'] is True for r in rows) else 'not_needed_or_no_generation',
            proposed_role=('support_scroll' if value['support_scroll_available'] else 'refresh_support') if generation and not any(r['selectable'] is True for r in rows) else None,
            reliable_target_absence=None,requires_original_trial_budget=True,
            reason='no_confirmed_target_in_current_supported_rows_not_complete_list_absence',
            refresh_enabled_pixel_candidate=True,refresh_confirmation='unsupported_no_current_frame',
            refresh_complete=None,scroll=deepcopy(report['navigation03']['scroll']))
        runtime.validate_frame(frame);check(runtime);value['source_evidence']=source;runtime._pin_native(value)
        return value
