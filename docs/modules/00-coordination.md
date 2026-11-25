# 00 · 统筹、核验与发布

**交付责任。** 00 维护目标、排期、单写者、材料和权限范围。当前结项收到 01–08 及两个逆向方向的书面私有回执。两个调试专项仅能从工程侧复原，详见各自模块页。工作范围不等于读取过全部聊天。本交接仓由 00 接纳，Work/IDE 不自行发布。

原始阶段图在原档 `docs/design/2026-11-10-project-acceptance/{README.md,02_ROADMAP.md,04_TASK_LEDGER.md,05_ACCEPTANCE_MATRIX.md,tasks.json}`。其逐次派单包含较早时点。最新实证读 [当前状态](../../CURRENT_STATUS.md)。控制入口属 06，真实动作属 01，00 无第二套执行控制器。知识交接对历史来源做脱敏汇总，开发 commit 从本次 tag 开始，原阶段以差分清单和回执标识。

**怎样接收一单。** 对照 original/candidate 和安装读回→指定 04 在原接口核验→必要时有界现场单独登记→按原 request/operation 查效果并更新问题。以 v3 为例，依次查原档 `dev/fgo_automata/evidence/i1-s2-open-review-install01-20261125/installed-v3.json`、04 的 `receipt-v3-A.json`、现场 `receipt.json`。三者回答安装字节、离线独验、实际效果三个不同的问题。可在工程根运行 `Get-FileHash dev/fgo_automata/execution_entry_reconcile.py,dev/fgo_automata/task_owner_host.py` 与[两件原摘要](../../CURRENT_STATUS.md)对比。工程重新打包时另核交付清单。

**曾失败及续办。** 曾出现“几十项 fixture 通过”仍缺主树接线、错误来源或 late COMMIT。不给未达阶段签 A、不用旧额度打开新窗口。先交 IDE 的 P0-01，待读回路径/停止点明确，再定后续计划。[审查和分支规则](../../REVIEW_GUIDE.md)
