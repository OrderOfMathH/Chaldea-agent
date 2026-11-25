"""User's 2026-10-23 sample, explicit image evidence and offline gap audit.

No device imports or game dispatch. Do not resolve pending choices by copying
simulation outcomes into actual observations.
"""
from copy import deepcopy
import hashlib
import json
from pathlib import Path

from visual_model import video_sample, read_catalog, read_master_catalog
from loadout import choose_master
from turn_plan import resize_turns, make_group, validate, missing_fields, save_plan, load_plan
from plan_builders import skill_action, planned_front
from party_loadout import FIELDS, support_summary
from support_policy import freeze_support
from card_rules import match_groups

ROOT = Path(__file__).resolve().parent


def action(actor, number, target=None, target_in_log=False):
    value = skill_action(actor, number, target)
    value['source'] = 'S09_T1_image' if actor != 'master' else 'S09_image'
    value['target_status'] = 'explicit_in_source' if target_in_log else 'not_listed_in_source'
    return value


def build_sample(catalog):
    plan = video_sample(catalog)
    master = next(record for record in read_master_catalog(ROOT) if record['id']==210)
    plan = choose_master(plan,master,True,10)
    plan['mystic_code']['confirmation_source'] = 'user_2026-10-23_master_screenshot_and_S09_Lv10'
    resize_turns(plan, 4)
    plan['plan_id'] = 'script01-94072598-review-20261023'
    plan['title'] = '大奥·春日局 T1核验（未决项待填写）'
    for member in plan['party']:
        member['is_support'] = member['initial_slot'] == 4
    plan['support_conditions'] = {k:dict(mode='unknown',value=None) for k,_,_ in FIELDS}
    plan['support_conditions'].update(servant_id=dict(mode='eq',value=205400),
        class_name=dict(mode='eq',value='archer'),np_level=dict(mode='eq',value=5),
        servant_level=dict(mode='any',value=None),ascension=dict(mode='any',value=None),skill1=dict(mode='eq',value=10),
        skill2=dict(mode='eq',value=10),skill3=dict(mode='eq',value=10),
        relation=dict(mode='any',value=None),craft_essence_id=dict(mode='eq',value=9402100),
        mlb=dict(mode='eq',value=True))
    plan['quest_reentry'] = dict(enabled=True,quest_identity='春日局的大奥 / 回忆战大奥 / 版本3/6（游戏导航待核对）',
        region='JP',max_reentries=None,max_support_refreshes=None,timeout_ms=180000)
    plan['scenario_review'] = dict(status='pending', source='user_2026-10-23_and_S09',
        boss_label='愛欲の魔王',boss_screen_target=None,
        boss_targeting=dict(enemy_count=1,selection='game_auto',
            source='user_2026-10-23_single_boss',manual_target_selection_required=False),
        limits_status='user_confirmed_unlimited_reentries_and_support_refreshes',
        critical_selection='T1_all_three_required_user_confirmed_T2_pending',
        t2_expected_front=['member4','member2','member3'],
        t2_transition_status='user_confirmed_self_destruct_check_front_only',
        t2_transition=dict(source='user_2026-10-23_self_destruct',retiring_ref='member6',
            replacement_ref='member4',mechanism='self_destruct',
            verification='fresh_observed_front_matches_expected_order',
            on_mismatch='pause',on_unknown='pause',extra_actions=[]),
        action_target_status='targets_not_listed_in_log_require_runtime_binding')
    first = plan['turns'][0]
    first['groups'] = []
    for colors in ('QAB','BAA'):
        group = make_group('member2', colors)
        group['attack_sequence'] = [dict(card_kind='normal',owner_ref='member2',color=c,require_critical=True) for c in colors]
        first['groups'].append(group)
    first['regular_actions'] = [action('member1',n,'member2',True) for n in (3,2,1)] + [
        dict(action_id='t1-order-change',kind='swap',out_ref='member1',in_ref='member6',
             source='S09_order_change_and_master3_same_action',master_skill=3)] + [
        action('member6',2),action('member6',3,'member2',True),action('member6',1),
        action('member2',1),action('member2',2),action('member3',1)]
    first['sl_actions'] = [action('member2',3),action('member3',2)]
    for item in first['sl_actions']:
        item['source'] = 'user_2026-10-23_SL_correction'
    first['result_requirements'] = dict(require_break=True,break_target=None,break_detection='icon_or_bar')
    second = plan['turns'][1]
    second['regular_actions'] = [action('master',1),action('member3',3)] + [action('member4',n) for n in (2,1,3)]
    second['regular_actions'][1]['source_enemy_label'] = '愛欲の魔王（截图标签2，不等于确认enemy2屏幕槽）'
    for item in second['regular_actions']:item['source']='S09_T2_image_pending_runtime_mapping'
    group = make_group('member2','AA')
    group['attack_sequence'] = [dict(card_kind='np',owner_ref='member4')] + [
        dict(card_kind='normal',owner_ref='member2',color='A',require_critical=None) for _ in range(2)]
    second['groups'] = [group]
    second['sl_actions'] = None
    second['result_requirements'] = dict(require_break=True,break_target=None,break_detection='icon_or_bar')
    for turn in plan['turns'][2:]:
        turn['regular_actions']=None;turn['sl_actions']=None;turn['groups']=[]
        turn['result_requirements']=dict(require_break=None,break_target=None)
    plan['review_notes'] = [
        '此计划是本次原图/口述的核验样本，未获实战通过；其他从者/礼装沿用玩家游戏编队，不覆盖游戏。',
        '用户纠正T1 SL候选为有珠3→藤蔓（初始3号位Kazuradrop）2；替代误写的有珠1/仇龙娘1，常规序列不变。',
        '所有未在日志单列的技能目标保留待核对；None仅用于草稿存储，不能推断技能是无目标。',
        '换人只编译一次：原1号位蛇女房与原6号位仇龙娘交换，之后1号位为member6。',
        '用户说明仇龙娘自爆；进入T2前仅核对实时前排顺序为提亚马特/有珠/藤蔓，不推演自爆原因或追加动作；不符或未知暂停，预期不作实测。',
        'T3特殊规则等待用户补充；T4未录入。用户要求重进/刷新次数不限；成功刷新重计超时，卡死/停止/未知仍须处理。']
    validate(plan)
    return plan


def audit(plan):
    validate(plan)
    findings=[]
    def issue(code,text,scope='T1',kind='needs_confirmation'):
        findings.append(dict(id=code,scope=scope,kind=kind,text=text))
    turn=plan['turns'][0]
    used={(a['actor_ref'],a['skill']) for a in turn['regular_actions'] or [] if a['kind']=='skill'}
    for sl in turn['sl_actions'] or []:
        if (sl['actor_ref'],sl['skill']) in used:
            issue('SL_ALREADY_REGULAR_'+sl['actor_ref'], '该SL候选已在本回合常规序列施放：%s 技能%d；核对冷却/特殊重置或是否首轮保留，不自动替玩家换技能。'%(sl['actor_ref'],sl['skill']))
    for i,t in enumerate(plan['turns'],1):
        for a in (t.get('regular_actions') or [])+(t.get('sl_actions') or []):
            if a.get('target_status')=='not_listed_in_source':
                issue('TARGET_'+a['action_id'],'日志未列此动作目标：%s 技能%s；核对真实技能目标窗口。'%(a.get('actor_ref'),a.get('skill')),'T%d'%i)
    snapshot=freeze_support(plan)
    for blocker in snapshot['blockers']:issue('SUPPORT_PENDING',blocker,'support')
    review=plan.get('scenario_review') or {}
    targeting=review.get('boss_targeting') or {}
    if targeting.get('enemy_count')==1 and targeting.get('selection')=='game_auto':
        issue('LIVE_SINGLE_ENEMY_BREAK','用户确认本关仅一名Boss，由游戏自动锁定，无需玩家指定敌方槽位或额外点击；仍需适配当前唯一敌人的血条/Break观察，自动锁定不等于Break识别已通过。','runtime','implementation_gap')
    elif review.get('boss_screen_target') is None:
        issue('BOSS_BINDING','图中文字2-愛欲の魔王不是已确认的enemy2屏幕槽；需要锁定实际Boss与Break基线。')
    predicted=planned_front(plan,0)
    expected=review.get('t2_expected_front')
    if expected and review.get('t2_transition_status')=='user_confirmed_self_destruct_check_front_only':
        issue('T2_FRONT_VERIFICATION','用户已说明仇龙娘自爆；T2前须用新鲜现场识别核对前排顺序%s。不匹配或未知暂停；不能将换人静态推算或预期阵容当作已观测，也不追加自爆/换人动作。'%expected,'T2','implementation_gap')
    elif expected and predicted!=expected:
        issue('T2_TRANSITION','按已录入换人，T1前排为%s，T2图示前排为%s；缺少仇龙娘退场/提亚马特补位的核验。'%(predicted,expected),'T2')
    if any(c.get('require_critical') is None for g in turn['groups'] for c in g['attack_sequence'] if c['card_kind']=='normal'):
        issue('CRIT_T1','请勾选QAB/BAA各位置是否必须暴击；图示BAA三暴击不自动成为玩家勾选。')
    issue('LIVE_SUPPORT','助战图片和离线NP5检查已有；当前身份/好友参考仍含人工标签，实时刷新→选择→进本适配未接通。','support','implementation_gap')
    issue('LIVE_EXECUTION','已保存技能/一次换人/出卡语义；完整BBC动作、目标窗口、效果回执及退场后映射未验收。','runtime','implementation_gap')
    issue('LIVE_REENTRY','缺卡和耗尽均已有撤退重进控制层；真实菜单撤退、同关卡导航、按冻结助战再次借用仍需适配。','runtime','implementation_gap')
    issue('BREAK_WINDOW','没有该Boss从Extra结束到敌方动作/存档前的独立延迟测量；不能断言已最低延迟或能及时SL。','runtime','measurement_gap')
    issue('LIVE_RECOVERY','有单现场本地自动关闭+受监督同回合恢复证据；通用自动恢复核验/续打尚未验收。','runtime','implementation_gap')
    issue('LATER_TURNS','T2的SL列表待输入；T3特殊规则按用户要求留空，T4也未录入。','later')
    return dict(plan_id=plan['plan_id'],device_dispatch=False,structural_validation='passed',
                t1_regular_actions=len(turn['regular_actions'] or []),
                swap_count=sum(a['kind']=='swap' for a in turn['regular_actions'] or []),
                post_t1_front=predicted,support_snapshot=snapshot,
                sl_conflicts=[f for f in findings if f['id'].startswith('SL_ALREADY_')],
                configuration_pending=missing_fields(plan),findings=findings)


def main():
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,default=ROOT/'plans/script01_t1_review.json')
    args=parser.parse_args()
    plan=build_sample(read_catalog(ROOT));report=audit(plan)
    save_plan(plan,args.output)
    directory=ROOT/'evidence/script01_audit_20261023';directory.mkdir(parents=True,exist_ok=True)
    save_plan(plan,directory/'review-plan.json')
    (directory/'audit.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print('Saved %s; %d T1 actions; %d swap; %d SL conflicts; no game inputs.'%
          (args.output,report['t1_regular_actions'],report['swap_count'],len(report['sl_conflicts'])))


if __name__=='__main__':main()
