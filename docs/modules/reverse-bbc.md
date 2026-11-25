# 逆向 01 · BBC、Mash 和 MaaFgo 比较

**范围。** 本页移交已验证的工程知识。BBC 发行件、拆解物和第三方素材留在所有者档案。原项目目标是维护自己的 FGO Automata，在各阶段实际验收后按有效功能切换后端。历史 BBC 表示、资源和回调不能给本项目签成功。

**已做。** REA 在固定 BBC 发行件上读外层 15 个节点，所用版本不能展开其 Python 3.6 内层容器。另一次 xdis 静态读取 991 模块并定位 15 个相关方法。静态 tap 与目标确认、技能后效不同。防崩溃重启与主动 SL 不同。无源码重构全部 BBC 或终端动态验收。原档 `docs/REA_REUSE_HANDOFF_2026-11-10.md`、`docs/antigravity08/reverse-20261119/R01-BBC/RECEIPT.md`。

**实际落在产品的地方。** `dev/fgo_automata/device_session.py`、`task_owner_host.py` 和 `dev/codex_bridge/task_service.py` 管独立设备与持久账。参考 Mash 的 AP 道具行亮度判别移入 `ap_recovery_vision.read_ap_recovery_row`，由 `apple_pixels03.py` 使用，原任务循环另有选择/确认逻辑。图标框、身份和资源消费各自判定。MaaFgo 提供重复阶段参考，未证明整套上游执行器已合入。上游固定比较点为 Mash 9813cd7、MaaFgo 9399e82，均为参考版本。原 AGPL/MIT 与游戏图片权利须分项确认。

**验证。** 原档 `dev/fgo_automata/evidence/aprow01/before.txt` 和 `apple-loop-integration-20261111/` 的两份补丁标记落地差异。在原产品目录 `python -B -X utf8 -m unittest test_ap_recovery_vision`，结项重跑 6/6 通过，使用已有图像、未连接设备。以后缺图就记录依赖。勿从亮度单独触发 AP 补充。骑阶实际一场可查 `evidence/rider-one-20261124/current-round/verified-run.json`，工程人员及玩家干预分别记录。
