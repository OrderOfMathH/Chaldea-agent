# 01 · FGO Automata 唯一本地执行器

**入口与依赖。** `dev/fgo_automata/launcher.py` → `task_owner_host.py` → `owned_task_loop.py`。设备由 `execution_owner.DeviceLease` 与 `device_session.DeviceSession` 控制。02 交冻结计划，06 交可信 task/scope 和家族账，03 交带来源的帧与阶段读者。05/CLI 调同一 owner。01 独占实际派发、释放与原操作核效。

**核心调用。** `execution_service.GeneralPlanService` 载入计划。`execution_owned_runtime.OwnedRuntime` 与 `execution_native_v2` 管当前步骤。入口还原由 `execution_entry.py` 和 `quest_reentry.ReentrySession` 管理。父任务静止后的只读观察用 `task_owner_host.capture_entry_poststate`。`execution_entry_reconcile.review_selection/commit_selection` 将结果落原检查点。调用者用原 ID 重查实际持久状态。没有确证时不再派发。

**接受范围与差异。** 11/24 骑阶同场有八技能、双宝具、绿卡和结算，中间有人工处理下载。11/25 有珠仅到详情确认。S2 原根 30 件中预载只改 `owned_task_loop.py`（`cb9e60dd…`→`df794b4b…`）。父核效 r1→v3 改 `execution_entry_reconcile.py` 与 `task_owner_host.py`。上一版 r1 实际 COMMIT 超期仍出现成功，v3 提交回包丢失只留私有材料。产品 SHA、现场结果和版本边界见 [状态表](../../CURRENT_STATUS.md)。原根无完整项目 commit，不能补造基底。

**复验。** 私有原档 `dev/fgo_automata/evidence/i1-s2-open-review-accept04-20261125/` 的 `verify_v3.py sqlite-reader-lock`，按当届解释器 `python -I -B -X utf8` 在临时库回放。04 真读锁 2159 ms，公开回执空。正常归档提交 729 ms。形式不同的现场实证见 `i1-s2-open-review-live01-20261125/REPORT.md`。下一步由 IDE 做 [P0-01](../../TASK_BACKLOG.md)，01 核查原返回、首入和后帧。没有当前有珠自动 SL 或完成 T1 的验收。
