# Chaldea-agent

[第二阶段研发入口：五个角色、首次启动提示词与 P0-01 任务状态](collaboration/README.md)

Chaldea-agent 把 FGO 剧本、画面与操作回执接在一起，让 Codex 能通过 FGO Automata 观察游戏、决定下一步、验证动作效果，并在失败时从原操作对账。FGO Automata 是本工程中的独立程序。审查和基础测试可以只用 Windows、Python 和合成数据完成。

**本版是第一阶段开发交接版，标签为 `codex-handoff-v1.0.1`。** 在骑阶戴冠战已有真实八技能、双宝具、绿卡与单场结算记录，下载中断期间玩家手动介入。有珠实例已分段实测助战和编队。最近一次在零点击的单帧窗口里确认御主礼装 210、Lv.10 已装备。从实际采集到完整结果提交为 1000 ms，结果凭据公布为 1015 ms。该场次的返回编队、入场、完整 T1、SL 与 T2 仍待实测。[有珠与骑阶实测摘要](docs/evidence/field-observations.json) · [隔离验收正反例](docs/evidence/sqlite-offline-acceptance.json) · [详细状态](CURRENT_STATUS.md)

## 从干净副本开始

从项目根目录打开 Windows PowerShell，准备 Python 3.10 x64 与 Git。以下命令创建项目本地 Python 环境并运行离线验收。仅在需要首次安装依赖时访问软件包源。开发用合成任务在临时目录运行。

```powershell
.\setup-local.ps1
.\dev\fgo_automata\.venv-vision\Scripts\python.exe -B -X utf8 tools\offline_acceptance.py
```

仿真结果中的 `synthetic_T1_passed` 属于合成执行器。实机任务需要有权使用的游戏资源、对应 MuMu 环境、新鲜画面、明确的设备/预算授权及可核回执。测试范围、可选本地资源和依赖安装见 [环境配置](ENVIRONMENT_SETUP.md) 与 [测试指南](TEST_GUIDE.md)。原有珠运行账已停止，干净仓不携带用户任务、令牌或设备身份。

## 源码导航

| 路径 | 审查重点 |
|---|---|
| `dev/fgo_automata/` | 剧本导入与编辑、当前帧观察、设备会话、执行与效果核验。先看 `turn_plan.py`、`device_session.py`、`task_owner_host.py` 和 `execution_entry_reconcile.py`。 |
| `dev/codex_bridge/` | 任务的公共 CLI、MCP、会话与账。由 `task_cli.py` 及 `task_service.py` 追踪一次已授权请求。 |
| `installations/alice/` | 有珠专用部署的源代码视图。视觉资源和来源受分发许可限制，准确状态见环境及交接说明。 |
| `dev/api07/`、`scripts/` | 可选 API 适配器和受控开发委派。离线测试无需密钥。 |
| `docs/evidence/`、`docs/modules/` | 经筛选实测字段、原始回执摘要与各模块交接。内部图像、账及第三方研究另由资料持有人保存。 |

首次审查请读 [外部开发者指南](EXTERNAL_REVIEW_GUIDE.md)，接管开发请读 [交接说明](HANDOVER.md)。[架构](ARCHITECTURE.md)、[已知问题](KNOWN_ISSUES.md)、[失败方案](FAILED_APPROACHES.md) 与 [待办任务](TASK_BACKLOG.md) 共同界定下一步。主力开发由 Antigravity IDE 进行，Work 领取独立工单，Codex 00 负责合入与最终验收。仓库按字节保存固定计划及识别器引用，检出时保留原换行。
