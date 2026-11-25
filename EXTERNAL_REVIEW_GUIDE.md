# 给外部代码审查者

Chaldea-agent 把《Fate/Grand Order》的回合剧本变成可核验的设备操作。工程上最难的是把一次输入绑定到正确角色、同一局和正确的新帧，在时限内得到可重开的效果，并能在断线或超时后安全恢复。此交接版供审查和后续开发。

**实际进度。** 一条骑阶基础路线曾在玩家手动处理下载后同场结算。有珠满值路线已实际观察助战、派发一次选择、看见正确编队、发送一次打开装备详情，并在另一只读单帧窗口确认 210／Lv.10／装备中。完整材料提交耗时 1000 ms，公开凭据 1015 ms。真实有珠返回编队、进入战斗、三次暴击、Boss Break、SL 与 T2 尚缺。可先读仓内[去标识现场记录](docs/evidence/field-observations.json)及[独立 SQLite 对照](docs/evidence/sqlite-offline-acceptance.json)。

### 推荐阅读路线

| 核心问题 | 看哪里／核实什么 |
|---|---|
| 输入意图会不会被误认作运行结果 | `dev/fgo_automata/turn_plan.py`、`plan_semantics.py`、`chaldea_share.py`，从保存后的计划追踪身份/物理卡及草稿的缺字段 |
| UI 与 CLI 是否可能启动两份控制器 | `dev/fgo_automata/editor_run_panel.py`、`dev/codex_bridge/editor_gateway.py`、`task_bootstrap.py` 到 `dev/fgo_automata/launcher.py`。模拟并发/超时后查原启动请求 |
| 谁能触发输入，如何守住预算 | `dev/codex_bridge/task_service.py`、`task_session.py`、`dev/fgo_automata/device_session.py`、`owned_task_loop.py`。考察可信授权、原 owner 与请求持久化，不把协议代理当设备端 |
| 如何从图到动作再到可消费回执 | `dev/fgo_automata/instance1_s1_vision01.py`、`execution_native_v2.py`、`task_owner_host.py`、`execution_entry_reconcile.py`、`dev/codex_bridge/store.py`。区分点击前帧、传输返回、后帧及实际 COMMIT |
| 数据缺口如何呈现 | [FGO 语义](FGO_MECHANICS.md)、[07 适配器](docs/modules/07-api.md)、[问题/复现方法](KNOWN_ISSUES.md)。注意 pending、unknown、候选、已核实的持久结果各自的含义 |

### 安装、启动及离线复现

使用 [环境配置](ENVIRONMENT_SETUP.md) 的支持解释器，进入 clean checkout 后按 [测试指南](TEST_GUIDE.md) 启动本地入口和最小测试。Windows 图形编辑器代码在 `dev/fgo_automata/plan_editor.py`，界面打开、计划保存、任务启动和游戏执行分别验收。审查此次提交不需要登录游戏、调用模型或有设备。私有原图/SDK 缺失的路径在环境清单单列。遇缺项保留原错误。

一个不依赖游戏的切入点是检查 `dev/fgo_automata/plan_semantics.py` 及 `test_plan_semantics.ContractReviewTests.test_frozen_baseline_semantics_stop_and_ui_template_independence`。用测试目录和解释器按 TEST_GUIDE 运行。另一个是 [SQLite 负例](docs/evidence/sqlite-offline-acceptance.json)，对照 v3 的实际提交返回和下一事务公布时刻。在项目持有人私有归档的 `dev/fgo_automata/evidence/i1-s2-open-review-accept04-20261125/` 可按 `verify_v3.py sqlite-reader-lock` 用临时库和第二个持锁连接复现。该历史验证需归档夹具和与当次相同的安装。公开仓后续首单会把最小可共享测试素材整理到独立实验分支。

### 希望评审者指出的具体问题

- 业务效果跨文件、跨 SQLite 事务和两个进程时，是否有未覆盖的失败点，能从公开结果复现多消费或缺少授权的情况吗？
- 所需权限与物理操作之间是否存在混淆，尤其独立观察、普通 AP、首次查牌与后态核效？反馈请指到公共入口、先决条件及最小无设备用例。
- product 根和 `installations/alice/` 的同名实现、资源版本及跨解释器校验造成多少维护负担？可否在保留版本隔离的前提下减少重复？
- 视觉字段能否可靠区分未知、明确否定、跨帧冲突和源不独立？一个场次切成很多张裁剪图会导致独立样本不足。
- 原父已停、工程余时为零而效果检查点有效时，离线接续的最小新增依赖是什么？请参阅 [P0-01](TASK_BACKLOG.md)。

反馈请写明提交 SHA、相对路径、复现步骤、输入材料性质、实际结果及预期行为。证据中涉及游戏账号或设备身份的字段请留在项目所有者的私有档案。
