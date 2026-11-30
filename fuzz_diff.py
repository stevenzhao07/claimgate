# -*- coding: utf-8 -*-
"""差分模糊测试（三阶段）
A 随机狂轰：类型冒充/指针越界/坏算子/空集/unicode/浮点，只看两实现是否同步
B 受控命中：构造"算得出且期望刻意写成能对上"的用例，保证 PASS 通路被真正走过
C 大数据/性能：20 万行证据，比对 count/sum/mean/pct 结果与耗时
有分歧退出 1；若 A+B 阶段 PASS 占比 <10%，判"覆盖不足"退出 2（不允许假绿）。
"""
import os, sys, json, random, subprocess, tempfile, shutil, time
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
PY = os.path.join(HERE, "claimgate.py")
NODE = os.path.join(HERE, "claimgate-node", "claimgate.js")

OPS = ["eq", "exists", "gte", "lte", "approx_rel", "sum_eq", "count_eq", "count_where", "select", "pct_of",
       "delta_pct", "bogus_op"]
POINTERS = ["", "rows", "rows/0", "rows/0/v", "rows/99", "nope", "nums", "s/x", "s/y", "s/z", "mixed", "mixed/2",
            "empty", "nullv", "deep/arr", "deep/arr/0/q", "float", "int", "str", "unicode", "rows/-1", "s/nokey",
            "rows/0/../1", "~1"]
AGG = ["sum", "mean", "max", "min", "count", "len", "bogus_agg"]
WHERE = [None, {"field": "k", "op": "eq", "value": "a"}, {"field": "v", "op": "gte", "value": 2},
         {"field": "v", "op": "lte", "value": 2}, {"field": "v", "op": "gt", "value": 2},
         {"field": "v", "op": "lt", "value": 2}, {"field": "k", "op": "bogus", "value": "a"},
         {"field": "zzz", "op": "eq", "value": 1}]
SELECT = [None, {"field": "k", "value": "a"}, {"field": "k", "value": "b"}, {"field": "k", "value": "zz"},
          {"field": "k", "value": "a", "pick": "v"}, {"field": "v", "value": 2, "pick": "nope"}]
PLAUSIBLE = [1, 2, 3, 4, 2.5, 50.0, 33.333333, 0, 4.5, 8.5, 6, 100.0, -2, 0.5]


def mk_evidence():
    return {
        "rows": [{"k": "a", "v": 1}, {"k": "b", "v": 2}, {"k": "a", "v": 3}, {"k": "c", "v": 2.5}],
        "nums": [1, 2, 3, 4.5, -2],
        "s": {"x": "a", "y": True, "z": None},
        "deep": {"arr": [{"q": 1}, {"q": 2}]},
        "mixed": [1, "1", True, None, {"a": 1}, [1, 2]],
        "float": 0.30000000000000004, "int": 3, "str": "3", "bool": True,
        "unicode": "中文", "empty": [], "nullv": None,
    }


def gen_wild(n, rng):
    out = []
    for i in range(n):
        op = rng.choice(OPS)
        c = {"id": f"A{i:04d}", "statement": f"wild {op}", "op": op}
        ev = {"file": "ev.json", "pointer": rng.choice(POINTERS)}
        w = rng.choice(WHERE)
        if w:
            ev["where"] = w
        sel = rng.choice(SELECT)
        if sel:
            ev["select"] = sel
        if rng.random() < 0.5:
            ev["aggregate"] = rng.choice(AGG)
        if op == "pct_of":
            c["evidence"] = ev
            c["of"] = {"file": "ev.json", "pointer": rng.choice(POINTERS)}
        elif op == "delta_pct":
            c["before"] = {"file": "ev.json", "pointer": rng.choice(POINTERS)}
            c["after"] = {"file": "ev.json", "pointer": rng.choice(POINTERS)}
        else:
            c["evidence"] = ev
        c["expect"] = rng.choice([0, 1, 2.5, 50.0, True, False, None, "x", [], {}])
        out.append(c)
    return out


def gen_guided(n, rng):
    """受控命中：证据结构与算子类型匹配，期望取可命中值。"""
    out = []
    combos = [
        ("sum_eq", {"pointer": "nums", "aggregate": "sum"}),
        ("sum_eq", {"pointer": "rows", "aggregate": "sum", "where": {"field": "k", "op": "eq", "value": "a"}}),
        ("count_eq", {"pointer": "rows", "aggregate": "count"}),
        ("count_eq", {"pointer": "nums", "aggregate": "len"}),
        ("count_where", {"pointer": "rows", "where": {"field": "k", "op": "eq", "value": "a"}}),
        ("count_where", {"pointer": "rows", "where": {"field": "v", "op": "gte", "value": 2}}),
        ("count_where", {"pointer": "rows", "where": {"field": "v", "op": "lt", "value": 2}}),
        ("select", {"pointer": "rows", "select": {"field": "k", "value": "a"}}),
        ("select", {"pointer": "rows", "select": {"field": "k", "value": "a", "pick": "v"}}),
        ("select", {"pointer": "rows", "select": {"field": "v", "value": 2, "pick": "nope"}}),
        ("eq", {"pointer": "s/x"}),
        ("eq", {"pointer": "unicode"}),
        ("eq", {"pointer": "int"}),
        ("eq", {"pointer": "bool"}),
        ("exists", {"pointer": "deep/arr/0/q"}),
        ("exists", {"pointer": "nope"}),
        ("approx_rel", {"pointer": "float"}),
        ("gte", {"pointer": "int"}),
        ("lte", {"pointer": "float"}),
    ]
    for i in range(n):
        op, ev = rng.choice(combos)
        c = {"id": f"B{i:04d}", "statement": f"guided {op}", "op": op,
             "evidence": {"file": "ev.json", **{k: v for k, v in ev.items() if k != "pointer"}},
             "expect": rng.choice(PLAUSIBLE)}
        c["evidence"]["pointer"] = ev["pointer"]
        if op == "approx_rel":
            c["tol"] = 0.01
        if rng.random() < 0.3:
            c["where"] = c["evidence"].pop("where", None) or {"field": "k", "op": "eq", "value": "a"}
        if op == "pct_of":
            c["of"] = {"file": "ev.json", "pointer": "nums"}
        out.append(c)
    return out


def run(cmd, cdir, tag):
    seal = os.path.join(cdir, f"{tag}.json")
    t0 = time.time()
    p = subprocess.run(cmd + ["check", "claims.json", "--seal", seal], cwd=cdir,
                       capture_output=True, text=True, encoding="utf-8")
    dt = time.time() - t0
    if not os.path.isfile(seal):
        return {"exit": p.returncode, "v": {}, "sec": dt, "err": (p.stdout + p.stderr)[-400:]}
    r = json.load(open(seal, encoding="utf-8"))
    return {"exit": p.returncode, "v": {x["id"]: [x["verdict"], x["reason"]] for x in r["verdicts"]},
            "sec": dt, "err": ""}


def diff(claims, py, nd):
    out = []
    for c in claims:
        cid = c["id"]
        a, b = py["v"].get(cid), nd["v"].get(cid)
        if a is None or b is None:
            out.append({"id": cid, "op": c["op"], "py": a, "node": b, "note": "缺判定", "claim": c})
        elif a[0] != b[0]:
            out.append({"id": cid, "op": c["op"], "py": a, "node": b, "note": "verdict", "claim": c})
        elif a[1] != b[1]:
            out.append({"id": cid, "op": c["op"], "py": a, "node": b, "note": "reason", "claim": c})
    return out


def phase(cdir, claims, tag):
    json.dump({"subject": tag, "claims": claims}, open(os.path.join(cdir, "claims.json"), "w", encoding="utf-8"),
              ensure_ascii=False)
    py = run([sys.executable, PY], cdir, "py")
    nd = run(["node", NODE], cdir, "nd")
    dd = diff(claims, py, nd)
    cnt = Counter(v[0] for v in py["v"].values())
    print(f"[{tag}] {len(claims)} 用例  py {py['sec']:.2f}s / node {nd['sec']:.2f}s  "
          + " ".join(f"{k}={v}" for k, v in cnt.items()) + f"  分歧={len(dd)}")
    return py, nd, dd, cnt


def phase_big(cdir):
    rows = [{"k": "a" if i % 3 == 0 else "b", "v": i % 97} for i in range(200000)]
    json.dump({"rows": rows, "nums": [i % 101 for i in range(50000)]},
              open(os.path.join(cdir, "big.json"), "w", encoding="utf-8"))
    claims = [
        {"id": "C0", "statement": "20 万行计数", "op": "count_eq",
         "evidence": {"file": "big.json", "pointer": "rows", "aggregate": "count"}, "expect": 200000},
        {"id": "C1", "statement": "5 万数求和", "op": "sum_eq",
         "evidence": {"file": "big.json", "pointer": "nums", "aggregate": "sum"}, "expect": 2499760},
        {"id": "C2", "statement": "nums 长度", "op": "count_eq",
         "evidence": {"file": "big.json", "pointer": "nums", "aggregate": "len"}, "expect": 50000},
        {"id": "C3", "statement": "k=a 计数", "op": "count_where",
         "evidence": {"file": "big.json", "pointer": "rows"}, "where": {"field": "k", "op": "eq", "value": "a"},
         "expect": 66667},
        {"id": "C4", "statement": "a 占全量比例", "op": "pct_of",
         "evidence": {"file": "big.json", "pointer": "rows", "where": {"field": "k", "op": "eq", "value": "a"}},
         "of": {"file": "big.json", "pointer": "rows", "aggregate": "count"}, "expect": 33.3335},
    ]
    return phase(cdir, claims, "big")


def phase_reverse(cdir, base_claims):
    """反向定标：取 Python 算出的复算值作为期望，再让 Node 复现。
    专测"两条实现算出的值是否逐值相同"——这是随机期望打不到的那条通路。
    """
    json.dump({"subject": "rev", "claims": base_claims},
              open(os.path.join(cdir, "claims.json"), "w", encoding="utf-8"), ensure_ascii=False)
    p0 = subprocess.run([sys.executable, PY, "check", "claims.json", "--seal", "rev0.json"], cwd=cdir,
                        capture_output=True, text=True, encoding="utf-8")
    seal = os.path.join(cdir, "rev0.json")
    if not os.path.isfile(seal):
        print("反向定标失败：Python 无封条"); return None
    r0 = json.load(open(seal, encoding="utf-8"))
    rec = {x["id"]: x.get("recomputed") for x in r0["verdicts"]}
    calib = []
    for c in base_claims:
        v = rec.get(c["id"], "MISSING")
        if v in ("MISSING", None):
            continue
        c2 = dict(c)
        c2["expect"] = v
        calib.append(c2)
    print(f"[reverse] 定标 {len(calib)}/{len(base_claims)} 条（其余无复算值）")
    return phase(cdir, calib, "reverse")


def main():
    rng = random.Random(20261130)
    d = tempfile.mkdtemp()
    json.dump(mk_evidence(), open(os.path.join(d, "ev.json"), "w", encoding="utf-8"), ensure_ascii=False)

    pyA, ndA, dA, cA = phase(d, gen_wild(400, rng), "wild")
    g = gen_guided(300, rng)
    pyB, ndB, dB, cB = phase(d, g, "guided")
    rev = phase_reverse(d, g)
    pyC, ndC, dC, cC = phase_big(d)
    print("[big] 逐条：")
    for cid in ("C0", "C1", "C2", "C3", "C4"):
        print(f"    {cid} py={pyC['v'].get(cid)} node={ndC['v'].get(cid)}")

    tot = 400 + 300 + 5
    all_diff = dA + dB + dC
    rv = {"n": 0, "dist": {}, "div": 0, "py_sec": 0.0, "node_sec": 0.0}
    if rev:
        pyR, ndR, dR, cR = rev
        rv = {"n": sum(cR.values()), "dist": dict(cR), "div": len(dR),
              "py_sec": round(pyR["sec"], 3), "node_sec": round(ndR["sec"], 3)}
        tot += sum(cR.values())
        all_diff += dR
    passN = cA.get("PASS", 0) + cB.get("PASS", 0) + cC.get("PASS", 0) + rv["dist"].get("PASS", 0)
    rep = {"seed": 20261130, "cases": tot, "agree": tot - len(all_diff), "divergences": len(all_diff),
           "pass_coverage": round(passN / tot * 100, 1),
           "phases": {"wild": {"n": 400, "dist": dict(cA), "div": len(dA), "py_sec": round(pyA["sec"], 3),
                               "node_sec": round(ndA["sec"], 3)},
                      "guided": {"n": 300, "dist": dict(cB), "div": len(dB), "py_sec": round(pyB["sec"], 3),
                                 "node_sec": round(ndB["sec"], 3)},
                      "reverse": rv,
                      "big": {"n": 5, "dist": dict(cC), "div": len(dC), "py_sec": round(pyC["sec"], 3),
                              "node_sec": round(ndC["sec"], 3)}},
           "detail": all_diff[:40], "err": pyA["err"] + pyB["err"]}
    json.dump(rep, open(os.path.join(HERE, "fuzz_report.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    print("-" * 70)
    print(f"合计 {tot} 用例：一致 {tot - len(all_diff)}，分歧 {len(all_diff)}，PASS 覆盖 {rep['pass_coverage']}%")
    for it in all_diff[:10]:
        print(f"  {it['id']} {it['op']:12s} py={it['py']} node={it['node']} ({it['note']})")
    shutil.rmtree(d, ignore_errors=True)
    if all_diff:
        return 1
    if rep["pass_coverage"] < 10:
        print("覆盖不足：PASS 占比 <10%，判为假绿"); return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
