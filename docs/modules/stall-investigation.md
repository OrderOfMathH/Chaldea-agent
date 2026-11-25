# 专项 · 核查调试为何停滞

原名“核查 Chaldea 调试停滞”的聊天未能唯一定位。本页基于可定位的原工程材料及 01、04 的书面回执。专项没有独立作者签收。

| 现象 | 首个可证原因及证据 | 当时修订或边界 |
|---|---|---|
| 2026-10-30 助战页没有点击 | 04 原 R0 是只读，首帧采集到可读 2344ms。R0 工具漏 list_generation，故未进入助战分支。原档 docs/SUPPORT_STALL_REVIEW_2026-10-30.md | 为诊断显式传单帧代次后，出现候选分数 0.9852685，附加技能面板。可选行及运行时时钟仍不足 |
| 11/06 进程已启动仍不选助战 | 真实一连接两帧，选择助战、进本及资源消耗均零，严格同行仍 unknown。原档 docs/BBC_BASIC_SUPPORT_RUN02_DIAGNOSIS00_2026-11-06.md | 入口已连。先查 matcher 及候选来源，不能再报“没连上”或改点下一行 |
| 11/25 单次查看返回后停 | 三帧均仍为编队，第三帧发布龄 421 ms，具体现场最后拒绝帧龄未知。原档 E/i1-s2-live01-20261125/receipt.json | 原归档冷进程中静态识别库首次创建耗时约 2 s，移到首帧前。预载完成仍等新证据，无补点。04 三轮离线只说明同图可及时判为仍是 Team |
| 父任务只读核效也卡住 | 只剩 4000 ms，设备采图要求至少留 5000 ms。语义路径还重复建库，随后发现真实 SQLite 读锁可拖延 COMMIT。原档 E/i1-s2-open-review-accept04-20261125/{REPORT-r1.md,REPORT-v3.md} | 原已获单次时间加额在 04 接受后由 01 办理。v3 一次观察后已衡量完整提交和公布。当前父余 0 |

E/ 为原档 dev/fgo_automata/evidence/。检查顺序是原 plan/请求→owner 是否实际生成→是否真的 capture→候选/拒因→读取、最终消费与释放。产品接点为 `task_owner_host.py`、`owned_task_loop.py`、`execution_entry_reconcile.py`、`device_session.py`。原 04 父核效脚本 `verify_v3.py sqlite-reader-lock` 从临时 SQLite 复现已修的时间边界。新工单如见一次输入无马上切页，请读原 native return 和自然后帧，逐层测量真实阻断，禁止用补点、额外预算或抬高帧龄来“恢复”。
