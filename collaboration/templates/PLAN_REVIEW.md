# <任务号> · 独立方案审查
00 审查人、日期、计划文件和 SHA-256、基准 commit。写清架构一致性、简化方案、历史冲突、权限、依赖、测试及资源。决定为 APPROVED、CHANGES_REQUIRED 或 BLOCKED；每个问题给稳定编号、定位、后果、通过条件。注明批准的写域和权限。机器决定存 JSON，例如：
```json
{"task":"P0-01","kind":"plan","reviewer":"Codex 00","subject":"collaboration/plans/P0-01-r1.md","revision":"<计划文件的64位SHA256>","verdict":"CHANGES_REQUIRED","issues":["P0-01-OWNER"],"reason":"说明实质理由和下次证据"}
```
