# 环境核验及接管边界 · 2026-11-26

| 项目 | 本次可证事实 | 实际使用 |
|---|---|---|
| GitHub | 通过已连接的 GitHub 账户读取私有 OrderOfMathH/Chaldea-agent。核验时 main、develop 和 codex-handoff-v1.0.1 均解析到 be1d796c792b961f8d558ff21fd71963c35e09a2；本地标注 tag 对象 12edb445e83c8db3ce91805664f2504349849c9d。建本轮 PR 前未查到开放 PR。 | GitHub 是统一代码/PR 平台。现场终端直接用 HTTPS 无非交互认证，gh 不在 PATH；Codex 连接器已独立读到远端，权限与终端分开。 |
| 基线与本机 | 本次重算接管 ZIP 摘要 226f2ad0c277c36978c4a801c7045269dc0ae974e251fda82a7059603aa25492；包清单固定同一标签与提交。克隆基线 1,233 个对象对应文件逐项复核，原目录 1,164 同字节、1 换行、30 内容差异、38 缺。原目录非 Git，历史归档封存。 | 全套 210 个基础用例已有日志。P0-01 六文件与 Git 对象/两检出一致，最新独立 29/29，实验提交 b36ecdf3bfaeca9c2a063a10e6db5180e7edc353 仅本地可读；查询远端此 SHA 返回 422。根产品基线相同。 |
| 08 / Work | 已向原 08 送达 S2-08-CAP 并收原会话回执。Work 桌面注册名 Antigravity 2.35.1，有启动入口及 URI；未找到指定 Work 会话+任务号+可读回收据的无人值守接口。 | 使用文件/Git 领取。有任务文件不等于已收件。 |
| 08 / IDE | IDE 2.8.0，命令内核 1.107.0；chat 帮助有 stdin、add-file、agent、reuse-window 等。 | 可人工选定工作区和消息收件人；自动选中正确对话、运行至结束并回传结构化回执尚未验。 |
| 08 / agy | CLI 1.5.17，帮助提供 print、stream-json、json-schema、conversation、project、acp。原 scripts/delegate_antigravity.py 的指纹 c81c0b407bfb8e2f88d60f38be2cf68fa464ac0fb30fd2d2ea47ccc521d7fa9c。历史非交互调用有明确模型回执。 | 可做已授权的有界子任务；历史成功仅覆盖独立 CLI。ACP/remote 与两个 Google GUI 完整投递未验。 |
| 08 / Codex | 桌面 26.1120.6357.0，CLI 0.171.0-alpha.13.2 帮助有 exec、输出 schema、review。00→08 原 Codex 对话实际送达并收到领域回执。 | 00 从文件和 Git 独立审，能按需召回旧顾问；Google GUI 自动呼叫 00 并恢复原审查会话未验。 |

原始出处（受控本机）为原工作区 Antigravity Work/2026-11-26-alice-t1/00-evidence、docs/antigravity08/RECEIPT.md 及 commit-v3/model/receipt.json、交付目录 Validation/github-readback.json、github-live/offline.log。骑阶 verified-settlement.json 摘要 92c2130e…ccb2f；有珠 i1-s2-open-review-live01-20261125/receipt.json 摘要 7aebe018…c321b。本轮未启模拟器或新推理。当前现场仅有用户上次告知的助战页，未作设备确认。

阶段 A 可使用五角色与工作区；阶段 B 使用文件、Git、人工转交和登记校验；阶段 C 已对真实旧提案给独立审查，等待 Planner 修订及后续真实候选；阶段 D 待试点实际经过提交、审查、整改、合并后再评估。用模拟状态机测试验证工具，不把模拟回路记作实际人员已交付。
