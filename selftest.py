# -*- coding: utf-8 -*-
"""claimgate v0.2 自测：30 个夹具，逐个断言退出码与原因码。
覆盖 v0.1 的 15 条 + v0.2 新增算子（count_where / select / pct_of / delta_pct）的 15 条。
运行： python selftest.py
"""
import os, json, subprocess, sys, tempfile, shutil

HERE = os.path.dirname(os.path.abspath(__file__))
CG = os.path.join(HERE, "claimgate.py")

EV_OK = {"totals": {"stars": 173, "forks": 12, "views": 3064, "flag": True},
         "repos": [{"full": "z/uibc-core", "clones_14d": 42976},
                   {"full": "z/other", "clones_14d": 28564},
                   {"full": "z/zero", "clones_14d": 0}],
         "empty": [], "denom_zero": {"v": 0}, "dup": [{"full": "a"}, {"full": "a"}]}
BEFORE = {"p": {"clones": 22727}, "sf": {"clones": 1048}}
AFTER = {"p": {"clones": 42976}, "sf": {"clones": 540}}


def run(claims, ev=EV_OK, extra=None):
    d = tempfile.mkdtemp()
    if ev is not None:
        json.dump(ev, open(os.path.join(d, "ev.json"), "w", encoding="utf-8"), ensure_ascii=False)
    for name, obj in (extra or {}).items():
        json.dump(obj, open(os.path.join(d, name), "w", encoding="utf-8"), ensure_ascii=False)
    json.dump({"claims": claims}, open(os.path.join(d, "claims.json"), "w", encoding="utf-8"), ensure_ascii=False)
    p = subprocess.run([sys.executable, CG, "check", os.path.join(d, "claims.json")],
                       capture_output=True, text=True, encoding="utf-8")
    return p.returncode, p.stdout + p.stderr, d


def C(cid, op, pointer, expect, file="ev.json", agg=None, tol=None, evidence=True, **kw):
    c = {"id": cid, "statement": f"{cid} 断言", "op": op, "expect": expect}
    if evidence:
        c["evidence"] = {"file": file, "pointer": pointer}
        if agg: c["evidence"]["aggregate"] = agg
    if tol is not None: c["tol"] = tol
    c.update(kw)
    return c


CASES = [
 # ---- v0.1 遗留 15 条 ----
 ("T01 全 PASS", [C("A", "eq", "totals.stars", 173), C("B", "sum_eq", "repos[*].clones_14d", 71540, agg="sum")], 0, None),
 ("T02 证据文件缺失", [C("A", "eq", "totals.stars", 173, file="nope.json")], 3, "missing"),
 ("T03 指针不存在", [C("A", "eq", "totals.n_ghost", 1)], 3, "nopointer"),
 ("T04 bool 冒充 1", [C("A", "eq", "totals.flag", 1)], 1, "eq-mismatch"),
 ("T05 字符串冒充数字", [C("A", "eq", "totals.stars", "173")], 1, "eq-mismatch"),
 ("T06 数值不符", [C("A", "eq", "totals.stars", 999)], 1, "eq-mismatch"),
 ("T07 无 evidence 字段", [C("A", "eq", "totals.stars", 173, evidence=False)], 1, "no-evidence"),
 ("T08 路径穿越", [C("A", "eq", "totals.stars", 173, file="../../secret.json")], 3, "traversal"),
 ("T09 聚合无数据", [C("A", "sum_eq", "empty[*]", 0, agg="sum")], 3, "noaggdata"),
 ("T10 容差越界", [C("A", "approx_rel", "totals.views", 3000, tol=0.01)], 1, "beyond-tol"),
 ("T11 容差内", [C("A", "approx_rel", "totals.views", 3000, tol=0.05)], 0, None),
 ("T12 存在性", [C("A", "exists", "totals.forks", None)], 0, None),
 ("T13 未知算子", [C("A", "between", "totals.stars", 173)], 1, "unknown-op"),
 ("T14 gte 违规", [C("A", "gte", "totals.forks", 50)], 1, "gte-violated"),
 # ---- v0.2 新增：条件计数 ----
 ("T15 count_where 命中", [C("A", "count_where", "repos[*]", 2,
                             where={"field": "clones_14d", "op": "gte", "value": 100})], 0, "count_where-ok"),
 ("T16 count_where 不符", [C("A", "count_where", "repos[*]", 3,
                             where={"field": "clones_14d", "op": "gte", "value": 100})], 1, "count_where-mismatch"),
 ("T17 count_where 字段不存在", [C("A", "count_where", "repos[*]", 0,
                                   where={"field": "ghost", "op": "eq", "value": 1})], 3, "nofield"),
 ("T18 count_where 等于筛选", [C("A", "count_where", "repos[*]", 1,
                                where={"field": "full", "op": "eq", "value": "z/uibc-core"})], 0, None),
 # ---- v0.2 新增：按名选取 ----
 ("T19 select 取值", [C("A", "select", "repos[*]", 42976,
                       select={"field": "full", "value": "z/uibc-core", "pick": "clones_14d"})], 0, "within-tol"),
 ("T20 select 找不到", [C("A", "select", "repos[*]", 1,
                          select={"field": "full", "value": "z/ghost", "pick": "clones_14d"})], 3, "select-miss"),
 ("T21 select 命中多行", [C("A", "select", "dup[*]", 1,
                            select={"field": "full", "value": "a", "pick": "full"}, file="ev.json")], 3, "select-ambiguous"),
 # ---- v0.2 新增：占比 ----
 ("T22 pct_of 命中", [C("A", "pct_of", "repos[*]", 60.06,
                        select={"field": "full", "value": "z/uibc-core", "pick": "clones_14d"},
                        of={"file": "ev.json", "pointer": "repos[*].clones_14d"})], 0, "within-tol"),
 ("T23 pct_of 数值不符", [C("A", "pct_of", "repos[*]", 50.0,
                            select={"field": "full", "value": "z/uibc-core", "pick": "clones_14d"},
                            of={"file": "ev.json", "pointer": "repos[*].clones_14d"})], 1, "beyond-tol"),
 ("T24 pct_of 分母为零", [C("A", "pct_of", "denom_zero.v", 10,
                            of={"file": "ev.json", "pointer": "denom_zero.v"})], 3, "denominator-zero"),
 # ---- v0.2 新增：环比 ----
 ("T25 delta_pct 命中 +89.1%", [C("A", "delta_pct", None, 89.1, evidence=False,
                                  before={"file": "b.json", "pointer": "p.clones"},
                                  after={"file": "a.json", "pointer": "p.clones"})], 0, "within-tol"),
 ("T26 delta_pct 负值 −48.5%", [C("A", "delta_pct", None, -48.47, evidence=False,
                                  before={"file": "b.json", "pointer": "sf.clones"},
                                  after={"file": "a.json", "pointer": "sf.clones"}, tol=0.005)], 0, "within-tol"),
 ("T27 delta_pct 基数零", [C("A", "delta_pct", None, 100, evidence=False,
                             before={"file": "ev.json", "pointer": "denom_zero.v"},
                             after={"file": "a.json", "pointer": "p.clones"})], 3, "before-zero"),
 ("T28 delta_pct 缺前值文件", [C("A", "delta_pct", None, 100, evidence=False,
                                 before={"file": "gone.json", "pointer": "p.clones"},
                                 after={"file": "a.json", "pointer": "p.clones"})], 3, "before-missing"),
 ("T29 delta_pct 无证据块", [C("A", "delta_pct", None, 100, evidence=False)], 1, "no-evidence"),
]

EXTRA = {"b.json": BEFORE, "a.json": AFTER}


def main():
    ok, fails = 0, []
    for name, claims, want_exit, want_reason in CASES:
        rc, out, d = run(claims, EV_OK, EXTRA)
        good = (rc == want_exit) and (want_reason is None or want_reason in out)
        print(f"  {'PASS' if good else 'XX  '} {name:26s} exit={rc} 期望={want_exit}")
        if good:
            ok += 1
        else:
            fails.append((name, rc, [l for l in out.strip().splitlines() if l.strip().startswith(('FAIL', 'SKIP', 'PASS'))][:2]))
        shutil.rmtree(d, ignore_errors=True)

    # T30 封条 + 事后改证据
    d = tempfile.mkdtemp()
    json.dump(EV_OK, open(os.path.join(d, "ev.json"), "w", encoding="utf-8"), ensure_ascii=False)
    json.dump({"claims": [C("A", "eq", "totals.stars", 173)]},
              open(os.path.join(d, "claims.json"), "w", encoding="utf-8"), ensure_ascii=False)
    rp = os.path.join(d, "r.json")
    subprocess.run([sys.executable, CG, "check", os.path.join(d, "claims.json"), "--seal", rp], capture_output=True)
    v1 = subprocess.run([sys.executable, CG, "verify", rp], capture_output=True)
    ev = json.load(open(os.path.join(d, "ev.json"), encoding="utf-8"))
    ev["totals"]["stars"] = 172
    json.dump(ev, open(os.path.join(d, "ev.json"), "w", encoding="utf-8"))
    v2 = subprocess.run([sys.executable, CG, "verify", rp], capture_output=True)
    good = (v1.returncode == 0 and v2.returncode == 1)
    print(f"  {'PASS' if good else 'XX  '} {'T30 封条+事后改证':26s} 改前={v1.returncode}(期望0) 改后={v2.returncode}(期望1)")
    if good: ok += 1
    else: fails.append(("T30", v1.returncode, v2.returncode))
    shutil.rmtree(d, ignore_errors=True)

    total = len(CASES) + 1
    print(f"\n合计 {ok}/{total} 按规格命中")
    for f in fails:
        print("  未命中：", f)
    return 0 if ok == total else 1


if __name__ == "__main__":
    sys.exit(main())
