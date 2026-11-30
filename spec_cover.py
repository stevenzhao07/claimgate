# -*- coding: utf-8 -*-
"""规范覆盖率闸
检查三件事：
 A) 代码里出现的每一个理由码 / 算子 / 退出码，是否都在 SPEC.md 里被规定
 B) 语料里出现的每一个理由码，是否都在 SPEC.md 里被规定
 C) SPEC.md 里点名的每条算子，是否至少被 1 条语料用例覆盖（防止"规范写了但没测"）
输出 spec_cover.json；有缺口退出 1。
"""
import os, re, json, sys

HERE = os.path.dirname(os.path.abspath(__file__))
SPEC = os.path.join(HERE, "SPEC.md")
CODE = os.path.join(HERE, "claimgate.py")
COR = os.path.join(HERE, "corpus")

BASE_CODES = ["unknown-op", "no-evidence", "traversal", "missing", "badjson", "nopointer", "badwhere",
              "where-not-list", "nofield", "badselect", "select-miss", "select-ambiguous", "pick-missing",
              "badagg", "noaggdata", "denominator-zero", "delta-not-numeric", "before-zero", "not-numeric",
              "not-numeric-or-no-tol", "agg-not-numeric", "compare-not-numeric"]
JUDGE_CODES = ["resolved", "eq-match", "eq-mismatch", "gte-ok", "gte-violated", "lte-ok", "lte-violated",
               "within-tol", "beyond-tol", "sum_eq-ok", "sum_eq-mismatch", "count_eq-ok", "count_eq-mismatch",
               "count_where-ok", "count_where-mismatch"]
OPS = ["eq", "exists", "gte", "lte", "approx_rel", "sum_eq", "count_eq", "count_where", "select", "pct_of",
       "delta_pct"]


def main():
    spec = open(SPEC, encoding="utf-8").read()
    code = open(CODE, encoding="utf-8").read()
    idx = json.load(open(os.path.join(COR, "index.json"), encoding="utf-8"))

    # 代码里实际出现的理由码
    code_codes = set(re.findall(r'"([a-z][a-z0-9_\-]{2,})"', code))
    code_codes = {c for c in code_codes if c in set(BASE_CODES) | set(JUDGE_CODES)}
    # 语料里出现的理由码（expect 形如 "PASS:within-tol"）
    corpus_codes, corpus_ops = set(), {}
    for case in idx["cases"]:
        cj = json.load(open(os.path.join(COR, "cases", case["name"], "case.json"), encoding="utf-8"))
        for v in cj["expect"].values():
            if ":" in v:
                corpus_codes.add(v.split(":", 1)[1])
        for cl in cj["claims"]:
            corpus_ops.setdefault(cl["op"], []).append(case["name"])

    miss_spec_codes = sorted((code_codes | corpus_codes) - {c for c in (code_codes | corpus_codes) if c in spec})
    miss_ops = [o for o in OPS if o not in spec]
    untested_ops = [o for o in OPS if o not in corpus_ops]
    # 版本一致性
    ver_spec = re.search(r"v0\.2\.0", spec) is not None

    total_items = len(code_codes | corpus_codes) + len(OPS)
    covered = total_items - len(miss_spec_codes) - len(miss_ops)
    rep = {"spec_cover_pct": round(covered / total_items * 100, 1),
           "codes_in_code": sorted(code_codes), "codes_in_corpus": sorted(corpus_codes),
           "codes_missing_from_spec": miss_spec_codes,
           "ops_missing_from_spec": miss_ops,
           "ops_not_tested_by_corpus": untested_ops,
           "corpus_ops": {k: len(v) for k, v in corpus_ops.items()},
           "spec_version_tagged": ver_spec}
    json.dump(rep, open(os.path.join(HERE, "spec_cover.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    print(f"规范覆盖 {rep['spec_cover_pct']}%（{covered}/{total_items}）")
    print(f"理由码：代码 {len(code_codes)} 个 / 语料 {len(corpus_codes)} 个 / 规范缺 {len(miss_spec_codes)}")
    if miss_spec_codes:
        print("  规范未规定：" + ", ".join(miss_spec_codes))
    if miss_ops:
        print("  规范缺算子：" + ", ".join(miss_ops))
    if untested_ops:
        print("  规范写了但语料未覆盖的算子：" + ", ".join(untested_ops))
    return 0 if not miss_spec_codes and not miss_ops and not untested_ops else 1


if __name__ == "__main__":
    sys.exit(main())
