# -*- coding: utf-8 -*-
"""语料覆盖矩阵：算子覆盖、理由码覆盖、判定分布、每算子用例数。输出 coverage.json。"""
import os, json
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
COR = os.path.join(HERE, "corpus")
OPS = ["eq", "exists", "gte", "lte", "approx_rel", "sum_eq", "count_eq", "count_where", "select", "pct_of",
       "delta_pct"]
CODES = ["unknown-op", "no-evidence", "traversal", "missing", "badjson", "nopointer", "badwhere", "where-not-list",
         "nofield", "badselect", "select-miss", "select-ambiguous", "pick-missing", "badagg", "noaggdata",
         "denominator-zero", "delta-not-numeric", "before-zero", "not-numeric", "not-numeric-or-no-tol",
         "agg-not-numeric", "compare-not-numeric", "resolved", "eq-match", "eq-mismatch", "gte-ok", "gte-violated",
         "lte-ok", "lte-violated", "within-tol", "beyond-tol", "sum_eq-ok", "sum_eq-mismatch", "count_eq-ok",
         "count_eq-mismatch", "count_where-ok", "count_where-mismatch", "denominator-missing", "before-missing",
         "after-nopointer", "before-badjson"]


def main():
    idx = json.load(open(os.path.join(COR, "index.json"), encoding="utf-8"))
    op_cnt, code_cnt, verdict_cnt = Counter(), Counter(), Counter()
    for case in idx["cases"]:
        cj = json.load(open(os.path.join(COR, "cases", case["name"], "case.json"), encoding="utf-8"))
        for c in cj["claims"]:
            op_cnt[c["op"]] += 1
        for v in cj["expect"].values():
            parts = v.split(":", 1)
            verdict_cnt[parts[0]] += 1
            if len(parts) > 1:
                code_cnt[parts[1]] += 1

    ops_missing = [o for o in OPS if op_cnt[o] == 0]
    codes_missing = [c for c in CODES if code_cnt[c] == 0]
    rep = {"cases": idx["case_count"], "files": idx["file_count"], "corpus_digest": idx["corpus_digest"],
           "checks_total": sum(len(json.load(open(os.path.join(COR, "cases", c["name"], "case.json"),
                                                   encoding="utf-8"))["claims"]) for c in idx["cases"]),
           "ops_covered": f"{len(OPS) - len(ops_missing)}/{len(OPS)}",
           "ops_missing": ops_missing, "ops_per_case": dict(op_cnt),
           "codes_covered": f"{len(CODES) - len(codes_missing)}/{len(CODES)}",
           "codes_missing": codes_missing,
           "verdict_dist": dict(verdict_cnt), "code_dist": dict(code_cnt)}
    json.dump(rep, open(os.path.join(HERE, "coverage.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"用例 {rep['cases']} / 文件 {rep['files']} / 检查点 {rep['checks_total']}")
    print(f"算子覆盖 {rep['ops_covered']}；理由码覆盖 {rep['codes_covered']}")
    print("判定分布：" + ", ".join(f"{k}={v}" for k, v in verdict_cnt.items()))
    if ops_missing:
        print("未覆盖算子：" + ", ".join(ops_missing))
    if codes_missing:
        print("未覆盖理由码：" + ", ".join(codes_missing))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
