"""01 scheduling adapter derived from frozen 03 native projection v2.

Only the pure reader scheduling changes. All device/source/trial/generation
checks and the original navigation/control projection remain. No controller.
Frozen original: 166cc94c3f0891de262c1e67b7af76637f081c1e8313fdad983c58cd0feacfca.
"""
from copy import deepcopy
from contextlib import nullcontext
from pathlib import Path
from support_navigation03_v3 import sha,digest
from support_fields03_v4 import SupportFields03
from team_native_projection03_v1 import native_source_evidence
APP=Path(__file__).resolve().parent
VERSION='support-native-overlap01-1'
SOURCE_PIN='591169a29fa29ec17446b2e1c14c0d23f3567f8009656194b4de88b623bb21e9'


def source_fields(frame):
    return {k:deepcopy(frame[k]) for k in ('frame_id','original_path','sha256','source','capture_encoding',
        'png_hash_domain','capture_provenance','resolution','binding','capture_started','capture_completed')}


def verify_unpublished_source(session,frame):
    """Same frozen verifier, earlier scheduling only; never a current frame."""
    if sha(APP/'team_native_projection03_v1.py')!=SOURCE_PIN:raise ValueError('frozen_native_source_verifier_changed')
    return dict(verifier_sha256=SOURCE_PIN,source_fields_sha256=digest(source_fields(frame)),
        evidence=native_source_evidence(session,frame),accepted=False,requires_final_file_seal=True)


def verified_source_after_publication(runtime,frame,png):
    candidate=(frame.get('local_pixel_analysis') or {}).get('source_proof')
    if candidate is None:return native_source_evidence(runtime.session,frame,png)
    if (candidate.get('verifier_sha256')!=SOURCE_PIN or candidate.get('accepted') is not False or
        candidate.get('requires_final_file_seal') is not True or
        candidate.get('source_fields_sha256')!=digest(source_fields(frame))):
        raise ValueError('capture_source_proof_changed')
    # The capture seals both exact originals AFTER the byte verifier and full
    # binding guard. A missing seal must not silently trust a cached file hash.
    if runtime.session.sealed_png(frame)!=png:raise ValueError('capture_source_final_seal_required')
    leaf=runtime.session._native_capture;p=frame['capture_provenance']
    expected=(Path(runtime.session.adapter.install)/'nx_device/12.0/shell/sdk/external_renderer_ipc.dll').resolve()
    if (leaf is None or leaf.closed or runtime.session.capture_encoding!=frame['capture_encoding'] or Path(p['dll']).resolve()!=expected or
        leaf.metadata.get('dll')!=str(expected) or leaf.metadata.get('dll_sha256')!=p['dll_sha256'] or
        sha(expected)!=p['dll_sha256']):raise ValueError('native_owned_SDK_origin_changed')
    proof=candidate['evidence']
    if (proof.get('capture_provenance')!=p or proof.get('original_sha256')!=frame['sha256'] or
        proof.get('source')!=frame['source'] or proof.get('capture_encoding')!=frame['capture_encoding'] or
        proof.get('png_hash_domain')!=frame['png_hash_domain'] or proof.get('byte_conversion_verified') is not True or
        proof.get('visual_semantics_verified') is not False):raise ValueError('capture_source_evidence_changed')
    return deepcopy(proof)

def project_native_support(runtime,frame,reader,*,expected_code_sha256,expected_assets_sha256):
    """Fixed field reader under the original trial. No caller visual fields.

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
        if type(reader) is not SupportFields03:raise ValueError('fixed_support_pixel_reader_required')
        if sha(APP/'support_fields03_v4.py')!='55f96e45235c2b5fa2263e24eaf1afc3cfa945c1e30ba40997155888572c3bc9':raise ValueError('fixed_support_fields_reader_changed')
        if sha(APP/'support_navigation03_v3.py')!='860954baba831b383be2530180a063d35dff722116308a88a8b16876eb9ff595':raise ValueError('frozen_support_pixel_reader_changed')
        if sha(APP/'team_native_projection03_v1.py')!=SOURCE_PIN:raise ValueError('frozen_native_source_verifier_changed')
        span=getattr(runtime,'cost_span',lambda name:nullcontext())
        with span('native_source_validation'):
            source=verified_source_after_publication(runtime,frame,png)
        if expected_assets_sha256!=reader.assets_sha256:raise ValueError('navigation_asset_pin_mismatch')
        policy=effective(runtime)
        declaration=state.get('player_entry_declaration',{}).get('declaration',{})
        if declaration.get('entry_mode')!='player_selected_initial':raise ValueError('player_selected_entry_declaration_required')
        generation=vision_generation(runtime)
        if 'local_pixel_analysis' in frame:
            from owned_task_loop import load_native_support
            from home_navigation01 import captured_pixels
            _,fixed,pins=load_native_support()
            if reader is not fixed:raise ValueError('support_overlap_fixed_reader_required')
            bundle,_=captured_pixels(frame,pins,'support_list')
            if (bundle.get('list_generation')!=generation or bundle.get('policy_sha256')!=policy['sha256'] or
                bundle.get('plan_sha256')!=state['plan_sha256']):raise ValueError('support_overlap_context_changed')
            report=deepcopy(bundle['report'])
        else:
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
                    evidence_id=r['selection_evidence_id'],enabled=True,rect=rect(r['selection_rect'])))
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
            policy_scope='original_effective_policy_no_candidate_selectability_grant')
        from support_policy import match_support
        matched=any(r['selectable'] is True and match_support(policy,r)['status']=='match' for r in rows)
        value['support_search']=dict(status='bounded_navigation_proposal' if generation and not matched else 'not_needed_or_no_generation',
            proposed_role=('support_scroll' if value['support_scroll_available'] else 'refresh_support') if generation and not matched else None,
            reliable_target_absence=None,requires_original_trial_budget=True,
            reason='no_confirmed_target_in_current_supported_rows_not_complete_list_absence',
            refresh_enabled_pixel_candidate=True,refresh_confirmation='requires_current_modal_observation',
            refresh_complete=None,scroll=deepcopy(report['navigation03']['scroll']))
        runtime.validate_frame(frame);check(runtime);value['source_evidence']=source;runtime._pin_native(value)
        return value
