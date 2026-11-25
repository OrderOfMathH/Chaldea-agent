# 离线复验

从仓库根运行。Windows x64、Python 3.10 和视觉依赖足以执行基础组。脚本把当前用户目录、任务根切到新的临时目录，并清除继承的 Python 搜索路径和常用模型密钥。它调用各模块原有入口以及一个便携版设备绑定回归，实际设备、模型服务和正式任务库均不参与。

```powershell
.\dev\fgo_automata\.venv-vision\Scripts\python.exe -B -X utf8 tools\offline_acceptance.py
```

| 组 | 验证内容 |
|---|---|
| 01/02/03 | 剧本迁移、存取、技能与卡规则、状态语义、时序、AP 识别的异常输入。另测缺原始创建标识会在设备工厂之前停止；与合成摘要相符的测试值会到达原宿主工厂替身 |
| 04 | 可靠负证据、实体归属、效果窗口、帧时序与恢复条件；独立临时目录 |
| 06 | 完整合成 T1、STOP、旧帧、未知卡主和丢回复；原 CLI `bridge.py demo` 应报告 `synthetic_T1_passed`、11 次替身派发及 0 次游戏动作。另用 `task_cli.py --root <新目录> list` 核实新库为空 |
| 07 | 客户端 71 项（套件主动封闭网络与凭据读取，以临时合成账运行）；决定适配器 21 项 |
| 08 | 委派约束与读写边界、重复与中断、返回文件核对。测试只运行 Python 替身子进程 |

此版在 Windows x64 上完成 210 项单元测试，五组分别为 58、5、92、26、29 项，随后两个 CLI 检查均通过。测试进程使用本机已安装的 Python 3.10.11 及依赖；软件包下载安装另行验证。对应的源码入口是 [offline_acceptance.py](tools/offline_acceptance.py)。若需逐项调试，可从它打印的模块目录单独运行原 unittest 命令；单独运行时也应在清洁工作副本使用临时 HOME 和任务根。

## 可选资料测试

恢复两份合法本地资源后，先执行资源检查，再跑真实历史图片的 AP 算法回归。图像样本保存的是过去的界面，结果代表离线回放。

```powershell
$py = (Resolve-Path .\dev\fgo_automata\.venv-vision\Scripts\python.exe).Path
& $py -B -X utf8 tools/check_local_assets.py --profile root
& $py -B -X utf8 tools/check_local_assets.py --profile alice
Push-Location dev/fgo_automata
& $py -B -X utf8 -m unittest test_ap_recovery_vision
Pop-Location
```

04 的视频解码/PTS 回归另用 PyAV 17.1.0。原历史专项中有测试读取作者当时的 Windows 时钟回执、原生任务截图、演示视频、旧安装或完整资料库，源码目录中保留的是可复用测试与原模块，不宜将无条件发现全部 test 文件的退出码当作基础验收。

## 已知回归

完整 `dev/codex_bridge/test_bridge.py` 在交付副本上为 44/45。失败用例 `BridgeTests.test_unknown_skill_and_target_block` 将技能标为可用、将该行动的目标语义设为 unknown，预览仍返回一项允许的技能动作。该次是合成预览，游戏派发为零。相关行为应在恢复监督执行前单独审查。最小复现可在 `dev/codex_bridge` 中运行 `python -B -m unittest test_bridge.BridgeTests.test_unknown_skill_and_target_block`。主测试组列出实际通过的项目，不覆盖此失败。

GUI 可在干净副本构造 Tk 编辑器并打开基础页签。本机数据恢复后再查资料、图像、导入和本地 Chaldea 工作流。真实设备、真实 API、整场 T1/T2、SL 和已收费请求均须各自的授权与验收。

