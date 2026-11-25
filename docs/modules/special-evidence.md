# 其他专项 · 基础周回、外部参考与高难材料

| 专项和原档 | 实际成果／实现 | 验证与仍缺的证据 |
|---|---|---|
| 骑阶戴冠基础路线，V/evidence/rider-one-20261124/current-round/{verified-run.json,verified-settlement.json} | 原 runtime 受控地完成八技能、双宝具与一绿卡、结算。相关源 V/execution_battle_continue.py、execution_attack_continue.py、native_command_cards03.py、np_order_badges03.py。修过新立绘、卡加成和宝具顺位 | 一次真实同场，下载中断经玩家手工处理。保存的历史场数按同一局及正式结算核算，不能累计成无人值守重复率 |
| 参考 R02 Mash、R03 MaaFgo，原档 docs/antigravity08/reverse-20261119/{R02-Mash,R03-Maa}/ | 已静态研究同锁帧快照、重复/倒序、流和尺寸变更，及重复关卡四阶段。V/device_session.py 延续独立执行器，V/ap_recovery_vision.py 的具体局部复用见 [BBC 研究](reverse-bbc.md) | 原独立包用 `python -I -B -X utf8 <包>/verify.py` 离线审，Maa 的独立复核记录可带 retry1.json。历史资料需持有人提供。不运行第三方控制器 |
| R04 高难任务页证据，原档 docs/antigravity08/reverse-20261119/R04-Hellish-skill/ | 核对任务页前后及战斗观察，两个反例曾被旧候选错误接受。审查小修在 reviewed/mission_review.py | `python -I -B -X utf8 <包>/verify.py reviewed` 及 10 项测试通过，仅限任务页对照 |
| 视觉/采样与 FSR，原档 docs/FSR_RECOGNITION03_GAPS_2026-10-28.md | 同 family 的两个连续视窗和派生帧，已有指定 NP、部分受击和二敌人状态线索。V/critical_monitor.py、V/status_rules.py 可消费有限来源 | 武尊图标可见为正，遮挡期间无法证明“不存在”。106 份阶段候选仍 unknown，当前缺独立场次及完整受击集合 |
| 04/02 T1 专项，原档 docs/design/2026-11-10-project-acceptance/receipts/{T20-P1-02,T21-P1-04}/ | 输入包及逐阶段验收矩阵，十动作、双卡组、SL、缺卡重入。另有逐卡三证、Extra 和首 Break 原定义 | 04 以 10 项小型 fixture 核关联。历史示范可见 QAB 暴击和 Extra Break，视频经剪辑，不能恢复 SL 全时间线 |
| R05/R06 计算器与攻击记录，原档 docs/antigravity08/reverse-20261119/{R05-Chaldea,R06-Chaldea-Recorder}/ | 分享输入、逐目标伤害、NP、攻击序号与掷值条件的分层。项目产品 V/chaldea_share.py 和 V/chaldea_workflow.py | 历史 4 项分享回归与合成对照。真实对应分享和结构化明细未验证，保留原计算器路径 |

V/ 为 dev/fgo_automata/。专项线程收尾以明确可定位的回执为准。上述研究未替代 01 产品集成、03 独立视觉来源和 04 正式安装复验。
