"""Additive offline preparation artifacts; expected case videos stay missing."""
from copy import deepcopy
from pathlib import Path

from evidence04 import APP, ROOT, VERSION, EVENTS, empty_package, new_directory, read, ref, save, check_package, recovery_report


def context():
    return dict(attempt_id='SYNTHETIC-attempt1',collector_generation='SYNTHETIC-collector1',
        identity_generation=1,formation_generation=1,wave=1,appearance_id='SYNTHETIC-initial')


def label(lid,scenario,op,truth,event='synthetic-skill',**extra):
    row=dict(label_id=lid,scenario=scenario,predicate=op,truth=truth,
        result='unknown' if truth is None else 'pass' if truth else 'fail',observable=True,
        basis='SYNTHETIC authored truth for validator testing only',proof_kind='positive_presence',
        fact_origin='visible_observation',frame_ids=['synthetic:0'],event_id=event,
        target_entity_id='SYNTHETIC-entity1',context=context(),coverage='complete',settled=True,
        second_review_status='pending',attributed_cause=None)
    row.update(extra);return row


def contract_templates():
    binding=dict(plan_sha256=None,plan_id=None,revision=None,checkpoint_id=None,turn_id=None,
        wave=None,battle_turn=None,phase=None,event_kind=None,event_id=None,event_ms=None,
        operation_id=None,action_ref=None,attack_id=None,break_id=None,enemy_action_id=None,
        attempt_id=None,collector_generation=None,identity_generation=None)
    sampling=dict(captured_ms=None,published_ms=None,frame_id=None,frame_sha256=None,roi=None,
        coverage=None,settled=None,stable_frames=None,algorithm_revision=None,evidence_id=None)
    base=dict(binding=binding,target=dict(side=None,role_ref=None,entity_id=None),
        clock=dict(host_id=None,boot_id=None,domain=None,unit='ms'),sampling=sampling,facts=[])
    result=[]
    for number in (1,2):
        payload=deepcopy(base);payload['schema_version']='automata-status-evidence-'+str(number)
        if number==2:payload.update(party_complete=None,formation_generation=None,party_entities=[])
        result.append(dict(schema_name='status-evidence-'+str(number),payload=payload))
    payload=deepcopy(base);payload.pop('facts')
    payload.update(schema_version='automata-target-evidence-1',enemies=[],roster_complete=None,
        focus_entity_id=None,dialog_entity_id=None)
    payload['binding'].update(selection_id=None,appearance_id=None)
    result.append(dict(schema_name='target-evidence-1',payload=payload))
    return result


def synthetic_package(directory):
    from PIL import Image
    directory=Path(directory)
    image=directory/'SYNTHETIC-format-fixture.png';Image.new('RGB',(64,48),(17,29,43)).save(image)
    file=ref(image);package=empty_package();package['evidence_scope']='synthetic_fixture'
    package['sources']=[dict(source_id='synthetic-source',availability='available',file=file,
        role='synthetic_test',region=None,version=None,battle_family='SYNTHETIC-family',split='regression',
        sl_series_id='SYNTHETIC-SL-series',attempt_id='SYNTHETIC-attempt1',used_for_calibration=True,
        parent_sha256=[],coordinate_calibration=False)]
    package['frames']=[dict(frame_id='synthetic:0',source_id='synthetic-source',frame_index=0,
        pts=0,time_base=[1,1000],image=file,width=64,height=48,observation_kind='synthetic_fixture',
        rois=[dict(roi_id='synthetic-topbar',role='top_target_bar',rect_xywh=[0,0,64,10],
                   device_coordinate_calibration=False)])]
    package['events']=[dict(event_id='synthetic-'+name,kind=kind,phase=EVENTS[kind],
        frame_ids=['synthetic:0'],boundary_status='synthetic',context=context(),
        operation_id='SYNTHETIC-operation',action_ref=None,enemy_action_id=None,attack_id=None,break_id=None)
        for name,kind in [('skill','after_skill_effect'),('attack','after_player_attack'),
            ('break','after_break_trigger'),('enemy','after_enemy_action'),('next','next_player_turn')]]
    package['identities']=[dict(observation_id='synthetic-identity',frame_id='synthetic:0',context=context(),
        roster_complete=True,settled=True,observed_enemy_count=2,
        enemies=[dict(logical_enemy_ref='SYNTHETIC-foe-'+str(i),entity_id='SYNTHETIC-enemy-'+str(i),
            display_name='same displayed name',selectable=True,
            top_bar=dict(row=1,column=i,display_index=i,roi_id='synthetic-topbar'),
            model_position=dict(roi_id=None,occluded=True),appearance_id='SYNTHETIC-initial',wave=1)
            for i in (1,2)],
        focus_entity_id='SYNTHETIC-enemy-2',dialog_entity_id=None,
        party_complete=True,actual_frontline=[dict(member_ref='SYNTHETIC-reserve',entity_id='SYNTHETIC-reserve-entity',slot=1)],
        predicted_frontline=None)]
    baseline=dict(context=context(),target_entity_id='SYNTHETIC-entity1',before_event_confirmed=True,
        coverage='complete',frame_ids=['synthetic:0'],state_instance_ids=['SYNTHETIC-buff1'])
    package['labels']=[
        label('A-retained','A','retained',True,baseline=baseline,state_instances_reviewed=True,
              state=dict(provider=None,region=None,definition_id=None,instance_ids=['SYNTHETIC-buff1'],icon_candidates=[])),
        label('A-disappearance-unresolved','A','retained',None,observable=False,proof_kind='hidden',
              transition_candidates=['natural_expiry','consumption','dispel','stack_change','shared_icon','hidden']),
        label('B-added','B','not_added',False,event='synthetic-break',baseline=baseline,
              state_instances_reviewed=True,proof_kind='state_instance',before_instances=[],after_instances=['SYNTHETIC-resistance-new']),
        label('B-increased','B','not_increased',False,event='synthetic-break',baseline=baseline,
              metric='stacks',before_value=1,after_value=2,proof_kind='numeric_value'),
        label('B-not-detected','B','absent',None,event='synthetic-break',proof_kind='not_detected',coverage='partial'),
        label('B-reliable-absence','B','absent',True,event='synthetic-break',proof_kind='complete_search'),
        label('C-effect1','C','effect_succeeded',True,effect_ref='SYNTHETIC-effect1',operation_id='SYNTHETIC-operation',proof_kind='explicit_effect_success'),
        label('C-effect2','C','effect_succeeded',False,effect_ref='SYNTHETIC-effect2',operation_id='SYNTHETIC-operation',proof_kind='explicit_effect_failure'),
        label('C-no-MISS','C','effect_succeeded',None,proof_kind='no_miss'),
        label('D-retired','D','member_retired',True,event='synthetic-enemy',
              party_fact=dict(before_life='alive',life='dead',retirement='confirmed',zone='retired'),required_cause_mode='any_confirmed'),
        label('D-entry','D','member_entered_front',True,event='synthetic-enemy',required_entry_kind='reserve_replacement',slot_policy='any',required_slot=None,
              party_fact=dict(before_zone='back',zone='front',entry_confirmed=True,entry_kind='reserve_replacement',entry_event_id='synthetic-enemy')),
        label('D-hp0','D','member_retired',None,event='synthetic-enemy',proof_kind='hp_zero_only',
              party_fact=dict(hp=0,life='unknown',retirement='unknown',zone='unknown'),alternatives=['guts','swap','retreat','hidden']),
        label('critical-gold-zero','critical','actual_critical',True,event='synthetic-attack',proof_kind='critical_popup',damage_value=0,card_event_id='SYNTHETIC-card1',ordinal=1),
        label('critical-blue-zero','critical','actual_critical',False,event='synthetic-attack',proof_kind='observed_ordinary_damage',damage_value=0,card_event_id='SYNTHETIC-card2',ordinal=2),
        label('break-unobserved','break','break_confirmed',None,event='synthetic-break',proof_kind='not_detected'),
    ]
    package['user_statements']=[dict(statement_id='SYNTHETIC-user-note',text='Format example only; user mechanism claims stay separate',source='synthetic')]
    package['contract_packages']=contract_templates()
    return package


def window_example():
    return dict(trial_id='SYNTHETIC-window',evidence_scope='synthetic_fixture',
        recovery_domain='after_enemy_action',event_id='synthetic-enemy',reliable_failure=True,
        failure_label_id='D-wrong-reserve-example',window_validation='pending',
        clocks=[dict(clock_id='SYNTHETIC-video',kind='video_pts',source_sha256='a'*64,time_base=[1,1000]),
            dict(clock_id='SYNTHETIC-host',kind='host_monotonic',unit='ms',host_id='synthetic-host',boot_id='synthetic-boot',domain_id='synthetic-domain')],
        points={name:dict(clock_id=clock,value=value,evidence_ref='SYNTHETIC evidence, not actual game timing') for name,clock,value in [
            ('event','SYNTHETIC-video',1000),('earliest_reliable_failure','SYNTHETIC-video',1120),
            ('capture_started','SYNTHETIC-host',5000),('capture_completed','SYNTHETIC-host',5030),
            ('published','SYNTHETIC-host',5040),('decision','SYNTHETIC-host',5050),
            ('close_requested','SYNTHETIC-host',5060),('close_returned','SYNTHETIC-host',5090),
            ('process_last_present','SYNTHETIC-host',5070),('process_first_absent','SYNTHETIC-host',5110),
            ('persisted','SYNTHETIC-host',5120),('latest_recoverable_boundary','SYNTHETIC-video',1200),
            ('recovery_started','SYNTHETIC-host',9000),('recovery_completed','SYNTHETIC-host',10000)]},
        process_absence=dict(query_succeeded=True,process_exists=False,package='SYNTHETIC-package',device_boot_id='synthetic-device-boot',log_ref=None),
        recovered=dict(checkpoint_id=None,attempt_id=None,identity_generation=None,formation_generation=None,
            actual_party=None,predicted_party=None,actual_states=None,already_effective_action_refs=None,
            pending_action_refs=None,replay_action_refs=None,progress_source=None),
        budget=dict(mode='pending',limit=None,same_result_limit=None,perturbation=None))


def matrix():
    rows=[]
    for count in range(1,7):
        rows.append(dict(case_id='enemy-count-'+str(count),current_enemy_count=count,
            layout='single row candidate' if count<=3 else 'two rows candidate; actual order must be observed',
            checks=['topbar_vs_model_position','logical_vs_runtime_identity','actual_count_coverage','focus_selection',
                'same_name_separate_entities','unknown_or_occluded'],
            unique_no_extra_target_click=count==1,sampled=False,independent_battles=0))
    for name in ['same_name_same_icon','model_overlap_and_back_row','reinforcement_batch','wave_change',
                 'SL_attempt_generation_reset','targetA_skill1_targetB_skill2_attackA','all_target_skill_no_focus_rewrite',
                 'break_target_differs_from_attack','single_enemy_unresolved_identity','hp0_with_guts','swap_not_retired',
                 'retreat_not_death','reserve_not_entered_yet','actual_vs_predicted_party','specified_enemy_NP_cause',
                 'natural_expiry_vs_consumption_vs_dispel','stack_or_value_change','shared_icon_hidden_state',
                 'not_detected_vs_complete_absence','skill_partial_effect_failure','ordinary_critical_zero',
                 'break_popup_missing_and_extra_incomplete','no_failure_sample_or_no_SL_footage']:
        rows.append(dict(case_id=name,sampled=False,independent_battles=0,truth='unknown'))
    return dict(schema_version='sampling04-coverage-matrix-1',rows=rows,actual_new_video_samples=0,independent_test_battles=0)


def initialize(output):
    out=new_directory(output)
    inventory=[]
    for sid,cases,priority in [('FSR',['B','target','break'],1),('max-Kama',['A','D'],2),('great-Bodhisattva-MISS',['C'],3)]:
        inventory.append(dict(source_id=sid,case_ids=cases,upload_order=priority,availability='missing',file=None,
            role='expected_video',battle_family=None,split='unassigned',sl_series_id=None,attempt_id=None,
            user_statements=[],visible_facts=[],region=None,game_version=None,complete_video_read=False,
            requested_span='before relevant event through resolution and any available SL/recovery; exact timestamps pending'))
    references=[]
    base=APP/'evidence/coordinator_resume05_20261027'
    for old in read(base/'reference-images.json'):
        item=ref(base/old['file'])
        if item['sha256']!=old['sha256'].lower():raise ValueError('layout_reference_hash_changed')
        references.append(dict(file=item,role='layout_reference',live_device_frame=False,coordinate_calibration=False))
    previous=APP/'evidence/sampling04_20261024/handoff-final'
    old_lineage=read(previous/'lineage.json')
    save(out/'inventory.json',dict(schema_version='sampling04-source-inventory-1',expected_videos=inventory,
        layout_references=references,retained_historical_package=ref(previous/'manifest.json'),
        retained_training_lineage=ref(previous/'lineage.json'),
        historical_scope='32 old damage frames / two known families / 5 partial labels; no A-D complete footage',
        no_device_connection=True,game_actions=0))
    package=empty_package();package['sources']=inventory
    package['family_aliases']=old_lineage['aliases'];package['training_families']=sorted(set(old_lineage['aliases'].values()))
    package['contract_packages']=contract_templates()
    save(out/'annotation-template.json',package)
    synthetic=synthetic_package(out);save(out/'SYNTHETIC-examples.json',synthetic)
    save(out/'SYNTHETIC-window.json',window_example())
    save(out/'SYNTHETIC-window-report.json',recovery_report(window_example()))
    save(out/'coverage-matrix.json',matrix())
    checks=dict(template=check_package(package),synthetic=check_package(synthetic))
    save(out/'initial-checks.json',checks)
    save(out/'contracts-read.json',dict(files=[ref(ROOT/'docs/STATUS_RULES_CONTRACT_2026-10-27.md'),
        ref(ROOT/'docs/ENEMY_TARGET_RETIREMENT_CONTRACT_2026-10-27.md'),
        ref(APP/'schemas/status-evidence-1.schema.json'),ref(APP/'schemas/status-evidence-2.schema.json'),ref(APP/'schemas/target-evidence-1.schema.json')]))
    save(out/'manifest.json',dict(schema_version='sampling04-preparation-1',files=[ref(p) for p in sorted(out.iterdir()) if p.is_file()],
        expected_videos_received=0,new_frames_captured=0,game_actions=0,independent_test_battles=0,
        production_modules_modified=False,output=str(out)))
    if not checks['template']['valid'] or not checks['synthetic']['valid']:raise ValueError('generated_format_or_contract_validation_failed; inspect initial-checks.json')
    return dict(output=str(out),valid=True,game_actions=0)


def demonstrate(output):
    """Retained VFR pipeline smoke test; every media byte is synthetic."""
    import av
    from fractions import Fraction
    from PIL import Image
    from evidence04 import index_video,extract,attach_extraction
    out=new_directory(output);path=out/'SYNTHETIC-variable-pts.mkv'
    with av.open(str(path),'w') as container:
        stream=container.add_stream('ffv1',rate=25);stream.width=64;stream.height=48;stream.pix_fmt='yuv420p'
        stream.codec_context.time_base=Fraction(1,1000)
        for n,pts in enumerate([0,40,160,360]):
            frame=av.VideoFrame.from_image(Image.new('RGB',(64,48),(n*30,20,70)))
            frame.pts=pts;frame.time_base=Fraction(1,1000)
            for packet in stream.encode(frame):container.mux(packet)
        for packet in stream.encode():container.mux(packet)
    indexed=index_video(path,out/'index')
    extracted=extract(out/'index/index.json',out/'frames',pts_start='4/100',pts_end='16/100',roi=[1,2,16,12])
    package=empty_package();package['evidence_scope']='synthetic_fixture'
    package['sources']=[dict(source_id='SYNTHETIC-video',availability='missing',file=None,battle_family=None,
        split='unassigned',sl_series_id=None,is_synthetic=True)]
    package=attach_extraction(package,out/'frames/frames.json','SYNTHETIC-video')
    save(out/'SYNTHETIC-attached-annotation.json',package)
    result=check_package(package);save(out/'check.json',result)
    summary=dict(valid=result['valid'],output=str(out),decoded_frames=indexed['frame_count'],
        retained_frame_indices=[f['frame_index'] for f in extracted['frames']],
        raw_pts_seconds=[f['pts_seconds'] for f in indexed['frames']],
        device_connection=False,new_game_frames=0,game_actions=0,scope='synthetic_file_pipeline_only')
    save(out/'result.json',summary);return summary
