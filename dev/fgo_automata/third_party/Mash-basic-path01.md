# 基础演示定向复用（2026-11-06）

来源为 Mash 对应版本的仓库。
MIT Copyright (c) 2026 ZaiZheTingDun；完整许可保留在本目录 `Mash-LICENSE.txt`。

- `src-tauri/src/runner/support.rs` 的详情按钮左侧行命中区域思路，适配到 `support_fields03_v4.SupportFields03.current_row`。定位仍用本项目已有完整同行/详情锚点；增加当前颜色与明度检查。没有复制默认首项或自动补充策略。
- 实际阅读 `runner/support/runtime.rs`、`sidecar/cv-code/mash_cv/cv.py` 的同行/礼装匹配；保留已有 `support_mash_cv.py`，未复制第二份。
- 实际阅读 `runner/actions/helpers.rs`、`runner/attack/selection_runtime.rs`、`runner/attack/noble_phantasm.rs`、`runner/coords.rs` 的目标、子选项、御主与选中序号处理。用于检查页面语义；未导入固定点击、默认目标、替代宝具或自动补卡。NP辉光/纹理没有作为封印/NP量的替代证明。
- `basic_battle_pixels03.py` 复用本项目原像素原语；新增图块来自用户提供的 BBC 桌面录像，不是 mash 或 Atlas 的状态模板。图块保留原视频帧、视口和来源 SHA；不称原生素材。

没有启动、打包或依赖 mash/BBC 运行时、ADB 控制器或设备枚举。
