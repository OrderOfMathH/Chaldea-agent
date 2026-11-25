# 开发历程与交接版本

第二阶段以文件、Git 与 PR 传递方案及独立审查；首轮沿原 P0-01，见[操作指南](collaboration/README.md)。

下列日期为已保存材料发生的时间。统一交接 tag 为 `codex-handoff-v1.0.1`，准确提交由仓库及交付清单给出。它标识可继续开发的快照。早期原工程没有覆盖整个根目录的 Git 提交链，故以原文件/回执定位。

| 时点 | 可追溯变更和事实 | 原工程定位 |
|---|---|---|
| 2026-10-15 至 10-26 | 整理独立目录，目标确定为独立高难剧本执行与恢复。建立原编辑器、统一计划与身份/站位分离。保留显式 BBC 兼容及原计算器入口 | PROJECT_MASTER.md、docs/STANDALONE_MIGRATION.md、docs/GENERAL_PLAN_CONTRACT_2026-10-25.md |
| 10-27 至 10-31 | 合同增加敌方身份/选择、退场/补位、状态规则。有珠冻结副本完成，早期只读帧因过期停止 | docs/ENEMY_TARGET_RETIREMENT_CONTRACT_2026-10-27.md、docs/ALICE_T1_TEST_COPY_2026-10-29.md、docs/SUPPORT_STALL_REVIEW_2026-10-30.md |
| 11-05 至 11-11 | 受监督入口、独立设备宿主、历史基础回合与实际结算渐进接通。Chaldea 分享导入、关卡库和编辑交接落地 | docs/BBC_BASIC_SUPPORT_RUN02_DIAGNOSIS00_2026-11-06.md、docs/CHALDEA_CALCULATOR_BRIDGE_2026-11-11.md、docs/design/2026-11-10-project-acceptance/receipts/CHALDEA-H1/ |
| 11-19 至 11-24 | 08 建有界委派和固定材料审查。根 CLI 与 UI 共用监督路由。骑阶一场实证。有珠 S0 一帧消费、S1 严格选人一次，后态未定 | docs/antigravity08/shared-owner-20261124、dev/fgo_automata/evidence/{rider-one-20261124,i1-s0-live02-20261124,i1-s1-live01-20261124}/ |
| 11-25 编队及首入准备 | 新启动下看到六人队伍。先前选人因果未知。经独立授权首入准备仅发送查看详情一次，因后帧超期停。根预载修复获离线 A | dev/fgo_automata/evidence/{i1-s1-effect-live01-20261125,i1-s2-live01-20261125,i1-s2-prewarm-accept04-20261125}/ |
| 11-25 核效版本 r1 → v3 | SQLite 真读锁证实 r1 事务内及时不保证 COMMIT 及时。v3 用完整载荷实际提交返回签发凭据。最后现场只读一帧验 210/Lv.10/装备中，1000/1015 ms | dev/fgo_automata/evidence/{i1-s2-open-review-accept04-20261125,i1-s2-open-review-live01-20261125}/ |
| 阶段一结项 | 原产品和资料按开发、可分发资源、历史和可再生资产整理。01–08 和专项转顾问，IDE 主开发、Work 独立实验，00 审查合并 | [接管报告](HANDOVER.md)、[当前验收](CURRENT_STATUS.md)、[任务队列](TASK_BACKLOG.md) |

交接复验发现两个 MCP 能力清单公布了只在原工程保存的历史报告。v1.0.1 只向外部读取者公布本包可取回的证据编号。根与有珠专包已各通过完整的隔离 STDIO 协议验证。初版 v1.0 标签保留。
