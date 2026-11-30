# -*- coding: utf-8 -*-
"""生成公开一致性语料 corpus/ —— 44 条用例，每条自带人工写定的期望判定。
期望值由人按规格写定（不是跑出来的），两个实现都要对得上它，才算一致。
"""
import os, json, hashlib, shutil

HERE = os.path.dirname(os.path.abspath(__file__))
COR = os.path.join(HERE, "corpus")
CASES = os.path.join(COR, "cases")

EV = {"totals": {"stars": 173, "forks": 12, "views": 3064, "flag": True},
      "repos": [{"full": "z/uibc-core", "clones_14d": 42976},
                {"full": "z/other", "clones_14d": 28564},
                {"full": "z/zero", "clones_14d": 0}],
      "empty": [], "denom_zero": {"v": 0}, "dup": [{"full": "a"}, {"full": "a"}],
      "nums": [1, 2, 3]}


def C(cid, op, pointer, expect, **kw):
    c = {"id": cid, "statement": kw.pop("statement", f"{cid}"), "op": op,
         "evidence": {"file": kw.pop("file", "ev.json"), "pointer": pointer}}
    if "agg" in kw: c["evidence"]["aggregate"] = kw.pop("agg")
    c["expect"] = expect
    c.update(kw)
    return c


CASES_DEF = [
 ("01_eq_pass", [C("A", "eq", "totals.stars", 173)], {}, {"A": "PASS:eq-match"}),
 ("02_eq_mismatch", [C("A", "eq", "totals.stars", 999)], {}, {"A": "FAIL:eq-mismatch"}),
 ("03_bool_vs_int", [C("A", "eq", "totals.flag", 1)], {}, {"A": "FAIL:eq-mismatch"}),
 ("04_str_vs_num", [C("A", "eq", "totals.stars", "173")], {}, {"A": "FAIL:eq-mismatch"}),
 ("05_float_vs_int", [C("A", "eq", "totals.stars", 173.0)], {}, {"A": "PASS:eq-match"}),
 ("06_gte_ok", [C("A", "gte", "totals.forks", 10)], {}, {"A": "PASS:gte-ok"}),
 ("07_gte_violated", [C("A", "gte", "totals.forks", 50)], {}, {"A": "FAIL:gte-violated"}),
 ("08_lte_ok", [C("A", "lte", "totals.views", 5000)], {}, {"A": "PASS:lte-ok"}),
 ("09_approx_within", [C("A", "approx_rel", "totals.views", 3000, tol=0.05)], {}, {"A": "PASS:within-tol"}),
 ("10_approx_beyond", [C("A", "approx_rel", "totals.views", 3000, tol=0.01)], {}, {"A": "FAIL:beyond-tol"}),
 ("11_approx_no_tol", [C("A", "approx_rel", "totals.views", 3000)], {}, {"A": "FAIL:not-numeric-or-no-tol"}),
 ("12_exists_ok", [C("A", "exists", "totals.forks", None)], {}, {"A": "PASS:resolved"}),
 ("13_exists_nopointer", [C("A", "exists", "totals.ghost", None)], {}, {"A": "SKIP:nopointer"}),
 ("14_sum_ok", [C("A", "sum_eq", "repos[*].clones_14d", 71540, agg="sum")], {}, {"A": "PASS:sum_eq-ok"}),
 ("15_sum_mismatch", [C("A", "sum_eq", "repos[*].clones_14d", 70000, agg="sum")], {}, {"A": "FAIL:sum_eq-mismatch"}),
 ("16_count_eq_ok", [C("A", "count_eq", "repos[*]", 3, agg="count")], {}, {"A": "PASS:count_eq-ok"}),
 ("17_count_where_ok", [C("A", "count_where", "repos[*]", 2,
                          where={"field": "clones_14d", "op": "gte", "value": 100})], {}, {"A": "PASS:count_where-ok"}),
 ("18_count_where_mismatch", [C("A", "count_where", "repos[*]", 3,
                                where={"field": "clones_14d", "op": "gte", "value": 100})], {}, {"A": "FAIL:count_where-mismatch"}),
 ("19_count_where_nofield", [C("A", "count_where", "repos[*]", 0,
                               where={"field": "ghost", "op": "eq", "value": 1})], {}, {"A": "SKIP:nofield"}),
 ("20_count_where_gt", [C("A", "count_where", "repos[*]", 1,
                          where={"field": "clones_14d", "op": "gt", "value": 28564})], {}, {"A": "PASS:count_where-ok"}),
 ("21_select_num_ok", [C("A", "select", "repos[*]", 42976,
                         select={"field": "full", "value": "z/uibc-core", "pick": "clones_14d"})], {}, {"A": "PASS:within-tol"}),
 ("22_select_miss", [C("A", "select", "repos[*]", 1,
                       select={"field": "full", "value": "z/ghost", "pick": "clones_14d"})], {}, {"A": "SKIP:select-miss"}),
 ("23_select_ambiguous", [C("A", "select", "dup[*]", "a",
                            select={"field": "full", "value": "a", "pick": "full"})], {}, {"A": "SKIP:select-ambiguous"}),
 ("24_select_str_ok", [C("A", "select", "repos[*]", "z/zero",
                         select={"field": "full", "value": "z/zero", "pick": "full"})], {}, {"A": "PASS:eq-match"}),
 ("25_select_object_fail", [C("A", "select", "repos[*]", 1,
                             select={"field": "full", "value": "z/uibc-core"})], {}, {"A": "FAIL:compare-not-numeric"}),
 ("26_pct_ok", [C("A", "pct_of", "repos[*]", 60.06,
                  select={"field": "full", "value": "z/uibc-core", "pick": "clones_14d"},
                  of={"file": "ev.json", "pointer": "repos[*].clones_14d"})], {}, {"A": "PASS:within-tol"}),
 ("27_pct_mismatch", [C("A", "pct_of", "repos[*]", 50.0,
                        select={"field": "full", "value": "z/uibc-core", "pick": "clones_14d"},
                        of={"file": "ev.json", "pointer": "repos[*].clones_14d"})], {}, {"A": "FAIL:beyond-tol"}),
 ("28_pct_zero_denom", [C("A", "pct_of", "denom_zero.v", 10,
                           of={"file": "ev.json", "pointer": "denom_zero.v"})], {}, {"A": "SKIP:denominator-zero"}),
 ("45_pct_rows_numerator", [C("A", "pct_of", "repos[*]", 33.3333,
                             where={"field": "full", "op": "eq", "value": "z/uibc-core"},
                             of={"file": "ev.json", "pointer": "repos[*]", "aggregate": "count"})],
  {}, {"A": "PASS:within-tol"}),
 ("29_pct_missing_denom", [C("A", "pct_of", "denom_zero.v", 10,
                              of={"file": "gone.json", "pointer": "x"})], {}, {"A": "SKIP:denominator-missing"}),
 ("30_delta_pos", [C("A", "delta_pct", "", 89.1,
                     evidence={"file": "b.json", "pointer": "p.clones"},
                     before={"file": "b.json", "pointer": "p.clones"},
                     after={"file": "a.json", "pointer": "p.clones"})],
  {"b.json": {"p": {"clones": 22727}}, "a.json": {"p": {"clones": 42976}}}, {"A": "PASS:within-tol"}),
 ("31_delta_neg", [C("A", "delta_pct", "", -48.47,
                     evidence={"file": "b.json", "pointer": "sf.clones"},
                     before={"file": "b.json", "pointer": "sf.clones"},
                     after={"file": "a.json", "pointer": "sf.clones"}, tol=0.005)],
  {"b.json": {"sf": {"clones": 1048}}, "a.json": {"sf": {"clones": 540}}}, {"A": "PASS:within-tol"}),
 ("32_delta_before_zero", [C("A", "delta_pct", "", 100, evidence={"file": "ev.json", "pointer": "denom_zero.v"},
                              before={"file": "ev.json", "pointer": "denom_zero.v"},
                              after={"file": "a.json", "pointer": "p.clones"})],
  {"a.json": {"p": {"clones": 42976}}}, {"A": "SKIP:before-zero"}),
 ("33_delta_before_missing", [C("A", "delta_pct", "", 100, evidence={"file": "a.json", "pointer": "p.clones"},
                                 before={"file": "gone.json", "pointer": "p.clones"},
                                 after={"file": "a.json", "pointer": "p.clones"})],
  {"a.json": {"p": {"clones": 42976}}}, {"A": "SKIP:before-missing"}),
 ("34_delta_no_blocks", [{"id": "A", "statement": "A", "op": "delta_pct", "expect": 100}], {}, {"A": "FAIL:no-evidence"}),
 ("35_file_missing", [C("A", "eq", "totals.stars", 173, file="nope.json")], {}, {"A": "SKIP:missing"}),
 ("36_badjson", [C("A", "eq", "totals.stars", 173, file="bad.json")], {"bad.json": "not-json{{"}, {"A": "SKIP:badjson"}),
 ("37_traversal", [C("A", "eq", "totals.stars", 173, file="../../secret.json")], {}, {"A": "SKIP:traversal"}),
 ("38_bad_agg", [C("A", "sum_eq", "repos[*].clones_14d", 1, agg="median")], {}, {"A": "SKIP:badagg"}),
 ("39_bad_where_op", [C("A", "count_where", "repos[*]", 1,
                         where={"field": "clones_14d", "op": "between", "value": 1})], {}, {"A": "SKIP:badwhere"}),
 ("40_no_evidence_field", [{"id": "A", "statement": "A", "op": "eq", "expect": 173}], {}, {"A": "FAIL:no-evidence"}),
 ("41_unknown_op", [{"id": "A", "statement": "A", "op": "between", "expect": 1,
                    "evidence": {"file": "ev.json", "pointer": "totals.stars"}}], {}, {"A": "FAIL:unknown-op"}),
 ("42_empty_sum", [C("A", "sum_eq", "empty[*]", 0, agg="sum")], {}, {"A": "SKIP:noaggdata"}),
 ("43_count_empty", [C("A", "count_eq", "empty[*]", 0, agg="count")], {}, {"A": "PASS:count_eq-ok"}),
 ("44_mean", [C("A", "approx_rel", "nums[*]", 2.0, agg="mean", tol=0.01)], {}, {"A": "PASS:within-tol"}),
 ("46_wildcard_sum", [C("A", "sum_eq", "repos[*].clones_14d", 71540, agg="sum")], {}, {"A": "PASS:sum_eq-ok"}),
 ("47_wildcard_nokey", [C("A", "sum_eq", "rows[*].clones_14d", 0, agg="sum", file="norows.json")],
  {"norows.json": {"rows": [{"x": 1}, {"x": 2}]}}, {"A": "SKIP:noaggdata"}),
 ("48_agg_max", [C("A", "approx_rel", "nums[*]", 3, agg="max", tol=0.01)], {}, {"A": "PASS:within-tol"}),
 ("49_agg_min", [C("A", "approx_rel", "nums[*]", 1, agg="min", tol=0.01)], {}, {"A": "PASS:within-tol"}),
 ("50_agg_mean_direct", [C("A", "approx_rel", "nums[*]", 2, agg="mean", tol=0.01)], {}, {"A": "PASS:within-tol"}),
 ("51_select_ambiguous", [C("A", "select", "dup[*]", 1, select={"field": "full", "value": "a"})],
  {}, {"A": "SKIP:select-ambiguous"}),
 ("52_select_miss", [C("A", "select", "repos[*]", 1, select={"field": "full", "value": "zz"})],
  {}, {"A": "SKIP:select-miss"}),
 ("53_select_pick_missing", [C("A", "select", "repos[*]", 1,
                               select={"field": "full", "value": "z/uibc-core", "pick": "nope"})],
  {}, {"A": "SKIP:pick-missing"}),
 ("54_select_str", [C("A", "select", "repos[*]", "z/uibc-core",
                      select={"field": "full", "value": "z/uibc-core", "pick": "full"})],
  {}, {"A": "PASS:eq-match"}),
 ("55_where_not_list", [C("A", "count_where", "totals.stars", 1,
                          where={"field": "stars", "op": "eq", "value": 173})], {}, {"A": "SKIP:where-not-list"}),
 ("56_exists_empty_list", [C("A", "exists", "empty[*]", True)], {}, {"A": "PASS:resolved"}),
 ("57_count_eq_len", [C("A", "count_eq", "repos[*]", 3, agg="len")], {}, {"A": "PASS:count_eq-ok"}),
 ("58_unicode_value", [C("A", "eq", "txt", "中文", file="unicode.json")],
  {"unicode.json": {"txt": "中文", "num": 7}}, {"A": "PASS:eq-match"}),
 ("59_unicode_filename", [C("A", "eq", "v", 9, file="证据.json")],
  {"证据.json": {"v": 9}}, {"A": "PASS:eq-match"}),
 ("60_deep_pointer", [C("A", "eq", "a.b.c.d.e", 5, file="deep.json")],
  {"deep.json": {"a": {"b": {"c": {"d": {"e": 5}}}}}}, {"A": "PASS:eq-match"}),
 ("61_whole_object_eq", [C("A", "eq", "totals", {"stars": 173, "forks": 12, "views": 3064, "flag": True})],
  {}, {"A": "PASS:eq-match"}),
 ("62_bool_true_eq", [C("A", "eq", "totals.flag", True)], {}, {"A": "PASS:eq-match"}),
 ("63_bool_vs_one", [C("A", "eq", "totals.flag", 1)], {}, {"A": "FAIL:eq-mismatch"}),
 ("64_str_vs_num", [C("A", "eq", "totals.stars", "173")], {}, {"A": "FAIL:eq-mismatch"}),
 ("65_mixed_three", [C("A", "eq", "totals.stars", 173),
                     C("B", "eq", "totals.stars", 999),
                     C("C", "eq", "missing.key", 1)],
  {}, {"A": "PASS:eq-match", "B": "FAIL:eq-mismatch", "C": "SKIP:nopointer"}),
 ("66_tol_override", [C("A", "approx_rel", "nums[*]", 6.5, agg="sum", tol=0.1)], {}, {"A": "PASS:within-tol"}),
 ("67_approx_beyond", [C("A", "approx_rel", "nums[*]", 6, agg="sum", tol=0.001)], {}, {"A": "PASS:within-tol"}),
 ("68_gte_exact", [C("A", "gte", "totals.stars", 173)], {}, {"A": "PASS:gte-ok"}),
 ("69_lte_violated", [C("A", "lte", "totals.stars", 100)], {}, {"A": "FAIL:lte-violated"}),
 ("70_delta_before_missing", [{"id": "A", "statement": "A", "op": "delta_pct", "expect": 10,
                              "before": {"file": "gone.json", "pointer": "v"},
                              "after": {"file": "ev.json", "pointer": "totals.stars"}}],
  {}, {"A": "SKIP:before-missing"}),
 ("71_badselect", [C("A", "select", "repos[*]", 1, select={"field": "full"})], {}, {"A": "SKIP:badselect"}),
 ("72_delta_not_numeric", [{"id": "A", "statement": "A", "op": "delta_pct", "expect": 10,
                            "before": {"file": "ev.json", "pointer": "totals"},
                            "after": {"file": "ev.json", "pointer": "totals.stars"}}],
  {}, {"A": "SKIP:delta-not-numeric"}),
 ("73_not_numeric", [C("A", "gte", "txt", 1, file="unicode.json")],
  {"unicode.json": {"txt": "中文", "num": 7}}, {"A": "FAIL:not-numeric"}),
 ("74_agg_not_numeric", [C("A", "sum_eq", "txt", 1, file="unicode.json")],
  {"unicode.json": {"txt": "中文", "num": 7}}, {"A": "FAIL:agg-not-numeric"}),
 ("75_count_eq_mismatch", [C("A", "count_eq", "repos[*]", 4, agg="count")], {}, {"A": "FAIL:count_eq-mismatch"}),
 ("76_after_nopointer", [{"id": "A", "statement": "A", "op": "delta_pct", "expect": 10,
                          "before": {"file": "ev.json", "pointer": "totals.stars"},
                          "after": {"file": "ev.json", "pointer": "nope"}}],
  {}, {"A": "SKIP:after-nopointer"}),
 ("77_before_badjson", [{"id": "A", "statement": "A", "op": "delta_pct", "expect": 10,
                         "before": {"file": "bad.json", "pointer": "v"},
                         "after": {"file": "ev.json", "pointer": "totals.stars"}}],
  {"bad.json": "not-json{{"}, {"A": "SKIP:before-badjson"}),
 ("78_select_tol_band", [C("A", "select", "rows[*]", 10.05,
                           select={"field": "full", "value": "a", "pick": "v"}, file="tol.json")],
  {"tol.json": {"rows": [{"full": "a", "v": 10}, {"full": "b", "v": 10}]}}, {"A": "FAIL:beyond-tol"}),
 ("79_pct_tol_band", [{"id": "A", "statement": "A", "op": "pct_of", "expect": 100,
                       "evidence": {"file": "pcttol.json", "pointer": "a.v"},
                       "of": {"file": "pcttol.json", "pointer": "b.w", "aggregate": "sum"}}],
  {"pcttol.json": {"a": {"v": 201}, "b": {"w": 200}}}, {"A": "FAIL:beyond-tol"}),
 ("80_where_gte_equal", [C("A", "count_where", "repos[*]", 3,
                           where={"field": "clones_14d", "op": "gte", "value": 0})], {}, {"A": "PASS:count_where-ok"}),
 ("81_sum_with_bool_inside", [{"id": "A", "statement": "A", "op": "sum_eq", "expect": 3,
                               "evidence": {"file": "boolsum.json", "pointer": "stack[*].v", "aggregate": "sum"}}],
  {"boolsum.json": {"stack": [{"v": 1}, {"v": True}, {"v": 2}]}}, {"A": "PASS:sum_eq-ok"}),
 ("82_sum_only_bools", [{"id": "A", "statement": "A", "op": "sum_eq", "expect": 0,
                         "evidence": {"file": "boolonly.json", "pointer": "stack[*].v", "aggregate": "sum"}}],
  {"boolonly.json": {"stack": [{"v": True}, {"v": False}]}}, {"A": "SKIP:noaggdata"}),
]

BAD_JSON_RAW = {"bad.json": "not-json{{"}


def main():
    if os.path.isdir(CASES):
        shutil.rmtree(CASES)
    os.makedirs(CASES)
    files_idx = []
    for name, claims, extra_ev, expect in CASES_DEF:
        d = os.path.join(CASES, name)
        os.makedirs(d)
        ev_files = {"ev.json": EV}
        ev_files.update(extra_ev)
        for fname, obj in ev_files.items():
            with open(os.path.join(d, fname), "w", encoding="utf-8") as f:
                if isinstance(obj, str):
                    f.write(obj)
                else:
                    json.dump(obj, f, ensure_ascii=False)
        case = {"name": name, "claims": claims, "expect": expect}
        p = os.path.join(d, "case.json")
        json.dump(case, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        # 记录本用例全部文件
        for f in sorted(os.listdir(d)):
            rel = f"{name}/{f}"
            h = hashlib.sha256(open(os.path.join(d, f), "rb").read()).hexdigest()
            files_idx.append({"path": rel, "sha256": h})

    # 语料摘要（与 AER-1 同构：path + NUL + sha256 + LF，按 ASCII 路径排序）
    buf = bytearray()
    for it in sorted(files_idx, key=lambda z: z["path"].encode()):
        buf += it["path"].encode() + b"\x00" + it["sha256"].encode() + b"\n"
    digest = "sha256:" + hashlib.sha256(bytes(buf)).hexdigest()

    idx = {"format": "claimgate-corpus/1", "tool_version": "0.2.0",
           "case_count": len(CASES_DEF), "file_count": len(files_idx),
           "digest_algorithm": "SHA-256 of UTF-8 concat of path + NUL + lowercase sha256 of file bytes + LF, sorted by path",
           "corpus_digest": digest,
           "expect_note": "expect 由人按规格写定，两个实现都必须对得上它",
           "cases": [{"name": n, "checks": len(c), "expect": e} for n, c, _, e in CASES_DEF],
           "files": files_idx}
    json.dump(idx, open(os.path.join(COR, "index.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"语料生成：{len(CASES_DEF)} 用例 / {len(files_idx)} 文件")
    print(f"corpus_digest = {digest}")


if __name__ == "__main__":
    main()
