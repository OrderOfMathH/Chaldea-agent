# 当前实际状态 · 2026-11-25

第二阶段协作已建立。P0-01 原六件离线定位已接收，当前产品提案退回 Planner，唯一有效状态见[任务登记](collaboration/TASK_REGISTRY.json)。

**有珠实例 1 已从新原生单帧实证御主礼装详情、210、Lv.10、装备中，并将原查看操作的效果持久保存。** 完整结果从采集开始到 SQLite 提交实际返回为 **1000 ms**，公开凭据返回 **1015 ms**。原父任务的历史 pending 仍为 `awaiting_effect`，效果另存为可重开的 `team_preparation_verified`。本次一帧、零游戏输入，宿主释放。返回编队、用现有 AP 进本、W1T1、实际出卡与 T2 均未在该有珠场次实证。

### 现场进度

下表将原记录路径相对 `dev/fgo_automata/evidence/` 定位。公开版使用脱敏事实，原游戏图、SQLite、回执内部的设备/账号及聊天标识仅在所有者的受限档案核对。各行是独立窗口，不能拼成一次连续运行。

| 范围 | 证据与量测 | 尚不能确认 | 原档案下的定位 |
|---|---|---|---|
| 有珠只读助战 S0 | 先前一帧为地图，unknown。另一次一帧有助战列表与刷新双锚，可读 500、复核 1234、持久消费 1250 ms | 该帧的可点行与选择 | `i1-s0-live01-20261124/receipt.json`、`i1-s0-live02-20261124/receipt.json` |
| S1 选择 | 新鲜同行匹配 Archer 205400、NP5、主技全 10、9402100 满破。一次真实点选，采图至发送 1078 ms、94 ms 后原生返回。359 ms 后开始取后帧，仍为变暗的助战列表 | 当笔点击的最终借入因果。原账余时 0 | `i1-s1-live01-20261124/receipt.json` |
| 独立编队观察 | 新帧看到唯一 SUPPORT 在槽 4、提亚马特与同槽满破礼装。421 ms 发布，437 ms 可读 | 跨启动设备绑定不一致。该次消费空、旧点击归属 unknown | `i1-s1-effect-live01-20261125/receipt.json` |
| 首次入场准备 S2 | 独立授权，在自己的首帧 1485 ms 消费当前编队，再用第二帧点查看详情。第三帧仍为编队，后续超期。一个窗口、三帧、一次查看、进本 0 | 当时的最后一帧未呈现详情。当时拒绝发生的精确帧龄未知 | `i1-s2-live01-20261125/receipt.json` |
| 原查看的单帧核效 | 新窗仅观察。采集完成 125、发布 406、可读 421、语义 968、完整提交返回 1000、公开 1015、断开 1046 ms。另开只读连接认同一载荷及唯一成功事件 | 返回、首入和 T1。未测磁盘同步的独立持续时间及性能分布 | `i1-s2-open-review-live01-20261125/{receipt.json,effect-readback.json,durable-events.json}` |
| 独立基础骑阶 | 同场流程完成八技能、太公望宝具→助战莉莉丝宝具→奥德修斯 Quick（实际槽 4）至结算。下载断线有玩家手动处理，期间工程师调试续接 | 无人值守连续周回、有珠三暴击、SL | `rider-one-20261124/current-round/{verified-run.json,verified-settlement.json}` |

最后父账工程时长总量 86000 ms、预留 86000 ms、余额 0。历史输入余额 2，当前窗口已经结束。零返回、零入场、零 AP、零生命周期操作，最后断开只有一次。旧授权、旧输入余额或回执均不是新一轮执行权限。

### 版本和结论可比性

| 结论 | 范围与原始定位 |
|---|---|
| 正式有珠专包旧版可装，注册未齐 | `alice-package04-20261124/receipt.json` 核对 1335 项并实载模块。候选 adapter 文件摘要 `fa4dd252…e4452c2c`。实际七字段接受仍为 0 |
| 根与专包路由已测 | `shared-owner-install04-20261124/receipt.json` 的正式根 18 项和无 docs 安装 49 项有重叠，launcher 为替身 |
| 后续专包有隔离成果 | core-v5 为 1336 项。另一次 1340 项隔离发行索引 `d22fce32…` 含后态及私包验权增量。六进程测到 attach 前。范围见 `i1-first-public-accept04-20261125/receipt.json`，不可作为正式全战斗发行 |
| S2 根路径及预载 | 51 路径联合候选、30 件正式根安装、另 21 件专包候选。实装后两行预载经 04 离线接受。原档 `i1-current-boot-entry-accept04-20261125/receipt.json`、`i1-s2-prewarm-accept04-20261125/receipt.json` |
| v3 替换 r1 的迟交误报 | 01 两文件正式安装，04 使用实际 SQLite 竞争独验。v3 正常完整载荷返回 729 ms，真实读锁拖至 2159 ms 时无可消费成功，1500/1501 信号分别接受/拒绝。随后上述唯一现场核效完成 |
| 模型／API | 07 的历史离线候选可提出受限分支，2026-11-24 当轮 POST 为 0。未以真实模型闭环证明有珠战斗决策 |

### 复核标识

可分享的原始记录摘录还包括[现场各阶段](docs/evidence/field-observations.json)、[实际 SQLite 边界](docs/evidence/sqlite-offline-acceptance.json)与[受限原件摘要](docs/evidence/original-receipt-digests.json)。工程包对本机身份引用做了单独处理。两个冻结计划与原执行核效模块的摘要已在交付树对上，根宿主的交付字节和原机运行字节有差异。外部来源只能按交付版重新做离线验证，不能直接认领原机 v3 的安装结论。

- 最新现场 receipt.json 的 SHA-256 为 `7aebe018105d57e2325e3498e115a1f6a46f96120e69e6a45f703ef0a50c321b`。
- 04 安装版独验 `i1-s2-open-review-accept04-20261125/receipt-v3-A.json` 的 SHA-256 为 `39ff391a5bc49013d163c18d8c8ce7b69861bdad012594c92badde9256824cac`。r1 原失败保留在同目录 `receipt-r1-C.json`。
- v3 两件的 SHA-256 为 `5dc560ae3b51e478be9153cc73f0d9bc99c8726a07bc97e3adff8f584c4bdc99`（execution_entry_reconcile.py）及 `9bb5555baef12e135a200fe2065b488d61c2e2bf56b5fa53ed597cb5f226acf0`（task_owner_host.py）。这些标识属于当时原产品字节，分发时的换行或隐私替换如有差异，由交付清单记录。
