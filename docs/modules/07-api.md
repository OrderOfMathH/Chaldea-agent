# 07 · 外部审查与受限决策适配

**职能。** 07 提供受限的请求构造、模型选择解析和原回执查询。可分享源码为 `dev/api07/decision_adapter.py`、`test_decision_adapter.py`。原档 `dev/api07/client.py`、集成测试、活动配置及用量账在数据持有人处分别保管。历史模型审查建议需经各产品模块本地验证。本次交接无需任何 API 请求、凭据或预算。

**接口和差分。** DecisionAdapter 接已过滤的 checkpoint、允许 choices 与不透明 ID。输出受限选择和原宿主回执。已提交后查询失败用 ReceiptLookupError 保留原编号、原回包与异常链，重开时按原请求查询。历史 client 修订涉及先收到正文而后中间保存失败，明确区分模型返回和本地落盘。07 未负责设备输入、关开或权威效果判断。旧活动过期或某次超时用量不明时，保留原账及原 ID。

**已测与未过。** 本次在 `dev/api07/` 以 `python -B -X utf8 -m unittest test_decision_adapter` 重跑合成测试 21 项，全部通过，未调用网络。原档 `docs/api07/offline-resume-20261124/{RECEIPT.md,CHECK.json}` 核 11 文件有 9 件相同、2 件执行源漂移。`python -B -X utf8 docs/api07/offline-resume-20261124/verify_one.py` 复现空操作表仍可离线 pass，去掉复制的 ID 为 unknown。门槛未具执行资格。旧定项审查的 14 份源及行段仍匹配，未续发在线请求。

**下一步。** 01/06 补同一原技能操作→真实后效帧→归属的登记源，07 仅消费受限投影，把自填相同 ID、跨尝试、重复匹配写为拒绝。禁止把历史活动代码作为常驻自动化或重用旧材料许可。
