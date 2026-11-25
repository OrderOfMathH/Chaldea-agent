# Windows 环境与可运行范围

本仓从 Windows x64 的 CPython 3.10.11 工程整理。干净检出可以审查代码、编辑基础剧本和运行合成验收。原发布工程使用两个独立 Python 环境，路径在批处理、编辑器和 MCP 配置中均有引用。

## 安装

在仓库根目录打开 PowerShell。安装 Windows x64 Python 3.10 时勾选 Python Launcher 和 Tcl/Tk。依赖文件记录原环境实测版本。安装需要可访问的软件包镜像，或使用符合平台及版本的本地 wheel 仓。

```powershell
py -3.10 -c "import sys,tkinter; print(sys.version, tkinter.TkVersion)"
.\setup-local.ps1
.\dev\fgo_automata\.venv-vision\Scripts\python.exe -B -X utf8 tools\offline_acceptance.py
```

仅安装基础验收依赖可用 `setup-local.ps1 -CoreOnly`。有合法模型和图片的开发者可用 `-Models` 安装按需加载的 ONNX Runtime 和 Ultralytics。已备齐 wheel 时使用 `-WheelDirectory <目录>`，安装器只查询该目录。某个固定版本不可用时，pip 错误会指出未满足的版本；应补齐 wheel 再继续。推理后端涉及额外的 PyTorch 构建和硬件适配，原训练环境的特定 CUDA 构建未随仓提供。

| 目录 | 用途 |
|---|---|
| `dev/fgo_automata/.venv-vision/` | 编辑器、图像处理、01/02/03/04 的单元测试及合成桥接验收 |
| `dev/codex_bridge/.venv/` | 06 的 MCP stdio 协议宿主，使用原项目 `requirements.lock.txt` |
| `dev/api07/` | 标准库实现的客户端和决定适配器，历史付费流程已封存。单元测试用临时材料、合成用量和传输替身 |
| `scripts/` | 08 委派工具及本地替身测试；常规开发和合成验收可独立进行 |

## 运行入口

打开基础编辑器可直接执行 `dev\fgo_automata\launch_editor.cmd`。原窗口能编辑敌方、状态、技能、卡序、SL 和范围，并保存剧本。安装本地资料后，编辑器还会启用可视化编排、剧本输入、Chaldea 导入以及关卡查询。使用 `dev\fgo_automata\launch_calculator.cmd` 进入计算器接入口，原数值计算由 Chaldea 提供。查看已保存计划的公开预检可以在临时目录运行。

```powershell
$work = Join-Path ([IO.Path]::GetTempPath()) ('chaldea-example-' + [guid]::NewGuid().ToString('N'))
$py = '.\dev\fgo_automata\.venv-vision\Scripts\python.exe'
& $py -B -X utf8 tools/general_execution.py preflight --directory $work --saved dev/fgo_automata/plans/offline-graphics-demo.json --first 1 --last 1
```

`FGO-Automata.bat` 进入原准备面板。离线测试直接使用上述编辑器或测试命令。MCP 的两个 `.example.toml` 中的 `C:/path/to/Chaldea-agent` 需要替换为实际安装路径，核对指向本次检出的解释器、脚本和新建的任务目录后再登记。日常开发无需注册全局 MCP 或登录服务。

## 本地配置

设备相关代码针对 Windows MuMu Player 12、对应版本的管理工具和 SDK。操作者可在界面选择安装位置或提供 `MUMU_INSTALL_PATH`。桥接 CLI 支持 `--root` 指向独立任务目录。移交包省去原操作者的时钟连续性凭证、设备注册、用户授权、预算与任务数据库。新的 Windows 环境使用本机内核启动事件建立时钟域，旧任务的时钟绑定不可迁用。

原有珠专用历史分支校验创建标识。公开代码只保留其校验摘要。原所有者可在另行获准时，从自己的可信记录取得 `CHALDEA_ORIGINAL_INSTANCE_CREATED`；缺值或值不符会在专用入口拒绝。普通新开发与离线测试无需设置该变量。新用户的设备需要单独设计并验收新的正式绑定及授权来源。

## 取得可选素材

同一原用户可以从独立本地补件恢复视觉库、资料库与固定来源清单；开发者也可以在具备相关权限时自行取得资料。恢复工具拒绝覆盖不同字节的现存文件。目录、来源、跨模块依赖与已知缺项见[资源与许可说明](RESOURCE_SOURCES.md)。阶段证据分级、无需资源的验收命令及已知失败见[测试指南](TEST_GUIDE.md)。

