"""Field-level review of existing saved metadata; never observed device state."""


def field_diagnostics(plan):
    from plan_semantics import diagnostic
    rows=[]
    def add(path,code,message,index=None,ai=None):
        rows.append(diagnostic(plan,path,code,message,'field_match',index,ai))
    for i,m in enumerate(plan['party']):
        base='party[%d]'%i;ref=m.get('data_ref') or {}
        if 'recognition_ref' in m and m['recognition_ref'] is None:
            add(base+'.recognition_ref','recognition_binding_unknown','角色身份已配置；当前实体/识别绑定未知，交01/03/04核对')
        if 'combat_ascension' in ref and ref['combat_ascension'] is None:
            add(base+'.data_ref.combat_ascension','combat_appearance_unknown','展示灵基不等于实战外观；不是追加助战灵基限制')
        if ref.get('skill_selection_status')=='candidates_only_unconfirmed':
            add(base+'.data_ref.skill_selection_status','catalog_skill_candidates','资料技能ID仍为候选；不是玩家尚未给出技能序号或Atlas ID可作执行编码')
    if (plan.get('quest_reentry') or {}).get('enabled'):
        add('quest_reentry.quest_identity','quest_navigation_unobserved','配置的关卡文字不是当前导航锚点；需现场标题/队伍/入场Wave与回合核验')
    sr=plan.get('scenario_review') or {}
    unique=sr.get('boss_targeting') or {}
    if unique.get('enemy_count')==1 and unique.get('selection')=='game_auto':
        add('scenario_review.boss_screen_target','boss_entity_unbound','唯一Boss/自动锁定要求已确认；实际Boss实体与血条尚未绑定，不补enemy1或屏幕槽')
    scope=plan.get('execution_scope') or {}
    if scope.get('adapter_enforcement')=='pending':
        add('execution_scope.adapter_enforcement','scope_enforcement_unverified','T1成功停止已配置，独立执行器的停止/只观察范围尚未实测，不改成已验收')
    for ti,t in enumerate(plan['turns']):
        for key in ('regular_actions','sl_actions'):
            for ai,a in enumerate(t.get(key) or []):
                if a.get('kind')=='skill' and a.get('target_status') in ('explicit_in_source','local_catalog_no_single_target'):
                    add('turns[%d].%s[%d].target_ref'%(ti,key,ai),'skill_target_ui_unobserved',
                        '保留原技能/目标意图；实际是否选人、选人对象及技能效果须由当前页面确认，null不自动点选',ti,ai)
    return rows


def saved_review_columns(plan,shared_review,owned_capabilities):
    """Presentation-only columns. Capabilities queried by caller, no owner created."""
    from copy import deepcopy
    sr=plan.get('scenario_review') or {};scope=plan.get('execution_scope') or {}
    catalog=[dict(path='party[%d].data_ref'%i,member_ref=m['party_member_id'],value=deepcopy(m.get('data_ref')),
        status='reference_candidates_not_observation') for i,m in enumerate(plan['party']) if m.get('data_ref')]
    # FSR NP/v3 features must not become irrelevant prerequisites of this T1.
    excluded={'runtime_NP_track','v3_failure_close'}
    needs_v3='status_rules' in plan
    needed=[x for x in owned_capabilities.get('unsupported',[]) if needs_v3 or x not in excluded]
    confirmed=dict(party=[{k:deepcopy(m.get(k)) for k in ('party_member_id','display_name','initial_slot','is_support')} for m in plan['party']],
        mystic_code=deepcopy(plan.get('mystic_code')),support_conditions=deepcopy(plan.get('support_conditions')),
        turns=deepcopy(plan['turns']),recovery=deepcopy(plan.get('recovery')),quest_reentry=deepcopy(plan.get('quest_reentry')),
        success_scope={k:deepcopy(scope.get(k)) for k in ('first_turn','last_turn','on_success','after_stop','expected_next_front')})
    if 'support_ce_slot' in plan:
        from party_loadout import support_ce_slot_summary
        confirmed.update(support_ce_slot=deepcopy(plan['support_ce_slot']),support_ce_slot_summary=support_ce_slot_summary(plan))
    return dict(player_configuration=dict(status='confirmed_as_recorded' if sr.get('user_configuration_confirmed') is True else 'not_recorded',
                    source=sr.get('source'),values_as_recorded=confirmed,requires_reentering_confirmed_requirements=False),
        catalog_candidates=catalog,
        current_scene=dict(status='unknown',evidence=None,diagnostics=[deepcopy(d) for d in shared_review['diagnostics'] if d['layer']=='field_match']),
        code_unsupported=dict(source_api='execution_owned_runtime.capabilities',features=needed,
            excluded_unneeded_features=sorted(excluded) if not needs_v3 else []),
        unmeasured=dict(status='no_live_evidence_in_this_report',fields={k:deepcopy(owned_capabilities.get(k)) for k in
            ('input_accepted','lifecycle_accepted','production_ready','v2_effect_check','controlled_lifecycle')},
            scope_adapter_enforcement=scope.get('adapter_enforcement')),
        storage_marker=dict(path='executable',value=plan.get('executable'),meaning='schema_requires_false_not_a_runtime_enable_switch',blocks_draft_save=False),
        post_stop_observation=dict(after_stop=scope.get('after_stop'),expected_member_refs=deepcopy(scope.get('expected_next_front')),
            actual=None,required_for_T1_break_or_critical_success=False,death_or_SL_rule_added=False))
