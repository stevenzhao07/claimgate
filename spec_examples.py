# -*- coding: utf-8 -*-
"""用参考实现逐条跑 §9 的 11 个正/反例，确认规范里写的期望与实现一致（规范不能自说自话）。"""
import os, sys, json, subprocess, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REF = os.path.join(HERE, "claimgate.py")
EV = {"repos": [{"full": "a", "clones_14d": 10}, {"full": "b", "clones_14d": 20}],
      "flag": True, "empty": []}


def ev(pointer, aggregate=None, where=None):
    d = {"file": "ev.json", "pointer": pointer}
    if aggregate:
        d["aggregate"] = aggregate
    if where:
        d["where"] = where
    return d


CASES = [
    ("F1+", {"op": "sum_eq", "evidence": ev("repos[*].clones_14d", "sum"), "expect": 30}, "PASS", "sum_eq-ok"),
    ("F1-", {"op": "sum_eq", "evidence": ev("empty[*]", "sum"), "expect": 0}, "SKIP", "noaggdata"),
    ("F2+", {"op": "count_where", "evidence": ev("repos[*]"),
             "where": {"field": "clones_14d", "op": "gte", "value": 20}, "expect": 1},
     "PASS", "count_where-ok"),
    ("F2-nofield", {"op": "count_where", "evidence": ev("repos[*]"),
                    "where": {"field": "nope", "op": "eq", "value": 1}, "expect": 1}, "SKIP", "nofield"),
    ("F2-badwhere", {"op": "count_where", "evidence": ev("repos[*]"),
                     "where": {"field": "full", "op": "contains", "value": "a"}, "expect": 1}, "SKIP", "badwhere"),
    ("F3+", {"op": "select", "evidence": ev("repos[*]"),
             "select": {"field": "full", "value": "a", "pick": "clones_14d"}, "expect": 10},
     "PASS", "within-tol"),
    ("F3-miss", {"op": "select", "evidence": ev("repos[*]"),
                 "select": {"field": "full", "value": "zz", "pick": "clones_14d"}, "expect": 10},
     "SKIP", "select-miss"),
    ("F3-object", {"op": "select", "evidence": ev("repos[*]"),
                   "select": {"field": "full", "value": "a", "pick": "clones_14d"}, "expect": {"x": 1}},
     "FAIL", "compare-not-numeric"),
    ("F4+", {"op": "pct_of", "evidence": ev("repos[*]", where={"field": "full", "op": "eq", "value": "a"}),
             "of": ev("repos[*]", "count"), "expect": 50}, "PASS", "within-tol"),
    ("F4-zero", {"op": "pct_of", "evidence": ev("repos[*]", where={"field": "full", "op": "eq", "value": "a"}),
                 "of": ev("empty[*]", "count"), "expect": 50}, "SKIP", "denominator-zero"),
    ("F5", {"op": "eq", "evidence": ev("flag"), "expect": 1}, "FAIL", "eq-mismatch"),
]


def main():
    d = tempfile.mkdtemp()
    json.dump(EV, open(os.path.join(d, "ev.json"), "w", encoding="utf-8"))
    claims = [dict(c, id=n, statement=n) for n, c, _, _ in CASES]
    json.dump({"subject": "spec-examples", "claims": claims},
              open(os.path.join(d, "claims.json"), "w", encoding="utf-8"), ensure_ascii=False)
    subprocess.run([sys.executable, REF, "check", "claims.json", "--seal", "s.json"], cwd=d,
                   capture_output=True, text=True, encoding="utf-8")
    r = json.load(open(os.path.join(d, "s.json"), encoding="utf-8"))
    got = {x["id"]: (x["verdict"], x["reason"]) for x in r["verdicts"]}
    bad = 0
    for n, _, v, reason in CASES:
        ok = got.get(n) == (v, reason)
        bad += 0 if ok else 1
        print(f"  {'OK ' if ok else 'XX '}{n:14s} 规范={v}/{reason:20s} 实现={got.get(n)}")
    print(f"规范示例与实现一致：{len(CASES) - bad}/{len(CASES)}")
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
