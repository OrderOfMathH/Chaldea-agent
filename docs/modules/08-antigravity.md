# 08 · Antigravity Work 委派与 IDE 交付

08 负责隔离实现和候选接收，00 决定写域，01 安装，04 对实际加载字节验收。新模式由 Work 做独立实验，IDE 编码集成，Codex 00 管技术方向、合并与发布。没有可用自动调度时使用 [首次工单](../../ANTIGRAVITY_START_PROMPT.md) 人工转送，不视为已派发。

**入口。** `scripts/delegate_antigravity.py` 接固定 input/output 清单、任务 ID、截止和允许文件。机器回执分别记录 CLI 状态、尝试、临时候选、恢复记录及费用未知项。旧工作包的 task、candidate、diff、files、receipt 与 commands 由原档 `docs/antigravity08/` 保存。一次 CLI 终止与“服务端是否有完整返回”分开。只核原尝试，保留原始错误。

**候选到产品的例子。** shared-owner 五件由 01 安装，04 的 18/49 有重叠。战斗 core-v5、共 1340 项的后续隔离专包和正式根路径是三种范围。S2 主循环预载在根两行实现，后态核效候选一路保留仅缓存→v2→r1→v3 的差异。v3 两件安装后经独立复验，现场验证完整结果和公开凭据，详见[状态表](../../CURRENT_STATUS.md)。

**实测过什么。** 历史 `docs/antigravity08/instance1-through-t2/current-team-entry/open-review-cache08/public_replay.py commit-v3/candidate sqlite-reader-lock` 以 `python -I -B -X utf8` 跑公开宿主/临时库。竞争读锁使完整提交返回 1667ms，仅留私有材料。29 项定向覆盖。另外 65 项基底和候选各有同名 5 失败、3 错误、57 通过。不可报告 65 全绿。结项重跑 `scripts` 中 `python -B -X utf8 -m unittest discover -s tests -p test_delegate_antigravity.py`，26 项中一项超时状态断言失败。该单项独跑 1/1，通过。原测试使用本地模拟进程。后续查原 stdout 与测试时钟，不接真实模型来重现。
