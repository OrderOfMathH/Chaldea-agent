# 下一阶段开发队列

第二阶段池中的优先任务为 P0-01 已核详情到首入后帧。实际领取、退修及合并状态统一见[协作登记表](collaboration/TASK_REGISTRY.json)。

本表是结项后领取的任务。当前交付不启动功能开发或现场操作。有珠 T1 为产品主线。每项在实际领取时附 tag 解析的基准提交、唯一写域、材料许可与分支，不把尚未发行的候选混入根树。

| ID、当前问题及目标 | 涉及模块与源码 | 建议路线、已试方案及不再重复的做法 | 具体验收与推荐负责方 |
|---|---|---|---|
| **P0-01 接续详情到首入后帧**。现场只有已核原查看效果，跨停点后如何履行剩余业务未验。目标是定位原公开接续第一处真实阻断 | 01/06/04。V/execution_entry_reconcile.py、execution_entry_continue.py、execution_entry.py、owned_task_loop.py，B/task_service.py、entry_trial06.py | 先在临时库独立持久化同一 v3 形状的合成检查点，重开并只读原父、原操作。走正式入口尝试已有返回→六槽/唯一助战→普通 AP→一张自然后图。复用 08 的 29 个边界及同队/错队夹具，不重写执行器，不再点打开，不伪造父预算或生产登记 | 正例能逐步给出业务回执或首个具体拒因。覆盖错队、未知装备、丢回包、迟交、已耗尽父账，拒绝用例零额外动作。仅替身环境，公开成功次数和费用逐项可重查。IDE 主办，06/01 顾问，04 独验，00 收口 |
| **P0-02 干净环境与资源依赖**。离开原机后部分模块需要授权图像或 SDK。目标是定位实际运行/测试所需的最小依赖 | 03/05/08，V/recognition、catalog、launcher.py、plan_editor.py，环境与分发清单 | 在空工作区跑交付声明集合，追踪实际 import/资源读取，逐项区分可分发、另装和只能由持有人跑。勿复制整份虚拟环境、用户缓存或整个参考程序 | 提供从解压到安全启动的命令、失败项与本地资源来源，移走原目录后仍可重做已接受的无设备测试。IDE + 03 |
| **P0-03 实际技能效果来源**。空操作表自填编号曾使隔离谓词通过。目标是确认生产者与 Store 是否有独立绑定 | 01/06/07，V/execution_results.py、execution_owned_runtime.py，B/store.py、observation_contract.py | 从已返回的同一技能、同帧/event/attempt 核对原 action。保留旧空表、错事件、跨任务和重复绑定对照，不再认两个相同输入字段为来源 | 一条原生产者链 + 拒绝对照在临时原库可回读，execution_eligible 的范围有独立结论。Work 准备最小重现，IDE 集成，04 复核 |
| **P1-01 首次查牌与独立后态**。精确 child、首叶和六槽后态各有隔离结果，现场未贯通 | 01/03/06。V/native_command_cards03.py、alice_inspect_post01.py，B/task_bootstrap.py、entry_trial06.py | 以已核同场 entry 后帧、独立真实授权和可用家族预算为前提。查牌一叶返回后暂停，独立零输入后态读者关联原操作。禁用旧三人模型、单叶后免费后帧或无预算第 4 次输入 | 可复现两个 parent 类型、重复/错父/错权/丢回复/未知卡主/1500与1501。实机另立阶段。IDE + 06，由 04 验 |
| **P1-02 原有珠 T1 正常闭环**。七字段、十动作及完成结果缺同场证据 | 02/03/01。V/plans、plan_semantics.py、execution_native_v2.py、current_t1_publication01.py | 按冻结顺序恢复原帧、角色及物理卡，换人再核实际前排。不得以基础卡包、计划概率或示范视频代替实际打击 | 十动作和三张不同物理卡均有前后态，三次真实暴击、Extra 结束、同一唯一 Boss 首 Break、T2 首帧零输入。任何未知保留。IDE 主编，03/04 对证 |
| **P1-03 SL、缺卡及重新进本**。已有受监督样例，缺本计划原生负例→恢复→继续 | 01/02/03。V/critical_close.py、execution_t1_recovery.py、quest_reentry.py | 先验可靠未暴击／完成后未 Break 与最早关闭截止，再核同尝试的关开、回原状态、已用技、Boss、真实牌组和游标。避免重复已用技、把崩溃重启等同 SL、假定可见 MISS 前就能判断 | 分别验成功、不完整、迟到和丢回复。原成本保留，确证无法及时恢复时明确停止。Work 做时序实验，IDE 接入，04 独验 |
| **P2-01 识别泛化及过渡页**。历史样本同源重叠，人物新立绘、卡面加成、遮挡会误判 | 03/04。V/recognition、instance1_s1_vision01.py、native_np_cards03.py | 按场次划分独立样本，单列缺失覆盖。关注同槽换敌、同帧卡色矛盾、返回时仍变暗及同场实体替换。不用派生剪图虚增独立样本 | 逐字段给标注口径、分母、错判及弃权，留一场未参与开发的验证。没有样本的格子标未验。Work + 03 |
| **P2-02 端到端时限与竞争**。单帧 1000 ms 不能代表所有机器、窗口、SQLite 负载 | 01/06/04。V/device_session.py、execution_entry_reconcile.py、B/store.py | 冷/热、等待写锁、提交回包、公布分列。复用实际读锁反例。不可从 published 或 verified 重新计时，也不要用 1500ms 时限覆盖基础计划另一时限 | 同一单调域记录 capture→可读→识别→完整提交→公布，列样本量和超时。保持 1500 可用/1501 不可消费，重复不双发。Work 实验，IDE 集成 |
| **P3-01 编辑器交接与审查显示**。原 UI 有保存、启动和 STOP，显示仍需区分候选、实测、缺字段及资源 | 05/02/06。V/plan_editor.py、editor_run_panel.py、editor_task_view.py、B/editor_gateway.py | 沿同一保存快照和 TaskService。保留 18 项正式路由和 49 项无 docs 安装的测试。不要新建控制器或让按钮后台另开 owner | 仔细更改后能重载、复现拒因及真实状态，CLI/UI 并发只请求一 owner。IDE + 05 |
| **P3-02 其他高难与结构化计算**。FSR、迦摩、大菩萨及真实分享与攻击明细配对不足 | 02/03/05。V/quest_catalog.py、chaldea_share.py、chaldea_workflow.py | 依据同版本分享、阶段、目标、攻击序号、掷值配对。用 FSR 指定受击/退场、迦摩解除、大菩萨 MISS 分场验。保留原 Chaldea 计算器，不从分享推演现场 | 每一条件都有原来源及独立验收，缺 AP/结果/退出时机时分列未知。先做一个案例。Work 做样例，IDE 接入 |

V/ 为 `dev/fgo_automata/`，B/ 为 `dev/codex_bridge/`。P0-02 是接管时立即可做的环境首检。P0-01 是交接后的**首个实质开发工单**，详细提示见 [首次接管提示词](ANTIGRAVITY_START_PROMPT.md)。
