# 逆向 02 · Chaldea 规划、分享和攻击记录

**产品路径。** 计算保留在原 Chaldea 计算器及其 Laplace 引擎，本项目提供独立 Python/Tk 适配。`dev/fgo_automata/chaldea_share.py` 解 data 链接、编码或 JSON，`chaldea_workflow.adopt_attack` 经玩家指定条件追加卡组。`chaldea_panel.py` → `plan_editor.py` → `execution_handoff.py` 走审阅、保存和 outbox。`quest_catalog.py` 接关卡资料。仅分享 ID 无内嵌 data 时不去查玩家账号。

**基底与取舍。** 核对的上游 Chaldea 2.6.2+992 源码快照为 ba81b31307ad48f531d09828916abc15ea13815c，作为静态接口参照。未把整个 Flutter UI、计算器或上游源码作为此工程交付。H1 清单列 25 实现/数据/文档、18 证据及 1038 份上游来源。对早期完整 patch 和当时的产品 SHA 没有证据的部分记 unknown。03 的 JP 15996 关为索引，345 个阶段来源和 12941 条参考定义不涵盖所有敌方版本。

**数据合同。** 源攻击卡号是某从者所持五张卡内的编号。需绑定成员、实际物理牌与时序。critical 是模拟输入。真实伤害/NP 复算要求同版本、关卡阶段、来源攻击顺位、目标、逐目标结果和随机条件一致。普通分享不能重构完整攻击记录。保留原分享和显式编辑，审阅确认不填 unknown。导入后编辑使旧确认失效。

**复验。** 原开发根 V=dev/fgo_automata：`python -m unittest test_chaldea_handoff test_chaldea_workflow test_quest_catalog test_plan_semantics test_turn_plan test_script_input -v` 历史 75 项通过。`python -m unittest test_chaldea_panels -v` 历史 10 项通过。原档 `V/evidence/chaldea_bridge_20261111/root-tests-final.json` 及同目录 `ui-tests-source-links-final.txt`，两者勿和旧样例数量相加。早期临时目录/Tcl 环境、手写计划过滤错误均留原始日志。下一步需要合法的实际分享与对应模拟攻击明细。合成对账不能宣称真实数值已复现。
