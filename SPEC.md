# claimgate 规范 v0.5.0（实现无关 · 伪代码级）

本文件是规范。判定流程写到伪代码粒度：**每一步的输入、中间值、失败理由码都固定**。凡本文件未规定之处视为实现自选，且不得成为判定依据。

## 1. 输入

一次判定 = 主张集文件 + 证据目录（定义见 §2.2）。

```
{"subject": "<字符串>", "claims": [ <claim>, ... ]}
```

`claim` 字段：`id`（必有）、`op`（必有）、`statement`（可选）、`evidence`、`of`、`before`、`after`、`expect`、`tol`、`where`、`select`。
顶层 `where` / `select` 仅在 `evidence` 内缺同名键时才生效；两者不会合并，也不会覆盖。

## 2. 证据定位

### 2.1 pointer 语法（严格按此表，不支持其它写法）
| 写法 | 语义 |
|---|---|
| `""` | 整份文件 |
| `a.b.c` | 逐层取键 |
| `a[0]` | 取列表元素；越界 → 该分支无值 |
| `a[*]` | 通配展开为元素列表；空列表 → **空列表**（不是 not-found） |
| `a[*].b` | 通配投影：对每个元素取 `b`，得值列表；缺失该键的元素被跳过；**若全部元素都缺该键，结果为空列表**（与通配一致，不判 `nopointer`，后续按空集走聚合，如 `sum` → `noaggdata`） |
| `a[0].b` | 取元素后继续取键 |

解析结果三态：成功（单个值或列表）、`nopointer`（一路走空且从未发生通配）、空列表（通配后确实为空）。

### 2.1a 指针解析伪代码（照抄即可，勿自创）
```
resolve_pointer(root, pointer):
  if pointer == "": return ("ok", root)
  segments = 按 '.' 切分 pointer     # 例："repos[*].clones_14d" → ["repos[*]", "clones_14d"]
  cur = [root]                        # 永远用"当前值列表"推进
  wild = False                        # 是否发生过通配
  for seg in segments:
      name, steps = 拆出前导键名与 [..] 步骤   # "repos[*]" → name="repos", steps=["[*]"]
      nxt = []                        # 下一轮的当前值列表
      for v in cur:                   # 逐个当前值
          # 1) 有名字就先取键（name 为空则跳过）
          if name != "":
              if not (isinstance(v, dict) and name in v): continue   # 分支走空，跳过
              v = v[name]
          # 2) 依次应用 [0] / [*]
          alive = True
          for st in steps:
              if st == "[*]":
                  wild = True
                  if not isinstance(v, list): alive = False; break
                  if len(v) == 0: alive = False; break      # 空列表 → 本分支贡献空集
                  nxt.extend(v); v = None; alive = False; break   # 展开成多个值，交给外层
              else:  # "[i]"
                  i = int(st[1:-1])
                  if not (isinstance(v, list) and 0 <= i < len(v)): alive = False; break
                  v = v[i]
          if alive: nxt.append(v)
      cur = nxt
  if cur == []:
      return ("ok", []) if wild else ("nopointer", None)    # 通配后为空 → 空列表；从未通配走空 → nopointer
  return ("ok", cur[0] if (len(cur) == 1 and not wild) else cur)
```
关键点（外部实现最常错的三处）：
1. `[*]` **必须**展开：`repos[*].clones_14d` 得**值列表**，不是"拿 `repos[*]` 当键查字典"。
2. 通配后为空是 `("ok", [])`，**不是** `nopointer`。
3. 通配与非通配的返回值形状不同：非通配单值返回标量，通配返回列表。

### 2.1b 第三方实现自检清单（10 条，逐条打勾再交）
- [ ] `"repos[*]"` 返回 `("ok", [三条行对象])`，不返回 `nopointer`
- [ ] `"repos[*].clones_14d"` 返回 `("ok", [三个数])`
- [ ] `"empty[*]"`（列表为空）且在带 `aggregate=count` 时返回 `("ok", 0)`；不带聚合时返回 `("ok", [])`
- [ ] `"rows[*].k"`（每行都无 k）→ 不带聚合返回 `("ok", [])`；带 `aggregate=sum` **在本层**就要返回 `("noaggdata", None)`，不得把"空集求和"留给上游
- [ ] `"a[0]"` 越界返回 `nopointer`，不抛异常
- [ ] `"totals.stars"` 中间缺键返回 `nopointer`
- [ ] where 的字段在**全部行**都不存在 → `nofield`，不是"0 行匹配"
- [ ] `sum` 的元素里有 `true`/`false`：跳过它们，不当 1/0
- [ ] select 命中 0 行 → `select-miss`；>1 行 → `select-ambiguous`；有 pick 但缺键 → `pick-missing`
- [ ] 分母为 0 / 缺分母 → **报错码**，绝不返回 0
- [ ] 容差一律乘 `|expect|`：判 `PASS` 的条件是 `|val-expect| <= |expect|*tol`，**不是** `|val-expect| <= tol`（`tol=0.002` 是 0.2%，不是绝对值 0.002）

### 2.2 证据目录
`evidence.file`、`of.file`、`before.file`、`after.file` 一律相对**主张集文件所在目录**解析（= 证据目录），**与进程 cwd 无关**。
规范化：先把 `\` 视同分隔符，再归一化 `.` 与 `..`，最后判断是否仍在证据目录内。
以下一律 `traversal` 且**不得打开文件**：含 `..` 段、绝对路径（含盘符、`\\?\`）、正反斜杠混用。含 NUL 字节 → `missing`。

### 2.3 编码
证据文件必须严格 UTF-8。BOM、GB18030、JSON 后附垃圾 → `badjson`。**禁止有损解码**（不得把非法字节换成 `?` 或乱码后继续解析）。

## 3. 取值流水线（所有算子共用）

```
取值(cdir, ev, claim) -> (status, value)
 1  若 ev 非对象或 ev.file 为空                         -> ("no-evidence", None)     [FAIL]
 2  路径检查（§2.2）不通过                              -> ("traversal", None)       [SKIP]
 3  文件不存在                                          -> ("missing", None)         [SKIP]
 4  严格读 JSON 失败                                    -> ("badjson", None)         [SKIP]
 5  按 ev.pointer 解析（§2.1），走空                     -> ("nopointer", None)       [SKIP]
 6  若有 where：
      6a  where.op 不在 {eq,gte,lte,gt,lt} 或缺 field   -> ("badwhere", None)        [SKIP]
      6b  当前值不是列表                                -> ("where-not-list", None)  [SKIP]
      6c  所有行都没有 field 键                         -> ("nofield", None)         [SKIP]
      6d  按 where.op 逐行筛（eq 走严格相等；比较类要求行值为数值）
 7  若有 select：
      7a  当前值不是列表或缺 field/value                -> ("badselect", None)       [SKIP]
      7b  命中 0 行                                     -> ("select-miss", None)     [SKIP]
      7c  命中 >1 行                                    -> ("select-ambiguous", None)[SKIP]
      7d  有 pick 且命中行无该键                        -> ("pick-missing", None)    [SKIP]
      7e  有 pick 取该键值，否则取命中行对象
 8  若有 aggregate：
      8a  aggregate 不在 {sum,mean,max,min,count,count,len}，允许 len 与 count 同义
                                                        -> ("badagg", None)          [SKIP]
      8b  当前值不是列表则包成 [值]
      8c  sum/mean/max/min 且列表无数值元素             -> ("noaggdata", None)       [SKIP]
          "数值元素" = JSON number 且不是布尔：true/false 一律不算数值，
          在数值数组里被跳过（[1,true,2] 求和为 3；[true,false] 求和为 noaggdata）
      8d  count/len → 行数；其余按数学定义
 返回 ("ok", value)
```

`[FAIL]` / `[SKIP]` 标记即该 status 对应的判定；**任何实现不得把 SKIP 当成 PASS 或 FAIL**。

## 4. 算子判定（伪代码）

```
判定(c) -> (verdict, reason)
 0  若 op 不在 §4 的 11 个之内                          -> (FAIL, "unknown-op")
 1  delta_pct：缺 before 或 after 或任一缺 file          -> (FAIL, "no-evidence")
    pct_of：缺 evidence 或 of 或任一缺 file              -> (FAIL, "no-evidence")
    其它算子：缺 evidence 或 evidence 缺 file           -> (FAIL, "no-evidence")
 2  (st, val) = 取值(...)；st != "ok" → (st 对应判定, st)   ← 见 §3 标记
 3  按 op 分派：
```

**O1 `eq`**：`(PASS,"eq-match")` 若 strict_eq(val, expect)，否则 `(FAIL,"eq-mismatch")`。
**O2 `exists`**：`(PASS,"resolved")`（到这一步必然取到值）。
**O3 `gte` / `lte`**：val 非数值 → `(FAIL,"not-numeric")`；否则 `(PASS,"gte-ok"/"lte-ok")` 或 `(FAIL,"gte-violated"/"lte-violated")`。
**O4 `approx_rel`**：val/expect 非数值或缺 tol → `(FAIL,"not-numeric-or-no-tol")`；否则按容差 `(PASS,"within-tol")` / `(FAIL,"beyond-tol")`。
**O5 `sum_eq` / `count_eq`**：val 非数值 → `(FAIL,"agg-not-numeric")`；否则 val 与 expect **精确相等** → `(PASS,"<op>-ok")`，不等 → `(FAIL,"<op>-mismatch")`。
**O6 `count_where`**：这是**计数算子**：
```
  (st, val) = 取值(... , aggregate 强制为 count)   ← 无论 evidence.aggregate 写什么，都以 count 计
  val 非数值                      -> (FAIL,"agg-not-numeric")
  val == expect                   -> (PASS,"count_where-ok")
  否则                            -> (FAIL,"count_where-mismatch")
```
**O7 `select`**
```
  expect 是字符串：strict_eq(val, expect) ? (PASS,"eq-match") : (FAIL,"eq-mismatch")
  expect 是数值：val 非数值 -> (FAIL,"compare-not-numeric")
                 tol = claim.tol 或 0.001
                 |val-expect| <= |expect|*tol ? (PASS,"within-tol") : (FAIL,"beyond-tol")
  expect 是其它类型（对象/数组/布尔/null）：
                 val 非数值 -> (FAIL,"compare-not-numeric")
                 否则按 tol=0.001 比较
```
**O8 `pct_of`**
```
  (s1, part) = 取值(evidence)；s1 != ok -> (SKIP, s1)
  part 是列表 -> part = len(part)        ← 筛行求占比：分子按行数
  part 非数值 -> (FAIL,"compare-not-numeric")
  (s2, total) = 取值(of, aggregate 缺省为 sum)；s2 != ok -> (SKIP, "denominator-"+s2)
  total 非数值或 total == 0 -> (SKIP,"denominator-zero")
  p = part / total * 100；tol = claim.tol 或 0.002
  |p-expect| <= |expect|*tol ? (PASS,"within-tol") : (FAIL,"beyond-tol")
```
**O9 `delta_pct`**
```
  (s1, before)、(s2, after) 分别取值；s1 != ok -> (SKIP,"before-"+s1)；s2 != ok -> (SKIP,"after-"+s2)
  before 或 after 非数值 -> (SKIP,"delta-not-numeric")
  before == 0 -> (SKIP,"before-zero")
  d = (after-before)/before*100；tol 同上默认 0.002；比较同 O8
```

## 5. 严格相等（O1 与 where.eq 共用）

```
strict_eq(a,b):
  isinstance_bool(a) != isinstance_bool(b)      -> False      # true 与 1 不同类
  两者都为数值（且非布尔）                      -> a == b      # 1 与 1.0 相同
  type(a) != type(b)                            -> False
  -> a == b（对象/数组逐值递归）
```

## 6. 理由码全集（逐字使用，连字符，不得改大小写或下划线）
根级（SKIP）：`traversal`、`missing`、`badjson`、`nopointer`、`badwhere`、`where-not-list`、`nofield`、`badselect`、`select-miss`、`select-ambiguous`、`pick-missing`、`badagg`、`noaggdata`、`denominator-zero`、`delta-not-numeric`、`before-zero`
根级（FAIL）：`unknown-op`、`no-evidence`、`not-numeric`、`not-numeric-or-no-tol`、`agg-not-numeric`、`compare-not-numeric`
带前缀（SKIP）：`denominator-<根级码>`、`before-<根级码>`、`after-<根级码>`，实例包括 `denominator-missing`、`denominator-badjson`、`denominator-nopointer`、`before-missing`、`before-badjson`、`after-nopointer`。
判定级：`resolved`、`eq-match`、`eq-mismatch`、`gte-ok`、`gte-violated`、`lte-ok`、`lte-violated`、`within-tol`、`beyond-tol`、`sum_eq-ok`、`sum_eq-mismatch`、`count_eq-ok`、`count_eq-mismatch`、`count_where-ok`、`count_where-mismatch`

## 7. 退出码与封条
退出码：`0` 全 PASS；`1` 有 FAIL；`3` 无 FAIL 但有 SKIP。**有 SKIP 却返回 0 视为不合规。**
封条：`tool`、`verdict`、逐条 `verdicts`（`id/verdict/reason/recomputed/expect`）、被引用证据的 `sha256`。

## 8. 语料与摘要
文件集 = `corpus/cases/<case>/` 下全部文件。摘要：每个文件取 `相对路径 + 0x00 + sha256 + 0x0A`，按路径字节序排序拼接后取 sha256，前缀 `sha256:`。`index.json` 记 `case_count`、`file_count`、逐文件 sha256、`corpus_digest`。

## 9. 五个高频族的正例 / 反例（必须逐条对上）

证据 `ev.json`：`{"repos":[{"full":"a","clones_14d":10},{"full":"b","clones_14d":20}],"flag":true,"empty":[]}`

| # | 族 | 主张（关键字段） | 期望 |
|---|---|---|---|
| F1+ | 通配投影 | `sum_eq`, pointer `repos[*].clones_14d`, aggregate `sum`, expect 30 | `PASS/sum_eq-ok` |
| F1− | 通配投影空集 | `sum_eq`, pointer `empty[*]`, aggregate `sum`, expect 0 | `SKIP/noaggdata` |
| F2+ | count_where 计数 | `count_where`, pointer `repos[*]`, where `{clones_14d,gte,20}`, expect 1 | `PASS/count_where-ok` |
| F2− | 筛字段全缺 | `count_where`, pointer `repos[*]`, where `{nope,eq,1}` | `SKIP/nofield` |
| F2− | 非法 where 算子 | `count_where`, pointer `repos[*]`, where `{full,contains,a}` | `SKIP/badwhere` |
| F3+ | select+pick 数值 | `select`, pointer `repos[*]`, select `{full,a,pick:clones_14d}`, expect 10 | `PASS/within-tol` |
| F3− | select 不命中 | 同上但 `value:"zz"` | `SKIP/select-miss`（不得退化成 `eq-mismatch`） |
| F3− | select 期望为对象 | 同上且 expect `{"x":1}` | `FAIL/compare-not-numeric` |
| F4+ | 行集作分子 | `pct_of`, pointer `repos[*]`, where `{full,eq,a}`, of `{repos[*],count}`, expect 50 | `PASS/within-tol` |
| F4− | 分母为零 | 同上，of pointer `empty[*]`, count | `SKIP/denominator-zero` |
| F5− | 布尔冒充数字 | `eq`, pointer `flag`, expect 1 | `FAIL/eq-mismatch` |

## 10. 合规判据
合规 = 三层一致：`corpus` 人工期望 = 本实现判定 = 参考实现判定，且退出码一致。
