# 05 · 原剧本编辑器、监督入口和状态展示

**代码和接口。** 图形界面 `dev/fgo_automata/plan_editor.py`、`editor_document.py`、`editor_run_panel.py`、`editor_task_view.py`，卡序/敌人/状态分别在 card_picker.py、enemy_editor.py、status_editor.py。ChaldeaPanel 与 ScriptPanel 导入计划。保存后经 `editor_service.py` 和 `dev/codex_bridge/editor_gateway.py` 接原 TaskService。原 `launch_editor.cmd` 和根 BAT 用途不同，根默认进入 prepare 流程。依赖原计划、资料目录与 Tk。UI 不创建自己的采集器或游戏输入接口。

**已装与候选。** SH1124 将 CLI 和 UI 共用计划选择，五文件补丁 SHA `ff5a1986ea965d5173e681ea479e4b99fe242df57c4e3af5d7de7b1835c0990c`。04 正式主树直连 18 项、另从正式源做无 docs 安装 49 项，含同任务并发、STOP/过期、普通/冠位/有珠路由，后者部分合成登记、launcher 替身。原档 `dev/fgo_automata/evidence/shared-owner-install04-20261124/`。另 T11-P1 状态摘要、P2 检查点展示（基于 P1）、P3 冠位同槽礼装摘要均为未合入候选，结项比对 editor_task_view.py、party_loadout.py 与原基底。三槽仅在相应冠位策略适用。

**测试及失败。** 原档 `docs/design/2026-11-10-project-acceptance/receipts/T11-P3-05/tests/test_support_summary.py` 依次以 `python -B -X utf8 <脚本> base` 与 `candidate` 对照。`T11-P2-05/tests/test_checkpoint_display.py` 测纯展示。Chaldea 界面 10 项保存日志在 `dev/fgo_automata/evidence/chaldea_bridge_20261111/ui-tests-source-links-final.txt`，首次 Tcl 环境错误保留。普通开始按钮可见、惰性任务已创建或 synthetic 专用 owner-check 阳性均不足以宣称真实设备执行。优先在同一保存版本上查 UI/CLI 拒因是否一致，保留用户编辑及未合入候选。
