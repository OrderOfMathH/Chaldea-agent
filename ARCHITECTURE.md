# 系统结构与执行边界

```mermaid
flowchart TD
  EDIT[05 编辑器 / 02 导入] --> PLAN[保存且审阅的计划]
  PLAN --> SERVICE[06 TaskService / 家族账]
  CLI[受监督 CLI] --> SERVICE
  SERVICE --> OWNER[request_owner / launcher / 01 唯一宿主]
  OWNER --> DEVICE[DeviceSession / MuMu]
  DEVICE --> FRAME[原帧及采集起点]
  FRAME --> READER[03 阶段读者 / 原图和实体绑定]
  READER --> CHECK[当前操作、允许分支和时限]
  CHECK --> ACTION[01 原生步骤或只读核效]
  ACTION --> STORE[操作日志 / SQLite 效果检查点]
  STORE --> SERVICE
  SERVICE --> VIEW[MCP 状态 / STOP / 05 展示]
```

### 输入、控制和设备

| 层 | 实际接点 | 应检查的接口合同 |
|---|---|---|
| 输入 | `dev/fgo_automata/{turn_plan.py,script_input.py,chaldea_share.py,plan_semantics.py}` | schema、修订、来源及人工确认。初始 member 身份与当前站位分开 |
| UI | `plan_editor.py`、`editor_run_panel.py`、`editor_service.py`，再到 `dev/codex_bridge/editor_gateway.py` | 同一保存快照交给监督流程。任务状态与按钮显示分别核对 |
| 注册与启动 | `dev/codex_bridge/{task_service.py,task_cli.py,task_bootstrap.py,task_session.py}` | 正式计划和可信授权，家族预算、request_id、唯一启动与归属。SessionHost 持有本次宿主 |
| 实际 owner | `dev/fgo_automata/{launcher.py,task_owner_host.py,owned_task_loop.py,device_session.py}` | 正式 claim→原生帧→时钟／租约复核→有限输入或只读。生命周期另有明确授权 |
| 识别 | `instance1_s1_vision01.py`、`alice_s1_team_equipment.py`、`team_preparation_native01.py`、`native_command_cards03.py`、`current_t1_publication01.py` | 指定 producer、reader、资源和原图，phase 不同字段不得串用。可见外观未必证明当前可点 |
| 动作与恢复 | `execution_entry.py`、`execution_native_v2.py`、`execution_t1_recovery.py`、`quest_reentry.py` | 绑定票、原动作 returned、下一帧效果及单次提交。错误/丢回复先按原 ID 对账 |
| 效果 | `execution_entry_reconcile.py`，`dev/codex_bridge/{store.py,task_service.py}` | `review_selection` 产语义审阅。`commit_selection` 完整载荷提交。`_verified_entry_receipt` 供后续正式消费者取原凭据 |
| 受限对外接口 | `dev/codex_bridge/{server.py,task_server.py}`、`dev/api07/decision_adapter.py` | 固定计划和持久任务工具有不同语义，读取 monitor 不会采图。真正设备输入归本地宿主 |

表中未带目录的生产模块在 `dev/fgo_automata/`。有珠专用发行另有 `installations/alice/`。基础、冠位或独立单帧的路由以具体 scope 为准。专包内同名模块与根副本可能不同。首入工程的公共 30 件已经正式安装，另 21 个专包路径属于当次联合候选。基础设备测试不能自动给专用 producer 做注册。

### 读一笔动作

1. 任务账记录计划修订、家族、单次动作与资源范围。重新提交同一请求只核对已产生的事实。
2. 唯一 owner 在当前场景、正确设备会话和有效窗口取得原生帧。原生返回说明命令返回。实际游戏效果另取相邻或经允许的后帧。
3. 图像要能归到这次尝试、操作、原时钟、实体和发布版本。有珠时限从 `capture_started` 起算，到使用该证据的实际边界。等待识别、SQLite 写锁及提交都可能跨线。
4. 详情核效 v3 在第一次事务保存完整且能回读的载荷。原持有者实际看到 FULL COMMIT 返回≤1500 ms 后，第二笔事务才能公布对应凭据。迟返回、响应丢失或公布中断时只留下可核对材料，下游不得认成功。返回时间与凭据公布时间分别报告。
5. 停止时写清 STOP、锁释放、已预留时间和实际动作。新范围不会清理历史动作或自动退款。审核者应能用新的只读连接核对同一回执和事件数。

复核用例和数字见 [实际状态](CURRENT_STATUS.md) 与 [04 验收说明](docs/modules/04-acceptance.md)。
