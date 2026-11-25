"""Named T1-only configuration using the existing editor and handoff model."""
from copy import deepcopy
from pathlib import Path
import json

from sample01_audit import build_sample
from visual_model import read_catalog
from turn_plan import validate, save_plan, missing_fields
from execution_handoff import build_request
from support_policy import freeze_support

ROOT = Path(__file__).resolve().parent
TITLE = '有珠满值t1剧本测试1.0'


def build():
    catalog = read_catalog(ROOT)
    plan = build_sample(catalog)
    plan.update(plan_id='alice-max-t1-test-1.0', title=TITLE)
    plan['turns'] = plan['turns'][:1]
    plan.pop('archived_turns', None)
    review = plan['scenario_review']
    for key in list(review):
        if key.startswith('t2_'): review.pop(key)
    review.update(user_configuration_confirmed=True,
                  critical_selection='T1_all_three_required_user_confirmed',
                  action_target_status='source_and_local_catalog_checked_runtime_pending')
    plan['execution_scope'] = dict(first_turn=1,last_turn=1,on_success='stop',
        after_stop='observe_front_only_no_T2_actions',
        expected_next_front=['member4','member2','member3'],
        adapter_enforcement='pending')
    members={m['party_member_id']:m for m in plan['party']}
    for action in plan['turns'][0]['regular_actions']+plan['turns'][0]['sl_actions']:
        if action.get('target_status')!='not_listed_in_source':continue
        member=members[action['actor_ref']]
        record=catalog[member['data_ref']['svt_id']]
        skills=[s for s in record['skills'] if s['number']==action['skill']]
        if len(skills)!=1:raise ValueError('技能版本需要单独核对')
        skill=skills[0]
        targets={f['funcTargetType'] for f in skill.get('functions',[])}
        if not targets or not targets<= {'self','ptAll','enemyAll'}:
            raise ValueError('技能存在需确认的选人目标')
        action.update(target_status='local_catalog_no_single_target',
            source_target_status='本地资料：无需选人；实际窗口待核验',
            local_skill_id=skill['skill_id'])
    plan['review_notes']=[
        '本剧本仅含T1。QAB优先、BAA其次，两组每张普通卡均必须实际暴击，且要求唯一Boss Break。',
        '先核对五张牌；缺卡撤退重开。首轮按图完整技能及一次1↔6换人；先尝试可用组，再依次使用有珠3、藤蔓2作为SL技能。',
        '重进保留既用技能冷却/效果；不重复常规技能。全部可用组/SL技能耗尽撤退重开，重进和刷新次数不限。',
        '助战五宝泳装提亚马特、主技能10/10/10、魔性菩萨满破；等级/好友/灵基不限。其他从者及装备由玩家在游戏中设置。',
        '御主礼装为决战用迦勒底制服Lv.10，Boss由游戏自动锁定；实际血条绑定尚待执行适配。',
        'T1成功后停止，不释放T2技能；后续仅观察前排是否为提亚马特/有珠/藤蔓。停止范围仍需执行适配支持。',
        '玩家要求已确认。当前运行接入未完成：本文件可加载编辑/交接，不是已经通过实战验收的自动执行脚本。']
    validate(plan)
    return plan


def main():
    plan=build()
    save_plan(plan,ROOT/'plans/alice-max-t1-test-1.0.json')
    folder=ROOT/'evidence/alice_max_t1_test_1_0';folder.mkdir(parents=True,exist_ok=True)
    request=build_request(plan)
    (folder/'handoff.json').write_text(json.dumps(request,ensure_ascii=False,indent=2),encoding='utf-8')
    report=dict(title=TITLE,turn_count=1,device_dispatch=False,
        user_configuration_confirmed=True,configuration_pending=missing_fields(plan),
        support_blockers=freeze_support(plan)['blockers'],
        runtime_pending=['general_skill_swap_card_dispatch','single_enemy_break_binding',
            'actual_critical_and_break_timing','same_turn_SL_restore',
            'real_support_retreat_reentry','stop_after_T1_and_front_check'])
    (folder/'readiness.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print('Saved T1-only plan and handoff; runtime adapter remains pending.')


if __name__=='__main__':main()
