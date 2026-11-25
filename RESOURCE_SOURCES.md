# 源码、资料和可选资源

仓库内包含本项目的 Python 源码、计划、schema、命令入口、测试及明确附带的第三方声明。原工程没有为这些内容统一声明 MIT 或其他整体开源许可证。公开可下载的数据、商业游戏图像及本机持有的材料须分别核对权利。

| 来源 | 当前工程使用位置 | 分发与使用 |
|---|---|---|
| Mash 9813cd7，MIT，Copyright © 2026 ZaiZheTingDun | `support_mash_cv.py` 的助战图像函数；`ap_recovery_vision.py` 的 AP 行取样；`device_session.py` 的显示和 ADB 处理；`fast_cards.py` 的头像匹配及 `execution_contract.py` 的部分状态转换 | 源码及改编继续附原 MIT 正文与上游第三方声明。模型、随附游戏截图、ADB 和字体按各自权利处理。[原 MIT 正文](dev/fgo_automata/third_party/Mash-LICENSE.txt) · [第三方说明](dev/fgo_automata/third_party/Mash-THIRD_PARTY_NOTICES.txt) |
| MaaFgo 9399e82，AGPL-3.0 | 会话、协议和周回结构曾作参考。独立协议实现见 `bbc_wire.py`，当前产品无需其运行服务 | 本仓保留原许可参考，未打包原研究目录和已编译桥。[许可原文](dev/fgo_automata/third_party/MaaFgo-LICENSE.txt) · [上游](https://github.com/xlxyvergil/MaaFgo) |
| Atlas Academy、Chaldea、Mooncell | 角色与装备资料、关卡、Buff、头像和图标分区；`atlas_catalog.py`、`quest_catalog.py`、`buff_catalog.py`、`display_assets.py` | 自行从适用来源取得与区服对应的数据，或由原用户在本机恢复。Chaldea 数值计算、分享源与静态图鉴的结果分别保留来源。[Atlas API](https://api.atlasacademy.io/) · [Chaldea 数据](https://github.com/chaldea-center/chaldea-data) |
| FGO 游戏、BBC、用户历史图像 | 原图、同帧裁片、BBC 运行时模板、角色图像、队伍和技能校准 | 所有图像都从远程仓排除。BBC 的 EXE、DLL、PYD 和其运行环境也未收录 |
| MuMu、ADB、OCR、PyTorch/Ultralytics | 设备连接与抓帧，部分 OCR 和损伤识别 | 对应供应方提供的安装包、模型与运行许可分开取得。基础验收不使用设备软件或模型权重 |

## 本机恢复

原用户的本地交付含 `Antigravity/Resource-Kit`。主包使用按内容去重的 `local-assets.zip` 和逐文件 SHA-256 清单 `resources.json`。其中两份 SQLite 文件分别是静态关卡和 Buff 查询库。另一份 `Original-User-Only` 只存钉住的旧校准 JSON，含本机素材路径，保留原字节以满足原发行版内容校验。这两份包都限原用户本机使用；向 IDE 远程模型、第三方 Work 子代理或仓库提供材料需另核权限。

将以下命令的两个路径替换为本机资源包及一份解压后的工作副本。先预检，后添加缺失项。工具可重复运行，已存在的不同文件会明确报告冲突。

```powershell
$kit = 'C:/path/to/Resource-Kit'
$copy = 'C:/path/to/clean-work-copy'
py -3.10 "$kit/restore_local.py" $copy
py -3.10 "$kit/restore_local.py" $copy --apply
py -3.10 "$kit/Original-User-Only/restore_local.py" $copy --apply
Set-Location $copy
.\dev\fgo_automata\.venv-vision\Scripts\python.exe -B -X utf8 tools/check_local_assets.py --profile root
.\dev\fgo_automata\.venv-vision\Scripts\python.exe -B -X utf8 tools/check_local_assets.py --profile alice
```

| 目标路径 | 数据与传递依赖 |
|---|---|
| `dev/fgo_automata/catalog/{sample.json,atlas-local.json,equipment-local.json,display-assets.json}` | 原编辑器的可视化页、角色与技能选择、礼装及来源显示。头像缓存与图标在其 `images/`、`display-cache/` 及 `status/assets/` 下 |
| `dev/fgo_automata/catalog/{quests/quests.sqlite3,status/status.sqlite3}` | 05 查询页面、02 剧本静态引用与03资料；关卡库可通过 `tools/build_quest_catalog.py --atlas <Atlas目录> --chaldea-game <Chaldea公开game目录> --output <新数据库>` 创建，历史附加阶段另依赖对应 Atlas 响应。原用户可直接恢复既有只读库 |
| `dev/fgo_automata/recognition/`、`vision_models/`、`vision_data/` | 原固定读者、模板、OCR 模型、伤害候选和对应来源索引。公开源码中的 `recognition/current_t1_fields03/manifest.json` 引用位于独立本地包；初始缺资源时运行检查返回非零 |
| `dev/*/evidence/` 中原发行清单实际引用的少量路径 | 部分生产读者调用两个原位置的 Python 模块，又需对应的技能模板、卡槽 bank 和少量源清单；这些是跨模块的真实运行依赖。整个历史证据库、账号像素和任务账均不随公仓提供 |
| `dev/fgo_automata/runtime/BBchannel/assets/{battle/JP,commands_JP}` 与 `research/external_automation_20261019/mash-app/sidecar/cv-code/tests/test_data/` | 早期 FastCard 和 JP HUD 读者需要旧路径的模板；两张 AP 回归图另用于视觉测试。补件只含筛选过的图像，不包含 BBC 程序 |
| `installations/alice/dev/` | 已安装的专用源码基底与根产品不同，必须从同一棵树加载其 01/03/06 模块、资源和原始依赖清单。工作候选的 1,340 项索引属于另一版本 |

原安装 `installations/alice/release-files.json` 的 SHA-256 为 `7acad9267a85438e661c4227d534451dd4b91644236f09c49725cadb6690bd32`，载荷 1,334 件，加索引 1,335 件。本机补件的 `original-alice-inventory.json` 按相对路径标出原字节、脱敏源码和未交付项；`root-publication-pins.json` 与 `alice-publication-pins.json` 列出两种读者的各项依赖。完成两包恢复后可核根读者 572 项和有珠读者 579 项。专用读者通过资源完整性检查后，正式 adapter 和战斗字段登记仍需合格的独立原生证据；所附文件没有授予自动执行权限。

旧设备时钟凭证、任务/收费/授权数据库、scope、用户账号、完整设备回执、个人素材、原生录屏和研究用反编译文件继续保存在原用户的受控存储。计划中的角色、技能与动作 ID 属于计划内容，冻结原件保留原哈希。借用旧任务专用许可的路径在新环境保持关闭。

