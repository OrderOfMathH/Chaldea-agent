# 有珠冻结打法与通用机制

**原稿与运行目标**位于 `dev/fgo_automata/plans/alice-max-t1-test-1.0.json`（SHA-256 `d78d065d224f5e471be220a6a82ef05586fab8a840c9cf80461e35b2b4fc3b38`）和 `alice-max-t1-independent-test-20261029.json`（同目录，SHA-256 `ca54cfe5fec1f8ee16a43a3e97162b4d26ebff031900471889e7d4070bd7873c`）。副本 revision 1，仅文档 ID 和标题不同。本次重新核对两个文件摘要。UI 的同名衍生模板另计。所有动作均为打法定义，下文的实际完成度以[状态表](CURRENT_STATUS.md)为准。

| 初始槽 | 稳定角色 | JP 静态 ID | 约束 |
|---:|---|---|---|
| 1 | 蛇女房 | 605200 | 先对有珠施技，之后与初始 6 换位 |
| 2 | 久远寺有珠 | 505500 | 自有输出手。QAB/BAA 为她的实际卡 |
| 3 | Kazuradrop／藤蔓 | 1001800 | 常规技能 1，SL 备选技能 2 |
| 4 | 幼体／提亚马特 | 205400 | 唯一 SUPPORT，弓阶、NP5、主技 10/10/10、9402100 满破。等级、好友与灵基任意 |
| 5 | 领主洛格雷斯 | 106500 | 后排 |
| 6 | 终结的伊丽莎白／仇龙娘 | 1102200 | 换人后在前排，正常十动作内用技 2→3→1 |

**原十个动作。** 先查看五卡，确认可组成有珠 QAB 或 BAA。①②③ 蛇女房 3→2→1，目标有珠。④ 御主礼装 210 Lv.10 的技能 3，交换初始 1 与 6。⑤ 伊丽莎白 2，无单体选人。⑥ 伊丽莎白 3 给有珠。⑦ 伊丽莎白 1。⑧⑨ 有珠 1→2。⑩ 藤蔓 1。无显式单体目标的动作按真实弹窗及动作合同确认，无额外选敌/自爆/宝具点击。全程分别记录稳定 member、当前实际前排位置、当次目标、原操作和后态。

**选择与结果。** 再核技能后的卡主、牌色、可点性、实体及已选前缀。QAB 优先。BAA 的 A 必须对应两张不同物理卡。三张普通卡须逐卡实际暴击。概率、预期伤害及训练标签不能满足条件。整套攻击和出现的 Extra 结束后还要证明同一唯一 Boss 的首次 Break。敌人换波、同槽换敌、同一张卡的颜色矛盾均应放弃关联。成功后只观察 T2 首帧实际前排，预期提亚马特／有珠／藤蔓，T2 输入零。

**缺卡、SL 和重新进本。** 能确认两组都凑不齐时走原撤退重进。牌面未知则保留原操作，待可验证的新帧或停止。有明确未暴击或整套结束未 Break 时，在当前技能状态尝试允许的组，然后按策略依次用有珠 3、藤蔓 2。SL 技能的使用与关闭/重启次数分别记。受控关闭后须用原会话或正式续接绑定同一关卡、回合、Boss、实际可选卡、已用技能和游标。已生效技能不重发。可用组和 SL 技能耗尽再撤退。长期计划允许刷新/重入的策略并不改变单窗的工程时间、输入与 AP 限额。

### 关键实现和适用条件

下表的 `V/` 为 `dev/fgo_automata/`，`E/` 为其受限历史 `evidence/`。

| 主题 | 源码／资料 | 已有验证与使用限制 |
|---|---|---|
| MuMu 和状态 | `V/device_session.py`、`owned_native_capture.py`、`owned_task_loop.py` | E/i1-s2-live01-20261125 有原帧和唯一输入。核设备会话、显示与单调时钟。页面变暗、资源下载、过渡或遮挡保留未知，正式当前状态靠新帧 |
| 助战 | `V/instance1_s1_vision01.py`、`support_s1_host01.py` | 同一完整行绑定角色/职阶/主技/NP/礼装及同条满破星、列表代次、可点矩形。跨行、附加技能、错代和半行均不能出票。E/i1-s1-accept04-20261124、E/i1-s1-live01-20261124 |
| 编队和御主装备 | `V/alice_s1_team_equipment.py`、`team_master_surface03_v1.py`、`execution_entry_reconcile.py` | Team 的同槽礼装按 +SUPPORT 后的图条定位。模板匹配分数 <0.88 直接 unknown，满破星另从匹配区域右下取证。该阈值只用于指定 JP 图条。衣服详情读编号、等级、装备中和同帧控件，单独判定三个业务字段。E/i1-team-frame-review04-20261125、E/i1-s2-open-review-live01-20261125 |
| 指令卡与技能 | `V/native_command_cards03.py`、`native_skill_state03.py`、`execution_native_v2.py` | 有珠用六槽身份投影、五个物理卡实体和可点性。基础骑阶曾实证具体技能和出卡。专用历史牌图可读 A/A/Q/B/Q，归属或可点性不足时不消费。E/i1-reviewed-increments04-20261125 |
| 数字、暴击与 Break | `V/alice_t1_vision.py`、`critical_monitor.py`、`current_t1_publication01.py` | 逐卡窗口、实际攻击者、敌人、HP/条代次、Extra、结束帧各自取证。遮挡及缺少可靠负证据不可记为“没有”。归档示范及合成时序只能作定向回归。历史 `docs/design/2026-11-10-project-acceptance/receipts/I1T1-VISION03-R3/` |
| SL、撤退、AP | `V/critical_close.py`、`execution_t1_recovery.py`、`quest_reentry.py`、`apple_pixels03.py`、`apple_refill01.py` | 历史一次本地关闭加受监督恢复，E/bbq_sl_20261021。缺当前有珠自动 SL。现有 AP 的首次入场和自动重进有不同权限与地点证据。编队 COST 不能作 AP。苹果、石头、令咒各自核权。AP 数值未知则记 unknown |
| 数据、版本和 UI 变化 | `V/quest_catalog.py`、`chaldea_share.py`、`recognition/` | Atlas/Chaldea 为静态 JP 资料、关卡版本及预期动作。骑阶新立绘、卡面加成和第二顺位宝具曾影响识别。按生产者、归一化几何和模板版本跑独立正/负样本，不能用全局统一阈值压掉 unknown。原档 `docs/CHALDEA_CALCULATOR_BRIDGE_2026-11-11.md`、E/rider-one-20261124 |

FSR 的宝具不打指定角色与指定减员/补位是两种独立可选条件。迦摩涉及强化解除和实际补位。大菩萨涉及 MISS 的可见时刻和最早可恢复截止。它们是未来独立场景，现有样本不能证明全关卡支持。
