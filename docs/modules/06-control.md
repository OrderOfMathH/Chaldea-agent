# 06 · TaskService、授予范围、连接与持久账

**执行边界。** `dev/codex_bridge/task_service.py` 创建/查询原任务。`task_bootstrap.request_owner` 负责唯一启动。`task_session.SessionHost`、`task_runs.py`、`store.py`、`entry_trial06.py` 维护原请求、家族、一次 native intent 与后效检查点。原任务 MCP `task_server.py` 与桥 `server.py` 的状态/停机能力不同，模型/API 决策适配器和真正设备 owner 又是两层。预览、工具列表、synthetic 状态均不得记为现场派发。

**变更与接口。** S0 独立观察、S1 严格选人、current_entry 的真实来源分别绑定可信 operator、计划、目标、scope 和预算。同引用换请求号应回到原任务。撤回后仅对账。正式父效果从 `_verified_entry_receipt` 读取。首查牌 child 首叶返回即 pause，六槽后态是新的独立只读范围。普通 AP 和这两种限定授权曾有交叉错收，原 46 路径隔离合装仅根 current_entry_grant.py 由 `e7c4af63…`→`a8fca194…`。04 同版 5 种引用查无普通许可，合法普通 AP 正例与只读后态保留。原档 `dev/fgo_automata/evidence/i1-post-ap-accept04-20261125/receipt.json`。

**测试。** 原档 `python -I -B -X utf8 dev/codex_bridge/evidence/i1-entry-registration06-20261124/check_s2_open_time.py` 在临时父账校验同批唯一、CAS 及拒绝。同目录 `s2-open-time-01.json`。历史 `dev/api07/mcp_stdio_candidate/test_stdio.py smoke3 test_four_tools_and_one_extra` 走真实 stdio 进程、模拟任务，不证明当前根的七工具已加候选四项。两个 30/60 秒范围不能拼接。父账余 4000 ms 时不能通过要求 5 秒的采图守卫。时长可受独立许可追加，不能增输入。结项时父余 0，已释放。下一工单查 P0-01 该检查点与获准后续目标的实际接点。
