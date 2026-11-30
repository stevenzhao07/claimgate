# 判定回执：reverify（第三方）公开主张

- 工具：claimgate/0.2.0
- 主张 3 条，总判定 **PASS**

| # | 结论 | 主张 | 复算 | 原因 |
|---|---|---|---|---|
| R1 | PASS | 2026-09-02 切首个 tag | 2026-09-02 | eq-match |
| R2 | PASS | 其后 53 小时内发了 15 个 release | 15 | count_where-ok |
| R3 | PASS | 仓库存在且当前 stars 与 1,090 可比（时点值，仅记录） | 1358 | resolved |
