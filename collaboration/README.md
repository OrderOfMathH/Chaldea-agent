# 第二阶段操作指南

**先启动 Antigravity Planner，给 P0-01 提交修订方案。** 旧实验已完成定位，首轮业务目标是从已核实的御主详情，经原入口返回同队、普通入场一次、记录首张自然后帧并停止。当前检查点的技术方案在第一轮审查被退回。协作规则已可使用；功能开发由 Coordinator 在计划获批后领取。

## 首次打开哪些窗口

同级目录以开有 `chaldea-work` 的目录为起点。`chaldea-wt/phase2-control` 是统一的文件交接工作区，`chaldea-work` 是已有实验检出。先将当前协作分支或本 PR 打开，再找下列文件。原 `Chaldea-agent` 保留为历史证据和现场安装，原 Work 目录提供入口。

| 平台、角色 | 打开的位置 | 第一条消息或操作 |
|---|---|---|
| **Antigravity Work · Planner** | 打开 `chaldea-wt/phase2-control`，按需只读 `chaldea-work` 的实验报告 | 使用 [Planner 系统提示及首次启动词](roles/planner.md)。先看[试点任务](tasks/P0-01.md)和[首轮退回](reviews/P0-01-plan-r0.json)，提交修订计划。 |
| **Antigravity IDE · Coordinator** | 同一个控制工作区，独立协调对话 | 使用 [Coordinator 系统提示及首次启动词](roles/coordinator.md)。先读登记表，核旧 T1-E 的负责人和差异；等 00 的决定。此角色是登记表唯一日常写者。 |
| **Codex · Plan Reviewer** | 复用原“00 项目总纲与统筹”，读控制工作区 | 收到新计划版本后使用[方案审查提示词](roles/plan-reviewer.md)。结果按计划文件内容摘要签收。 |
| **Antigravity IDE 或 Work · Dev** | Coordinator 交付的独立 worktree，试点优先复用 `chaldea-wt/T1-E-RESUME` | 开发者系统词和 [IDE、Work 各自启动词](roles/dev.md) 在同一文件。只有明确领取者开始写；Work 实验与 IDE 集成分别有写域。 |
| **Codex · Reviewer** | 00 切换到独立代码审查上下文，以独立只读检出或 `review/*` 检出候选提交 | 使用[代码审查提示词](roles/reviewer.md)，按需借原 04 独立复验。把结论交 Coordinator。 |

五个角色可以用各自对话的首条消息建立；平台若无系统提示框，粘贴同一文件即可。00 可在原对话中先后承担两种审查，分开保存两份决定。第一次只需要 Planner 和 Coordinator，后面的窗口按依赖打开。模型使用平台实际可用的型号；不要求 Claude 或特定付费服务。用户决定是否恢复 Dots。

## 每次怎样交接

1. 在控制工作区执行 `py -3 collaboration/board.py status`，按编号定位任务、状态、最后负责人。使用 `py -3 collaboration/board.py check` 校验记录及引用。状态表是工程任务的唯一索引；FGO 正式任务账仍由原运行时持有。
2. 每次传递四样资料：任务号、控制分支或 PR、对应计划摘要或候选 commit、要读取的相对文件。文件在各自分支时附 `git show <commit>:<path>` 定位。没有自动收件时由用户或 Coordinator 转发这四项。正文不需要重复携带聊天或仓库。
3. Planner 写计划，00 单独写方案决定，Dev 写提交和报告，00/04 写验收；Coordinator 收原件、更新登记表、提交 Git。验收通过才发起合并。实际指令、退修、恢复及 Git 操作在[工作流](WORKFLOW.md)；预算、证据和场次边界见[资源政策](RESOURCE_POLICY.md)。
4. 新成员用[任务书](templates/TASK.md)、[方案](templates/PLAN.md)、[方案审查](templates/PLAN_REVIEW.md)、[开发报告](templates/DEV_REPORT.md)、[代码审查](templates/CODE_REVIEW.md)按同一编号归档。跨平台接口的[实际核验](CAPABILITIES.md)和[历史工单索引](decisions/phase2.md)用于判断要不要重新执行既有工作。
