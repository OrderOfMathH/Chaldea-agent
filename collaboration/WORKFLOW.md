# 五角色流程、分支及退修

项目负责人拥有最终决策权。Antigravity 提方案、协调人力、开发与日常集成。Codex 00 独立审方案、审代码、保留技术否决及最终技术验收。原 01 核 Automata 核心，02 核剧本与识别逻辑，03 核数据与接口，04 负责独立测试，05 核 UI 交互，06 核连接与输入，07 核 API、费用与安全，08 维护平台交接；逆向 01 BBC 与逆向 02 Chaldea 提供领域咨询。各自保留既有知识。仅当 Antigravity 已提交具体失败和尝试记录时，00 可向负责人申请 Codex 专项攻坚；由其他审查者或 04 独立验证该部分。

| 状态 | 产生事实与下一手 |
|---|---|
| BACKLOG → PLANNING | Coordinator 查同号任务、已有分支/提交、写域及未提交修改。Planner 认领。外部专家建议先列入池，由用户与 00 评估。 |
| PLANNING → PLAN_REVIEW → READY | Planner 交带内容摘要的计划。00 写独立决定 APPROVED、CHANGES_REQUIRED 或 BLOCKED。重大架构、战斗、实机控制、SL、识别、资源开销必须审。已批准范围内普通工作可引用匹配的既有 APPROVED 记录，从 PLANNING 直接进 READY。 |
| READY → IN_PROGRESS | Coordinator 唯一派发，记录收件或领取证据、base、branch、唯一写者和写域。同一阶段没有收到回执时只查原任务。 |
| IN_PROGRESS → CODE_REVIEW | Dev 交 Git commit、相对基准的 diff、实跑命令、退出码、证据、已知限制、资源及恢复点。Coordinator 记录提交。 |
| CODE_REVIEW → VERIFIED | 00 独立核证该 commit，结论 PASS、CHANGES_REQUIRED、BLOCKED、NOT_VERIFIED。仅 PASS 进入 VERIFIED；NOT_VERIFIED 等补证，禁止合并。 |
| VERIFIED → MERGED | Coordinator 取得匹配最后受审 SHA 的 PASS，PR 以 develop 为目标。合并者记录真实合并提交和 PR；升 main 另经阶段验收。 |
| CHANGES_REQUIRED / BLOCKED / PAUSED / CANCELLED | 写原因、缺什么、谁处理和如何恢复。修改设计回 PLANNING；已批准范围内的代码整改回 IN_PROGRESS。安全暂停后须有新证据/授权再续。CANCELLED 保留历史。 |

登记器用法：`py -3 collaboration/board.py move P0-01 --from CHANGES_REQUIRED --to PLANNING --owner Planner --evidence collaboration/tasks/P0-01.md --change "已接收退回；补充受信子目标绑定设计"`。只在真实交接发生后运行。提交方案用 `--evidence collaboration/plans/<file>.md`；方案决定与代码决定按模板制作一个 JSON，转换状态时以它为 evidence。提交代码审查附 `--revision <候选40位SHA>`。程序检查来源文件、方案内容摘要、候选 SHA、角色及状态次序；角色身份由分支作者/审查对话、Git 权限和独立核验确认。登记器不负责鉴权或提交 Git。写入后执行 check、查看 diff 再提交。每项任务的状态取最后一条事件。暂停记录附恢复到哪一步；正文与 JSON 冲突时先处理差异。

**退修上限。** 对同一问题记录稳定的 issue 编号、初次退回和每轮实质变化。初退后连续两轮整改仍失败，落 PAUSED 上报用户与 00。发现零进展或无新增证据可提前暂停。相同 commit 不得重复发起正式代码审查；补齐原证据时沿同一审查记录追加，写明新环境/新事实。测试的输入、代码、环境与待证主张都未变化时引用旧日志。变更路线、写域或验收条件回到方案审查。若拟调整资源/循环限制，附理由请负责人决定。

## Git 实施

远程是私有仓 `OrderOfMathH/Chaldea-agent`。`main` 是稳定发布线，`develop` 是集成线；目前同指第一阶段交接，功能状态以证据为准。常规使用 `feature/<ID>-…`、`fix/<ID>-…`、`experiment/<ID>-…`、`review/<ID>-…`，按需创建。保留现有 `ticket/T1-…`；试点 E 已有 worktree，确认无人并写后复用。官方 Git 地址使用单独名为 `github` 的 remote；本机旧 `origin` 指临时 bundle，保留原配置。能读取 GitHub 的 Codex 连接器与终端 git 凭据是两条路径。

在有正常 GitHub 登录的终端，先 `git fetch github`，用 `git worktree list`、`git status --short --branch`、`git branch --contains <base>` 确认本地实际状态；新任务用 `git worktree add -b feature/<ID> ../chaldea-wt/<ID> <approved-base>`。Reviewer 可用 `git worktree add --detach ../chaldea-wt/review-<ID> <candidate>`，核 `git diff --name-status <base>...<candidate>` 及 `git diff <base>...<candidate>`。先检查候选分支是否含未批准的父提交。需 P0-01 历史实验时，使用已有本地 b36ecdf 检出；提交 PR 时明确哪些属于原六份实验，必要时把产品差异移植到 develop 新分支再次签同版。

只推送命名工作分支，优先开 Draft PR，填仓库 PR 模板、测试命令、旧失败和证据等级。发布前审 PR 最后 head，发生变化返回 CODE_REVIEW。禁止强推、删历史、清理他人工作区、推私有证据、自动合并或改仓库可见性。项目流程与 GitHub 服务器分支保护分开；本轮不修改管理设置。用户的本地变动保留在原分支，回滚已并变化使用新的 revert 提交再审。
