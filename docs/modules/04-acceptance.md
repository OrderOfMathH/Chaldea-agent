# 04 · 独立验收

04 按已装字节、公开入口和具体业务签结论。计划前检查现场序列和定时。执行时重核截图/读者、SQLite、设备或替身。事后按原 ID 查询和下游入口确认实际可见性。A 只附指定构建、阶段及允许运行的环境范围。现场操作仍归 01。

**最有区分度的案例。** 11/25 r1 正确装备像素、锁内 856 ms、COMMIT 返回 1703 ms 仍留下公开成功，结论 C。v3 正常提交 729 ms，宿主确认 736，公开 750。迟交 2159 / 1501 ms、回包丢失、公布中断分别开新连接检查可读记录和下游。1500 ms 正例有效，错票/版本/装备未知不签成功。来源是原数据持有人 `dev/fgo_automata/evidence/i1-s2-open-review-accept04-20261125/{REPORT-r1.md,REPORT-v3.md,receipt-v3-A.json}`。仓内有 [SQLite 验收摘要](../evidence/sqlite-offline-acceptance.json)。这份 A 曾作为原一次现场核效前提。目前已用尽。

**复现与文件。** 04 的独立验证脚本在上述原档 `verify_v3.py`，使用当次安装和临时库。命令为 `python -I -B -X utf8 <验收目录>/verify_v3.py sqlite-reader-lock`，同程序可换 `sqlite-interim-read`、`sqlite-lost-ack`、`sqlite-edge-ack`、`sqlite-late-ack`、`sqlite-publication-lost`、`unknown-equipped` 和 `wrong-ticket`。用新输出目录，不能覆盖历史证据。产品接点为 V/execution_entry_reconcile.py 和 B/task_service.py 的正式读取。源码最终两件、清单及 SHA 见 [状态表](../../CURRENT_STATUS.md)。

**验收份额。** 图像可见、生产者候选、正式消费者接受、实际动作效果与全流程分别报。基础骑阶与有珠分案，原截图/裁剪/控制用例不能混算独立样本。T21-P1-04 的 RUNBOOK 和 acceptance-matrix 列 T1/SL 所需原帧、原操作及停点。下一阶段从 P0-01 的接续消费者独立重放，保留失败和同一拒绝条件。
