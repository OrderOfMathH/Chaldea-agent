"""Build review-only pins/coverage and a base-SHA 01 pin patch. No imports of runtime."""
from pathlib import Path
import argparse,json,hashlib,difflib
ROOT=Path(__file__).resolve().parents[3];APP=ROOT/'dev/fgo_automata'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def load(p):return json.loads(p.read_text(encoding='utf8'))
def dump(p,v):p.write_text(json.dumps(v,ensure_ascii=False,indent=2),encoding='utf8')
def main():
    cli=argparse.ArgumentParser();cli.add_argument('--out',required=True);cli.add_argument('--run',required=True);args=cli.parse_args()
    out=Path(args.out).resolve();home=(APP/'evidence/t1_native_readers03_20261105').resolve();run=Path(args.run).resolve()
    if out.parent!=home or out.exists() or run.parent!=home:raise ValueError('new_review_output_and_saved_run_required')
    out.mkdir();result=load(run/'result.json')
    if not result.get('test_success') or result['changed'] or result['denied']:raise ValueError('successful_protected_run_required')
    pins=load(run/'pins.json')
    if any(sha(ROOT/p)!=h for p,h in pins.items()):raise ValueError('tested_source_changed')
    # tuple: field, original function, original consumer, material, implementation,
    # native positive, next naturally reached sample (never a new input permission).
    specs=[
      ('A.support.servant_id','SupportNavigation03.analyze + support_projection','execution_entry / support_policy.match_support','B1','implemented',True,'Support完整同行1帧；已有B1历史正例，独立接受需04另列材料'),
      ('A.support.np_level','SupportVision.np_level + support_projection','execution_entry / support_policy.match_support','B1','implemented',True,'NP1负要求例与NP5正例已有；独立来源Support1帧'),
      ('A.support.skill1','SupportVision.analyze + support_projection','execution_entry / support_policy.match_support','B1','implemented',True,'明确主技能而非追加页1帧'),
      ('A.support.skill2','SupportVision.analyze + support_projection','execution_entry / support_policy.match_support','B1','implemented',True,'同上，不跨截图拼技能'),
      ('A.support.skill3','SupportVision.analyze + support_projection','execution_entry / support_policy.match_support','B1','implemented',True,'同上'),
      ('A.support.craft_essence_id','SupportVision.ce + support_projection','execution_entry / support_policy.match_support','catalog','missing_correct_EquipFaces_9402100_reference',False,'CE完整缩略图及可证身份的自然详情/名称1对；Faces/CharaGraph不是已标定横幅'),
      ('A.support.mlb','SupportVision.mlb + support_projection','execution_entry / support_policy.match_support','B1','candidate_reader_no_native_positive',False,'同一助战行清晰满破标记1帧+未满破负例1帧'),
      ('A.team.support_continuity','TeamNavigation03.selection_continuity / join_original_continuity','execution_entry reviewed selection effect','Team','implemented_original_receipt_link',True,'Support选择前与Team后各1原帧+唯一SUPPORT/原entry intent-return；不能复用当前人工回页证明'),
      ('A.team.six_slots','TeamNavigation03.analyze / observed_members','native_observation.project_native','Team','implemented',True,'独立Team完整六槽1帧；历史六槽本轮重放通过'),
      ('A.master.id','TeamMasterSurface03.analyze','mystic_code / execution_native.binding_for','MC','anonymous_art_only_missing_detail_reader',False,'完整御主装备名称/210可辨详情1帧'),
      ('A.master.level','CurrentT1Fields03.analyze(master_detail)','mystic_code / original preflight','MC','missing_detail_digit_reader',False,'同详情Lv10清晰1帧+其他等级负例'),
      ('A.master.equipped','TeamMasterSurface03.compare','original equipment return operation','MC','missing_equipped_and_return_semantics',False,'已装备标志详情及返回Team各1帧+原操作回执；仅图鉴不足'),
      ('B.wave_turn','BattleMarker03.analyze / IndependentSkillReader','battle_context / native_observation.project_native','legacy','candidate_no_native_battle_calibration',False,'W1T1完整HUD1帧+不同回合负例；先01有效observe-only范围'),
      ('B.front_identity_slots','observed_front_members / original_team_continuity','party_slots / native_observation.project_native','legacy','partial_names_Elisabeth_reference_missing',False,'换人前/后原生前排各1；伊丽莎白名/脸完整'),
      ('B.cards.color','FastCardDetector.predict','cards / execution_pages.current_cards','legacy','implemented_candidate',False,'原inspect稳定五普通卡2帧、Back1帧；含原叶收据'),
      ('B.cards.owner','inspect_card_candidates / join_original_continuity','cards / execution_pages.current_cards','legacy','original_inspect_link_candidate',False,'同上，五卡各面孔与当前前排连续性'),
      ('B.cards.entity','entity_binding.bind_entities (unchanged)','execution_native.binding_for','contract','original_binder_not_03_allocator',False,'可信五卡后由原binder生成；重复A测试已为两个实体，换代全失效'),
      ('B.cards.selectable','NativeCardComponents03.analyze','execution_pages.build_card_snapshot','legacy','missing_positive_native_enabled_and_disabled_calibration',False,'同五卡可点正例及禁用/遮挡负例，不从无覆盖推True'),
      ('B.cards.selected_state','NativeCardComponents03.analyze','selected_entities / execution_native.binding_for','legacy','first_badge_only_missing_unselected_second_third',False,'未选/1选/2选/3选各原生帧+原三实体操作序列'),
      ('B.page_boundary','BattleMarker03.analyze / original inspect operation','controls inspect_cards/back_from_cards','legacy','implemented_candidate',False,'Attack→卡页→Back各原帧与相应原操作回执'),
      ('C.skills.action_id','plan_actions / skill_action_fields','skills / native_observation.project_native','contract','implemented_10_regular_plus_2_SL',False,'前排已核后同一技能页1帧；映射不等ready'),
      ('C.skills.ready_enabled','skill_action_fields','skills.available / original check_step','legacy','negative_CD_only_positive_reader_missing',False,'每种原技能可用原生按钮及使用后CD正反对；先字段接受后单步'),
      ('C.skills.cooldown','IndependentSkillReader.predict_path','skills.cooldown / execution_pages.skill_effect','legacy','marker_only_numeric_CD_missing',False,'每个原action使用后完整CD数字原生帧；无CD不推ready'),
      ('C.target.window','CurrentT1Fields03.analyze(target)','controls.target / execution_native.binding_for','legacy','missing_native_panel_reader',False,'仅有单体目标技能的自然窗口1帧，不为无目标技能加步骤'),
      ('C.target.selected','CurrentT1Fields03.analyze(target)','selected_members / target_effects','legacy','missing_native_selection_and_receipt_link',False,'选中态及返回页各1帧+同action原叶回执'),
      ('C.skill.effect','CurrentT1Fields03.analyze(skill)','execution_pages.skill_effect','legacy','partial_CD_join_not_effect_confirmation',False,'每技能前后帧+原operation；CD/Buff/NP分别标签，不能互推'),
      ('C.master.menu','CurrentT1Fields03.analyze(swap)','controls.master_menu/swap_skill','none','missing_native_menu_reader',False,'原御主菜单打开1帧；不是Team装备入口'),
      ('C.swap.window_1_6','CurrentT1Fields03.analyze(swap)','selected_members / execution_native.binding_for','formation','missing_battle_swap_reader',False,'战斗1↔6窗未选/选出/选入各1帧；初始配置1↔2素材不适用'),
      ('C.swap.continuity','join_original_continuity','execution_pages.skill_effect / original generation invalidation','contract','missing_post_battle_swap_six_member_evidence',False,'完成后前排1帧+原swap effect receipt；旧映射不得沿用'),
      ('D.hit_critical','AliceT1Vision.analyze / critical_text_box_candidate','attack_result.actual_critical / original result consumer','legacy','component_only_no_three_entity_operation_window_fusion',False,'第1卡前至Extra结束连续自然原帧+三实体/operation/单调时钟；文字遮挡unknown'),
      ('D.attack_finished','AliceT1Vision.analyze','attack_result.attack_finished','legacy','boundary_reader_missing',False,'完整攻击结束边界前后至少各1自然帧'),
      ('D.extra_finished','AliceT1Vision.analyze','attack_result.extra_finished','legacy','boundary_reader_missing',False,'完整Extra结束后稳定原帧至少2；不可第三卡结束即判失败'),
      ('D.enemy.count','AliceT1Vision.analyze / CurrentT1Fields03.analyze(result)','enemy.count / native_observation.project_native','legacy','complete_HUD_text_candidate_only',False,'完整敌数量HUD1帧；不等唯一Boss绑定'),
      ('D.boss_hp_break','AliceT1Vision.analyze / BreakTemplateDetector','enemy.binding_id/hp/bar_index/break_observed','legacy','popup_only_missing_entity_bar_lifecycle',False,'唯一Boss身份+完整血条攻击前后各至少2帧，关联Break弹字与原operation'),
      ('E.SL_action_ids','plan_actions / skill_action_fields','original RetryCursor + native skill fields','contract','implemented_original_Alice3_Kazura2',False,'恢复后当前技能页；原用量/游标只读Store，不从像素复制或退款'),
      ('E.recovery_hp_np','CurrentT1Fields03.analyze(recovery)','execution_local.recovery_review','none','digit_and_owner_reader_missing',False,'关闭前完整检查点与恢复后同页各1；HP/NP/身份/时钟逐字段'),
      ('E.recovery_cards_skills_bars','CurrentT1Fields03.analyze(recovery)','RecoveryStepRunner / execution_local.recovery_review','legacy','partial_candidates_not_resume_proof',False,'恢复前后原inspect卡/Back技能/血条各自然帧+原恢复operation/代次'),
      ('E.used_skills_cursor','original Store (unchanged)','RecoveryStepRunner original progress_before/progress_after','contract','not_a_visual_field_no_new_ledger',False,'无需新图证明已用账；现场效果仍需新帧，不能重播已用技能'),
    ]
    fields=[]
    for key,function,consumer,material,code,positive,frames in specs:
        is_support=key.startswith('A.support.')
        fields.append(dict(field=key,function=function,consumer=consumer,code_state=code,
            native_positive_replayed=positive and (is_support or key=='A.team.six_slots'),prior_native_positive_available=positive,
            accepted=False,registration_eligible=False,
            missing_code=('missing' in code and not code.startswith('missing_correct_EquipFaces')),
            missing_assets=(key in ('A.support.craft_essence_id','A.master.id','A.master.level','A.master.equipped','B.front_identity_slots')),
            missing_native_calibration=not positive,
            missing_independent_acceptance=True,source_group=material,
            tests=dict(normal=('NativeTests.test_real_native_support_produce_recompute_original_consumer' if is_support and positive else
                'NativeTests.test_saved_team_master_surface_and_wrong_stage_unknowns' if key=='A.team.six_slots' else
                'ContractTests.test_explicit_synthetic_baa_original_binder' if key=='B.cards.entity' else
                'NativeTests.test_twelve_original_actions_including_recovery_no_ready_fill' if key in ('C.skills.action_id','E.SL_action_ids') else
                'prior_03_field_evidence_only' if positive else None),
                negative='NativeTests.test_same_row_strict_values_normal_negative_unknown' if is_support else
                    'NativeTests.test_saved_team_master_surface_and_wrong_stage_unknowns',
                unknown='NativeTests.test_same_row_strict_values_normal_negative_unknown' if is_support else
                    'NativeTests.test_native_required_no_stretch_and_no_missing_generation_fill'),
            minimal_natural_frames=frames,
            acquisition_precondition='01 original owner + current allowed scope; 04 field admission or precise manual reach step; this work authorizes no sampling',
            current_integration='old producer wired; new v2 pins pending 01; acceptance pending 04'))
    coverage=dict(version='t1-native-field-coverage03-2',created_date='2026-11-05',request_date='2026-11-04',
        native_resolution=[2560,1440],fields=fields,accepted=False,independent_scenes_accepted=0,
        source_groups=dict(B1='saved B1 native frame cafc10dc..., historical_support_only',Team='saved native Team f6c4b0b2... + original selection receipt reader',
            MC='anonymous native artwork only; Atlas210 display reference not equipped proof',
            formation='gen44 initial formation only; NOT battle swap',legacy='edited 4:3 player video and original templates; NOT native positive',
            catalog='9402100 Faces/CharaGraph display cache; no matching EquipFaces template',contract='synthetic software contract only',none='no suitable saved native positive located'),
        test_result=str((run/'result.json').relative_to(ROOT)),source_pins=pins,
        test_semantics='Unknown/wrong-page tests are containment tests, not successful field recognizer acceptance. null normal test means missing native positive test.',
        full_native_field_coverage_complete=False)
    dump(out/'field-coverage.json',coverage)
    # Resource manifests retain original source path/ROI/labels/licenses. Inventory
    # pins them rather than relabelling display art or adjacent video frames.
    resource=load(APP/'recognition/current_t1_fields03/manifest.json')
    dump(out/'resource-pins.json',resource)
    samples=[]
    b1=load(APP/'evidence/b1_connection_repair_20261104/live-03/receipt.json')['frame']
    team=load(APP/'recognition/team_master_surface03_v1/manifest.json')
    for name,path in [('B1',b1['original_path']),('Team',team['source_path'])]:
        p=Path(path);samples.append(dict(id=name,path=str(p.relative_to(ROOT)),sha256=sha(p),
            split='development_replay_not_independent_acceptance',resolution=[2560,1440],live=False,
            roi_and_algorithm_labels=str((run/'delta'/('saved-support.json' if name=='B1' else 'saved-team-master.json')).relative_to(ROOT))))
    reviewed=[]
    for rel in ('catalog/display-cache/atlas/017de63771b659e6539baf223ec016c79fcd4853ea0f5829a1e24030f4701a77.json',
                'catalog/display-cache/atlas/59404809ff2eb5b32b1f3e685fc3d4d23e8c2e9f47fe3aaf39d6fb372b88c8cd.json',
                'recognition/team_master_surface03_v1/manifest.json'):
        p=APP/rel;reviewed.append(dict(path=str(p.relative_to(ROOT)),sha256=sha(p),metadata=load(p),
            admission='display_or_anonymous_art_not_current_equipment_or_CE_template'))
    p=ROOT/'dev/codex_bridge/evidence/first_skill_review06_20261031/assets.json'
    reviewed.append(dict(path=str(p.relative_to(ROOT)),sha256=sha(p),metadata=load(p),
        admission='historical_2880x2160_target_window_not_native_2560x1440'))
    dump(out/'sample-provenance.json',dict(samples=samples,examined_not_promoted=reviewed,
        independent_acceptance=[],adjacent_video_frames_are_not_independent_scenes=True))
    source=APP/'current_t1_publication01.py';old=source.read_text(encoding='utf8');new=old
    import ast
    tree=ast.parse(old);assignment=next(n for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='PINS' for t in n.targets))
    oldpins=ast.literal_eval(assignment.value);newpins={k:sha(APP/k) for k in oldpins}
    for key,h in oldpins.items():new=new.replace("'"+h+"'","'"+newpins[key]+"'")
    patch=''.join(difflib.unified_diff(old.splitlines(True),new.splitlines(True),
        fromfile='a/dev/fgo_automata/current_t1_publication01.py',tofile='b/dev/fgo_automata/current_t1_publication01.py'))
    (out/'01-producer-pins.patch').write_text(patch,encoding='utf8')
    pins.update({str(source.relative_to(ROOT)):sha(source),str(Path(__file__).relative_to(ROOT)):sha(Path(__file__))})
    dump(out/'pins.json',dict(version='t1-native-readers03-20261105-1',sha256=pins,
        patch_base=dict(path=str(source.relative_to(ROOT)),sha256=sha(source)),installed=False,
        note='Pin-only review patch. 01 must add support/recovery stage selection at original owner callsite; no new acceptance.'))
    print(json.dumps(dict(fields=len(fields),out=str(out),patch_installed=False),ensure_ascii=False))
if __name__=='__main__':main()
