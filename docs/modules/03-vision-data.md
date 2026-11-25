# 03 · 视觉读者、阶段来源与静态资料

**输入**是原 owner 发布的原图、几何、采集时钟、操作和实体代次，以及特定 producer/reader/资源版本。**输出**是有出处的逐字段候选、证据区域、阈值/诊断与 unknown 原因。06 核来源，01 决定是否能消费。Atlas/Chaldea 的静态 ID、图标和关卡参数只作参照。05 可展示。JP 资料库曾有 15996 关和 345 份阶段。五区 40324 条 Buff 定义中部分图标共用，不能从一个图标定身份。

**代码。** `dev/fgo_automata/{instance1_s1_vision01.py,alice_s1_team_equipment.py,team_preparation_native01.py,native_command_cards03.py,native_np_cards03.py,current_t1_publication01.py,quest_catalog.py}`。模板与发布版本由同级 recognition 目录及 reader 清单定义。根目录和有珠专用安装分别核 producer 与资源。

**差分和实证。** AE1124 在主树和 L01 分开移植，主树六件差异 `a525ecd3…`、L01 前置五补丁后三件增量 `456255dc…`。R2 仍有同帧攻击者矛盾按插入顺序取值及缺像素阶段行错误操作号漏拒。R3 的 core-v5 接受该纠正，1336 项索引 `08294771…` 仅限隔离。原档 `docs/design/2026-11-10-project-acceptance/receipts/{AE1124-03,I1T1-VISION03-R3}/`。合成敌方时序始终缺独立战斗材料。12 张专用历史整图 × 七字段均为 unknown。候选能读并不等于正式登记七字段。

**验法。** 私有原档中从根以 `python -I -B -X utf8 docs/design/2026-11-10-project-acceptance/receipts/I1S2-MASTER-DETAIL03/replay.py` 运行当时已钉住的读者和资源，最终退出 0、8 文件来源。同名目录 final.json。R3 原 `commands/review.py` 参数为一个新输出名，保存增量正反例。用单槽错图、遮星、同帧冲突、替换 Boss、等号处过期测试。避免抬宽全局阈值。下一步由 03/04 按场次划分独立样本，优先首次查牌的物理卡主与可点性。
