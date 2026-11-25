# 首次接管提示词

这份提示属于第一阶段交接，P0-01 离线定位已交付。第二阶段首次启动请用[五角色操作指南](collaboration/README.md)。

请接手 Chaldea-agent 开发交接基线。你在 Antigravity IDE 中负责完整工程的日常编码、调试与集成。独立实验可由 Work 在项目外 worktree 执行，00 审查后决定合并。先识别实际工程根，阅读 AGENTS.md、PROJECT_MASTER.md、PROJECT_OUTLINE.md、ARCHITECTURE.md、HANDOVER.md、CURRENT_STATUS.md、KNOWN_ISSUES.md、FAILED_APPROACHES.md、FGO_MECHANICS.md、TASK_BACKLOG.md、TEST_GUIDE.md、ENVIRONMENT_SETUP.md 和 REVIEW_GUIDE.md。保留原编码风格、冻结计划、旧失败与用户改动。无需恢复历史聊天。

请先记录 `git rev-parse HEAD`、tag 指向、工作树现状及上述文档的版本。开发包没有 .git 时，在正式交付仓从同一标签建立工作分支，按外层清单对照解压件。按环境指南复现可分发的无设备测试，再对照状态表区分真机、历史图、临时账、合成用例和未验证项。基线或必要依赖不符时提交可核实的首个差异，同时完成其他独立项。

**领取 P0-01：已核实御主详情效果至原首入后帧的离线接续。** 目前有珠仅到实例 1 的御主详情检查点，真实 ID 210、Lv.10、装备中。一次单帧只读，完整提交实际返回 1000 ms、凭据公布 1015 ms。旧父已停、余时 0。骑阶单场结算有独立历史，不作本关证据。请从 `codex-handoff-v1.0.1` 的实际 SHA 建 `experiment/P0-01-entry-continuation`。本单只允许在 `Antigravity Work/P0-01-entry-continuation/` 提交去标识的定向测试、必要测试材料与报告。原产品、冻结计划、登记表、历史数据、外部模型调用和现场设备均不在写域。若必须改产品，先用失败工件指出精确文件和首次失败边界，交 00 指定唯一写者。

1. 追踪 V/execution_entry_reconcile.py 的原检查点、B/task_service.py 的 `_verified_entry_receipt`、V/execution_entry_continue.py / V/execution_entry.py 及原 launcher。V、B 对应 dev/fgo_automata、dev/codex_bridge。在临时 SQLite 和隔离设备替身生成一份合法的合成载荷并持久化。新连接读取原检查点，记录其与原操作、原帧、计划、家族、attempt、时钟以及公布凭据的关系。
2. 从原接续入口看能否只走剩余的返回→同一队伍和开始控件→一次已有 AP 入场→第一张自然后帧→停。用明确标成合成的临时授权与范围。先测试父账真实形状为余时 0 的拒绝，再用独立足额夹具覆盖成功分支。返回编队图上若看不到御主 ID，保持空值，保存其与详情、原返回及同队的有效关联。
3. 复用 v3 已有 29 个专项的相关边界，避免重复造读者。至少排查迟提交、丢回复、原调用重复、错队伍、缺字段、过期和父 STOP。不能提前假定有合法 continuation。若原来只能保证“凭据可读取”，明确给出从哪个文件、函数、条件开始无法前进。点击后仍为 Team 的后图不能写为 W1T1。
4. 交付记录基准与提交 SHA、修改路径、依赖、每条命令及退出码、替身动作/费用次数、原 ID 公共读回、公开结果与输入材料出处。验收要求是可信的原入口正／反证，或可独立重现的具体首阻断。不得越界重发查看、补点、续时、开设备、改历史账、伪造游戏成功或申请收费服务。不要推送、合并或开始下个工单。
5. 独立分支提交局部改动，把 commit、差异摘要和报告交给 Codex 00。由 01/06 核接口与归属、04 按相同字节独立复验。00 决定是否集成。
