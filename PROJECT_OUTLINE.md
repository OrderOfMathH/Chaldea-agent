# 模块、交付责任及进度

下列说明按本次开发交接版本和相应证据范围编写。新工程师可从对应模块页找到源码、调用方、验证方法、变更和断点。原工作区历史 Git 根提交未知。交接仓的衍生基线由交付 tag 指向，不能反推每次历史改动的 commit。

| 模块 | 现有成果 | 当前验收边界 |
|---|---|---|
| [00 总协调](docs/modules/00-coordination.md) | 阶段图、原件复核、写域与验收安排 | 合并与发布归 00 |
| [01 本地执行](docs/modules/01-runtime.md) | 默认宿主、MuMu 采集、受限派发、正式检查点 | 详情核效实机通过，返回及首入未实证 |
| [02 剧本](docs/modules/02-plans.md) | 固定成员、目标、卡组、分支、Chaldea 导入 | 计划保存和受限执行分别验 |
| [03 视觉与数据](docs/modules/03-vision-data.md) | 分阶段读者、资料索引、同帧身份校验 | 专用七字段缺独立现场接受 |
| [04 独立验收](docs/modules/04-acceptance.md) | 负例、归档真图回放、公开入口及真实提交计时 | 离线 A 附对象和范围，实机另外记 |
| [05 编辑器](docs/modules/05-editor.md) | 原 Tk 编辑器、保存快照、与 CLI 共用路由 | 普通与专用启动各有条件 |
| [06 任务与连接](docs/modules/06-control.md) | TaskService / SQLite / SessionHost / 受限 CLI 和 MCP | 读状态及启动设备有不同的能力边界 |
| [07 API](docs/modules/07-api.md) | 结构化决策适配器、隔离验证、历史审查 | 禁止用旧许可发外部请求。状态来源仍有缺口 |
| [08 协作](docs/modules/08-antigravity.md) | 有界任务、回执、故障恢复、隔离组合 | 实装和独验由原产品写者与 04 核实 |
| [逆向 01 BBC](docs/modules/reverse-bbc.md) | 静态调用路径、操作和效果的分层历史 | 可分发部分为技术结论 |
| [逆向 02 Chaldea](docs/modules/reverse-chaldea.md) | 计算器共享合同、静态资料、攻击记录映射 | 分享预期不代表实际伤害 |
| [助战专项](docs/modules/support-debug.md) | 严格同行、刷新锚点、选人后编队匹配 | 旧 S1 与后续重启后 Team 跨窗因果未知 |
| [调试停滞核查](docs/modules/stall-investigation.md) | 分离未启动、字段 unknown、过期、真实提交超时 | 现场最新仅详情核效 |
| [基础周回及专项研究](docs/modules/special-evidence.md) | 骑阶单场、Mash/Maa/FSR 等专项与恢复研究 | 各路线独立，不推广到高难整场 |

各职能已从分散的 Codex 主开发转为领域审查。下一阶段优先组织 IDE 接手项目根和交接基线，Work 领取有独立写域的实验，00 控制接纳、回归及合并。
