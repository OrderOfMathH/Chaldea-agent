# 已知问题、断点和重现入口

P0-01 的产品接续公开正例、当前实机画面和跨平台无人值守投递仍待验证。已知三项设计缺口见[方案退回](collaboration/reviews/P0-01-plan-r0.json)。

当前第一阻塞是**已核实的详情效果如何经原接续恢复到返回编队、入场及真实首帧**。原父已停、工程余时为 0。以下复现均为离线工单。需要私有原档的命令仅作精确定位。端到端验证记录应标识运用了模拟设备、临时库、历史图或真人声明的哪一项。

| 问题 | 重现／检查方式 | 当前断点及处理 |
|---|---|---|
| K1 详情检查点已实证，后续动作未实证 | 跟踪 `TaskService._verified_entry_receipt` 到原 entry continuation，使用临时账尝试 [P0-01](TASK_BACKLOG.md) 的分段回放。对比原场 `i1-s2-live01-20261125` 的第三张 Team 和 `i1-s2-open-review-live01-20261125/effect-readback.json` | 原 pending 和独立检查点共存。无新窗，余额 0。不能再次点打开详情。验证接续对当前 stop/父账的合法处理 |
| K2 计划相符但七个专用战斗字段缺真实登记 | 从原公开 owner 路由核正确 plan SHA 与 adapter，再核三个 stage。历史包 `alice-package04-20261124/receipt.json` 与 `i1-first-public-accept04-20261125/receipt.json` 区分正式旧版和隔离新版 | inspect.party_slots/cards/card_selection、swap.party_slots、result.scene/attack_result/enemy。合成正例不可补生产登记。确认 producer、资源与同场样本 |
| K3 首次查牌的动作、后态和预算分属不同叶 | 在临时库以 current_entry 模拟父窗耗尽三输入、另发一输入查牌引用，检查原 leaf_limits、family_budget 与 owner-check。模拟该叶返回后检查 pause | 单叶返回立即暂停，后帧 0。六槽后态需另行只读授权，独立引用不会向已耗尽家族增加输入或时长 |
| K4 原操作引用的独立性 | 受限原档重现 `python -B -X utf8 docs/api07/offline-resume-20261124/verify_one.py`。检查空表、自填相同 ID、有返回无后效等情况 | 已观察旧候选假阳性。普通技能后态须从原生产者关联 Store，保持 unknown，禁止把离线 gate 当执行权 |
| K5 逐卡实证、SL/恢复和撤退重入无有珠本场验收 | 在 `dev/fgo_automata` 用 `python -B -m unittest test_attack_clock_integrated01` 看离线用例边界，对照原 T21-P1-04 矩阵 | 缺同场五卡、当次技能/换人、三暴击、Extra 和唯一 Boss。还缺关开、恢复游标、重入的实证 |
| K6 可分发数据与外部环境限制 | 从干净工程跑 [测试指南](TEST_GUIDE.md) 的受支持集合，再按资源清单检查指定测试依赖 | 原图、私有数据库、许可未明的模板或模拟器组件缺失时，该项记“环境/资源未满足”。固定样例可公开的行为再在临时目录复验 |
| K7 08 单测对本机调度敏感 | `scripts` 下 `python -B -m unittest discover -s tests -p test_delegate_antigravity.py`。本次原开发环境 26 项中一项失败（预期 timeout 后保有 SUCCESS，实际为 null）。立即单跑 `python -B -m unittest tests.test_delegate_antigravity.DelegationTests.test_deadline_after_complete_answer_recovers_without_staging` 通过 | 用例内 2 秒截止和本机进程启动处于同一窗口。根因仍待以受控计时及实际 stdout 边界确认，保留两次结果，禁用重发和付费 |

原开发环境另跑 K5 的完整模块命令，21 项中 20 项通过、1 项异常。unittest 同时收集了导入的 `test_execution_t1_v2.T1V2Tests`。其 `test_missing_cards_before_skill_goes_original_reentry` 在前置查牌时收到 `v2_task_not_actionable`，没有走到拟验证的重进动作。不能据这个模块报告缺卡重进通过。应保留旧失败，先查当前 phase 与 fixture 允许的首步。

原工程中已关闭的错服、SQL 迟交、跨用途 AP 等具体反例列在 [失败复盘](FAILED_APPROACHES.md)。它们是防回归输入。新的部署或不同版本应重核触及的边界。
