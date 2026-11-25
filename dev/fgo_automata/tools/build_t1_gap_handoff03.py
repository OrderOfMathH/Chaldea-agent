"""File-only delta handoff. Does not import a service, runtime or device module."""
from pathlib import Path
import argparse,ast,difflib,hashlib,json
ROOT=Path(__file__).resolve().parents[3];APP=ROOT/'dev/fgo_automata'
HOME=APP/'evidence/t1_gap03_20261105';OLD=APP/'evidence/t1_native_readers03_20261105/delivery-v2'
def load(p):return json.loads(p.read_text(encoding='utf8'))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def dump(p,v):p.write_text(json.dumps(v,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf8')

def main():
    cli=argparse.ArgumentParser();cli.add_argument('--run',required=True);cli.add_argument('--out',required=True);args=cli.parse_args()
    run=Path(args.run).resolve();out=Path(args.out).resolve()
    if run.parent!=HOME.resolve() or out.parent!=HOME.resolve() or out.exists():raise ValueError('new_isolated_delivery_required')
    result=load(run/'result.json');pins=load(run/'pins.json')
    if not result['test_success'] or result['changed'] or result['denied']:raise ValueError('successful_protected_run_required')
    for name,h in pins.items():
        if sha(ROOT/name)!=h:raise ValueError('tested_code_changed:'+name)
    manifest=load(APP/'recognition/current_t1_fields03/manifest.json')
    for e in manifest['dependencies']:
        if sha(ROOT/e['path'])!=e['sha256']:raise ValueError('resource_changed:'+e['path'])
    out.mkdir()
    coverage=load(OLD/'field-coverage.json');old_fields=coverage['fields']
    # Exact old keys retained; status changes never erase the prior delivery.
    spec={
      'A.master.id':('PixelEvidence03(pattern) + master_equipment','master_equipment','EventTests.test_master_detail_return_joint_and_changed_equipment'),
      'A.master.level':('read_number + master_equipment','master_equipment','PixelTests.test_complete_number_multi_digit_zero_comma'),
      'A.master.equipped':('positive equipment marker + master_equipment(detail,returned,operation)','master_equipment','EventTests.test_master_detail_return_joint_and_changed_equipment'),
      'B.wave_turn':('BattleMarker03 + read_number / calibrated_projection','producer','JoinTests.test_all_twelve_original_action_keys_and_W1T1_pixels'),
      'B.front_identity_slots':('existing current names + PixelEvidence03(pattern) / current identity join','producer','JoinTests.test_HP_NP_current_identity_and_unknown_rear'),
      'B.cards.color':('FastCardDetector + positive pattern calibration','producer','NativeTests.test_saved_team_master_surface_and_wrong_stage_unknowns'),
      'B.cards.owner':('original inspect join + calibrated_projection appearance alias','producer','JoinTests.test_cards_positive_state_and_conflicting_order_not_entity'),
      'B.cards.selectable':('calibrated_projection: complete + enabled + disabled=False + order=0','producer','JoinTests.test_cards_positive_state_and_conflicting_order_not_entity'),
      'B.cards.selected_state':('PixelEvidence03 pattern/order + calibrated_projection.selected_order','diagnostic_then_original_binder','JoinTests.test_cards_positive_state_and_conflicting_order_not_entity'),
      'C.skills.ready_enabled':('positive ready/enabled and current identity + calibrated_controls','producer','JoinTests.test_controls_require_positive_buttons_identity_and_current_position'),
      'C.skills.cooldown':('read_number / full CD pattern + calibrated_projection','producer','PixelTests.test_real_complete_CD_and_digit_alone_not_full_CD'),
      'C.target.window':('two page anchors + positive target.window + calibrated_controls','producer','PixelTests.test_real_historical_window_and_wrong_page'),
      'C.target.selected':('positive selected slot + actual portrait / skill_effect original receipt join','producer_and_temporal','JoinTests.test_target_identity_not_requested_plan_slot'),
      'C.skill.effect':('skill_effect(before,window,after,operation,action)','temporal','EventTests.test_skill_target_effect_normal_and_wrong_member_frame'),
      'C.master.menu':('PixelEvidence03 positive page/menu + master equipment joint proof','calibration_then_original_menu_binding','JoinTests.test_all_twelve_original_action_keys_and_W1T1_pixels'),
      'C.swap.window_1_6':('calibrated_controls complete battle six-slot grid','producer','JoinTests.test_swap_grid_controls_need_all_six_not_initial_formation'),
      'C.swap.continuity':('swap_effect original five leaves + observed six identities + epoch invalidation','temporal','EventTests.test_actual_battle_swap_not_initial_formation'),
      'D.hit_critical':('existing v4/text components + segment_card_windows + attack_window','temporal','EventTests.test_positive_card_windows_do_not_read_manual_ordinals_or_count_hits'),
      'D.attack_finished':('positive attack.complete + stable page / attack_window','temporal','EventTests.test_attack_original_leaves_entity_epoch_and_independent_boundaries'),
      'D.extra_finished':('separate Extra trace/end + stable page / attack_window','temporal','EventTests.test_attack_original_leaves_entity_epoch_and_independent_boundaries'),
      'D.boss_hp_break':('read_number / bar_fraction + original entity binding / boss_change','temporal','EventTests.test_Boss_complete_binding_and_no_popup_not_false'),
      'E.recovery_hp_np':('read_number + current member join / recovery_compare','producer_and_temporal','JoinTests.test_HP_NP_current_identity_and_unknown_rear'),
      'E.recovery_cards_skills_bars':('icon_strip + existing cards/CD + recovery_compare all required fields','temporal','EventTests.test_recovery_all_fields_keep_progress_external'),
    }
    for row in old_fields:
        key=row['field'];row['previous_delivery_v2']=dict(function=row['function'],code_state=row['code_state'],missing_code=row['missing_code'])
        row['code']=dict(state='existing_reused_not_rewritten',entry=row['function'])
        row['calibration']=dict(state='existing_development_native' if row.get('native_positive_replayed') else 'native_positive_negative_missing',accepted=False)
        row['independent_acceptance']=dict(state='not_accepted',samples=0)
        row['current_integration']='03 v3 source only; 01 fixed pin and stage/history join pending; no registry admission'
        if key in spec:
            entry,scope,test=spec[key];row['function']=entry;row['code_state']='callable_algorithm_with_explicit_abstention'
            row['missing_code']=False;row['code']=dict(state='implemented_candidate',entry=entry,integration_scope=scope)
            row['delta_test']=test
            row['remaining_integration_code']=('original verified history/operation to temporal helper and original fields; NOT an installed acceptance source'
                if scope not in ('producer',) else '01 pin/stage integration; original binder/entity ownership unchanged')
            row['native_positive_replayed']=False
            row['calibration']['state']='native_positive_negative_missing'
        row['production_source_registration']='not_eligible'
        row['current_observation']=None
    for row in old_fields:
        if row['field']=='A.support.craft_essence_id':
            row['code']['entry']+=' / ce_resource_audit'
            row['resource_gap']='Exact 9402100 EquipFaces 150x68 missing; Faces128x128/CharaGraph512x875 rejected; no download'
        if row['field']=='A.support.mlb':row['resource_gap']='native same-row MLB positive/negative; strict CE identity must also pass'
        if row['field']=='C.master.menu':
            row['remaining_integration_code']='original master menu/swap_skill control binding requires joint equipped proof; no new synthetic navigation role shipped'
        if row['field']=='D.hit_critical':
            row['remaining_integration_code']='existing v4/text boxes -> component evidence with fixed weights SHA; actor/cutin/start/end calibration; original binder/operation history, not manual labels'
        if row['field']=='E.recovery_cards_skills_bars':
            row['resource_gap']='full visible Buff grid and overflow/empty coverage; shared icons cannot establish precise Buff ID/stack; rear state stays unknown'
    assert len(old_fields)==38 and len({r['field'] for r in old_fields})==38
    coverage.update(version='t1-native-field-coverage03-3',supersedes=str(OLD.relative_to(ROOT)),source_pins=pins,
        test_result=str((run/'result.json').relative_to(ROOT)),new_native_calibrated_profiles=0,
        full_native_field_coverage_complete=False,code_calibration_acceptance_separate=True,
        temporal_helpers_are_not_installed_readers=True,independent_scenes_accepted=0)
    dump(out/'field-coverage.json',coverage);dump(out/'resource-pins.json',manifest)
    dump(out/'minimal-samples.json',[dict(field=r['field'],minimum=r['minimal_natural_frames'],
        precondition=r['acquisition_precondition'],gap=r.get('resource_gap'),independent_requirement='04 separate source/negative review; same-source templates not independent') for r in old_fields])
    # Patch is a REVIEW artifact, never applied here; stage/history is not fixed by pins.
    source=APP/'current_t1_publication01.py';base=source.read_text(encoding='utf8');tree=ast.parse(base)
    node=next(n for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='PINS' for t in n.targets))
    newer=base
    for k,h in ast.literal_eval(node.value).items():newer=newer.replace("'"+h+"'","'"+sha(APP/k)+"'")
    (out/'01-producer-pins.patch').write_text(''.join(difflib.unified_diff(base.splitlines(True),newer.splitlines(True),
        fromfile='a/dev/fgo_automata/current_t1_publication01.py',tofile='b/dev/fgo_automata/current_t1_publication01.py')),encoding='utf8')
    pins.update({str(source.relative_to(ROOT)):sha(source),str(Path(__file__).relative_to(ROOT)):sha(Path(__file__))})
    dump(out/'pins.json',dict(version='t1-native-readers03-20261105-2',producer='current-t1-fields03-3',
        sha256=pins,patch_base=dict(path=str(source.relative_to(ROOT)),sha256=sha(source)),installed=False,
        supersedes=str(OLD.relative_to(ROOT)),resource_count=len(manifest['dependencies'])))
    provenance=load(OLD/'sample-provenance.json');provenance['baseline_delivery']=str(OLD.relative_to(ROOT))
    provenance['new_calibration_assets']=load(APP/'recognition/t1_gap03/calibration.json')
    provenance['actual_delta_replay']=dict(run=str(run.relative_to(ROOT)),historic_positive='delta/historical-target-and-negative.json',
        historical_CD='delta/historical-full-CD-versus-digit.json',historical_HP_abstention='delta/historical-HP-abstention.json',
        native_support='previous/saved-support.json',native_team='previous/saved-team-master.json',
        independent=0,synthetic_cases='delta/synthetic-*.json',model_inference_performed=False)
    for sample in provenance['samples']:
        name='saved-support.json' if sample['id']=='B1' else 'saved-team-master.json'
        sample['roi_and_algorithm_labels']=str((run/'previous'/name).relative_to(ROOT))
    provenance['historical_frames']=[]
    for n,pts in ((5340,8010000),(5640,8460000)):
        path=APP/f'evidence/alice_case03_20261029/details-01/skills/full-f{n:06d}.png'
        provenance['historical_frames'].append(dict(path=str(path.relative_to(ROOT)),sha256=sha(path),frame_index=n,
            pts=pts,time_base='1/90000',size=[2880,2160],family='alice-max-player-example-20261029-edited-reference',
            split='development',original_time_is_not_device_clock=True))
    dump(out/'sample-provenance.json',provenance)
    # Compare original task/plans plus all observed base sources. Other module
    # edits, if any, are reported instead of reverted or silently rebaselined.
    baseline=load(HOME/'baseline.json');changes=[];protected_changes=[]
    for rel,old in baseline.items():
        p=ROOT/rel;new=dict(sha256=sha(p),mtime_ns=p.stat().st_mtime_ns) if p.is_file() else None
        if old!=new:
            changes.append(dict(path=rel,before=old,after=new))
            if '/runs/tasks/' in rel.replace('\\','/') or '/plans/alice-max-t1' in rel.replace('\\','/'):protected_changes.append(rel)
    dump(out/'baseline-delta.json',dict(changes=changes,real_task_and_frozen_plan_changes=protected_changes,
        runtime_test_protection=load(run/'result.json'),archive_materials_written=False))
    if protected_changes:raise ValueError('protected_original_changed')
    signatures={}
    for name in ('current_t1_fields03.py','current_t1_adapter03.py','current_t1_native03.py','t1_pixel_evidence03.py','t1_event_evidence03.py'):
        t=ast.parse((APP/name).read_text(encoding='utf8'));rows=[]
        for n in ast.walk(t):
            if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)):rows.append(dict(function=n.name,arguments=ast.unparse(n.args),line=n.lineno))
        signatures[name]=rows
    dump(out/'function-signatures.json',signatures)
    dump(out/'status.json',dict(code='callable_candidate_partial_integration',calibration='existing_Support_Team_plus_historical_and_synthetic_development',
        independent_acceptance='not_accepted',full_B4=False,device='paused',next=['01 integrate fixed pin/stage/history','04 independent field acceptance','08/09 bounded sampling only after separate authorization'],
        test_result=result))
    print(json.dumps(dict(fields=len(old_fields),resources=len(manifest['dependencies']),out=str(out),protected_changes=protected_changes),ensure_ascii=False))
if __name__=='__main__':main()
