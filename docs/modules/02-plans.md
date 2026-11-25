# 02 · 剧本输入、计算器交接与状态条件

**输入／输出。** 以 `dev/fgo_automata/turn_plan.py` 的 automata-plan-1 为持久格式。`script_input.py` 接受文字及来源、`chaldea_share.py` 读规划分享、`plan_semantics.py` 核条件与动作、`execution_handoff.py` 出交接。UI 编辑和重载沿 05 原入口，01/06 再做设备可执行性检查。身份、站位、Wave/回合、技能目标、卡组实体和恢复域各自记录。

**交付差异。** 状态规则 v1 支持事件、all/any、pass/fail/unknown。敌方目标/退场 v2 分离逻辑敌人和物理位置。v3 增加指定敌人单体 NP 受击/排除集合和禁止退场等。具体实现 `status_rules.py`、`enemy_targets.py`、`card_rules.py`。原档 `docs/{GENERAL_PLAN_CONTRACT_2026-10-25.md,STATUS_RULES_CONTRACT_2026-10-27.md,ENEMY_ACTION_OUTCOMES_CONTRACT_2026-10-28.md}` 可核。T20-P1-02 汇出 11 阶段、十动作、两卡组、两 SL 技能、四分支、九类依赖及 146 处来源。原稿与执行副本只改 plan_id/title。[冻结动作与双 SHA](../../FGO_MECHANICS.md)

**验证。** 在 V=dev/fgo_automata 中，历史测试 `python -m unittest test_alice_independent test_plan_semantics test_turn_plan.TurnPlanTests -v` 留 38 项及后续 39 项定向记录，原档 `evidence/alice_t1_independent_20261029/`、`evidence/alice_t1_revalidation02_20261031/`。结项整理时，从原 V 运行 `python -B -X utf8 -m unittest test_plan_semantics.ContractReviewTests.test_frozen_baseline_semantics_stop_and_ui_template_independence test_chaldea_handoff`，5 项通过。隔离环境与分享资源依赖另见 TEST_GUIDE。

**失败／接手。** 示例视频一度呈不同角色站位。玩家保留原计划。不能用当前屏幕第 1 个从者重命名 member1，也不能把 Chaldea 自身的牌序号当屏幕槽。新机制先加明确语义与回归，再让 01/03/05 消费。没有来源保留 unknown。
