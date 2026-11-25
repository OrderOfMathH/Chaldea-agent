# 外部源码参考与改编记录

2026-10-25：`vision03_skill.py` 独立实现JP HUD锚点/页面/冷却文字候选，静态参考Mash同一固定9813cd7提交的 `cv.py::_read_battle_scene_legacy`；读取其tests/test_data/templates中BATTLE/TURN两模板及BBC assets/battle/JP四模板原位置，未移植任务执行器或CNN/CTC。Mash代码仍按本目录MIT全文保留；这些游戏截图/字体模板与新6张旧截图裁片的权利独立，未取得额外素材分发授权。新裁片逐项源SHA/ROI/family见recognition/skill_jp_v1/manifest.json，BBC完整源码未取得、不替换DLL。详细来源与未支持范围见docs/VISION03_SINGLE_SKILL_2026-10-25.md（项目根相对）。

2026-10-20。原项目没有因此改换整体许可证。

2026-10-21：`fast_cards.py` 的局部头像透明遮罩、避开下部卡色遮挡的裁剪与两档尺寸匹配，参考/改编 Mash 同一固定提交 `sidecar/cv-code/mash_cv/cv.py::_load_face_template_pair/_identify_servant_in_slot`（MIT，Copyright (c) 2026 ZaiZheTingDun，全文见本目录 Mash-LICENSE.txt）。本项目增加明确候选库、重复图去重、不同成员分数差门槛、640宽并行和未知保留；未导入其运行器。卡色文字与返回模板、头像只读取已有 BBC assets 原位置，未复制/修改；BBC/游戏素材许可未因此获得，外发时不得把代码 MIT 视为素材许可。Maa 与 FGO-MuMu-Auto 仅静态对照，未移植它们的默认评分/自动技能。

- `execution_contract.py::BattleFlow` 依据 Mash `9813cd7fa925382b84b2851393457614a9bc942a` 的 `src-tauri/src/runner/state.rs` 改编为 Python 离线状态核对；原作者 Copyright (c) 2026 ZaiZheTingDun，保留 `Mash-LICENSE.txt` 的 MIT 全文。改变了超时、停止、HUD 门禁；不含设备执行。
- `frame_requests.py` 参考 Mash 请求编号/帧冻结和 MaaFgo `9399e82` 的会话令牌/代次失效设计，按本项目接口编写。`bbc_wire.py` 依照 MaaFgo 桥接协议写独立离线解码/会话检查。没有载入上游运行模块。
- MaaFgo 原文摘录保留 AGPL-3.0 全文 `MaaFgo-LICENSE.txt`；源码包位于 `research/reuse_20261020/`。这份原文许可不能简化成项目统一 MIT。若后续直接移植 Maa 源码或发布包含它的组合程序，需按实际组合与分发方式核对对应许可义务。
- `Mash-THIRD_PARTY_NOTICES.txt` 保留其第三方范围。游戏头像/卡图、模型、字体、ADB/scrcpy、BBC 的 DLL/PYD/EXE 权利各自独立；本轮没有将这些素材/二进制复制到运行目录。
- 完整来源、函数行号和哈希：`research/reuse_20261020/manifest.json`；变化与验收：`docs/BBC_SOURCE_REUSE_2026-10-20.md`（均相对项目根）。
