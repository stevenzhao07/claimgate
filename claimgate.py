# -*- coding: utf-8 -*-
"""
claimgate v0.2.0 —— 声称级判定器（Claim-level Gate）

判"这句话本身，能不能被它自己引的证据复算出来"。
不判"记录有没有被改"（那是 receipt / attestation 的活），也不判"签名的人是谁"。

三态语义（不可混用）：
  PASS = 证据存在、指针解析成功、复算结果与声称一致
  FAIL = 复算成功但与声称不一致（含类型不符：True≠1，"173"≠173）
  SKIP = 无法复算（证据缺失/指针空/聚合无数据/分母为零/路径越界）—— SKIP 绝不当 PASS

v0.2 新增四个算子，专门为了表达上一版说不出的话：
  count_where  按条件计数（202/268 仓有克隆）
  select       按名取值（uibc-core 的克隆数）
  pct_of       占比（uibc-core 占全站克隆的 60%）
  delta_pct    环比（clones 从 22,727 到 42,976，+89.1%）

退出码：0 全 PASS ／ 1 存在 FAIL ／ 3 无 FAIL 但有 SKIP ／ 2 输入错误
用法：
  python claimgate.py check claims.json [--seal r.json] [--md out.md] [--verbose]
  python claimgate.py verify r.json
"""
import sys, os, json, hashlib, argparse

VERSION = "claimgate/0.2.0"
OPS = ("eq", "gte", "lte", "approx_rel", "sum_eq", "count_eq", "exists",
       "count_where", "select", "pct_of", "delta_pct")
AGG = ("sum", "count", "max", "min", "mean", "len")
WHERE_OPS = ("eq", "gte", "lte", "gt", "lt")


def sha256_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(65536), b""):
            h.update(b)
    return "sha256:" + h.hexdigest()


def safe_path(cdir, f):
    if not f or f.startswith(("/", "\\")) or ":" in f or ".." in f.replace("\\", "/").split("/"):
        return None
    return os.path.normpath(os.path.join(cdir, f))


def resolve(obj, pointer):
    """a.b.c / a[0].b / a[*].b；空集合上通配返回 []，不是 not-found。"""
    if not pointer:
        return True, obj
    parts, buf, i = [], "", 0
    while i < len(pointer):
        ch = pointer[i]
        if ch == ".":
            if buf:
                parts.append(buf); buf = ""
        elif ch == "[":
            if buf:
                parts.append(buf); buf = ""
            j = pointer.index("]", i)
            parts.append(pointer[i:j + 1]); i = j + 1
            continue
        else:
            buf += ch
        i += 1
    if buf:
        parts.append(buf)

    cur, wild = [obj], False
    for p in parts:
        nxt = []
        for v in cur:
            if p.startswith("[") and p.endswith("]"):
                k = p[1:-1]
                if not isinstance(v, list):
                    continue
                if k == "*":
                    wild = True; nxt.extend(v)
                else:
                    try:
                        nxt.append(v[int(k)])
                    except Exception:
                        pass
            elif isinstance(v, dict) and p in v:
                nxt.append(v[p])
        cur = nxt
        if not cur:
            return (True, []) if wild else (False, None)
    return True, (cur[0] if len(cur) == 1 else cur)


def num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def strict_eq(a, b):
    if isinstance(a, bool) != isinstance(b, bool):
        return False
    if num(a) and num(b):
        return a == b
    if type(a) is not type(b):
        return False
    return a == b


def load_val(cdir, ev):
    """返回 (status, value)。status: ok / 其余为原因码。"""
    if not isinstance(ev, dict):
        return "no-evidence", None
    path = safe_path(cdir, ev.get("file", ""))
    if path is None:
        return "traversal", None
    if not os.path.isfile(path):
        return "missing", None
    try:
        data = json.load(open(path, encoding="utf-8"))
    except Exception:
        return "badjson", None
    found, val = resolve(data, ev.get("pointer", ""))
    if not found:
        return "nopointer", None

    if "where" in ev:
        w = ev["where"]
        if w.get("op") not in WHERE_OPS or "field" not in w:
            return "badwhere", None
        if not isinstance(val, list):
            return "where-not-list", None
        if not any(isinstance(r, dict) and w["field"] in r for r in val):
            return "nofield", None
        k, t = w["field"], w.get("value")
        fn = {"eq": lambda x: strict_eq(x, t), "gte": lambda x: num(x) and x >= t,
              "lte": lambda x: num(x) and x <= t, "gt": lambda x: num(x) and x > t,
              "lt": lambda x: num(x) and x < t}[w["op"]]
        val = [r for r in val if isinstance(r, dict) and fn(r.get(k))]

    if "select" in ev:
        s = ev["select"]
        if not isinstance(val, list) or "field" not in s or "value" not in s:
            return "badselect", None
        hit = [r for r in val if isinstance(r, dict) and strict_eq(r.get(s["field"]), s["value"])]
        if not hit:
            return "select-miss", None
        if len(hit) > 1:
            return "select-ambiguous", None
        v = hit[0]
        if s.get("pick"):
            fs, v2 = resolve(v, s["pick"])
            if not fs:
                return "pick-missing", None
            v = v2
        val = v

    agg = ev.get("aggregate")
    if agg:
        if agg not in AGG:
            return "badagg", None
        if not isinstance(val, list):
            val = [val]
        nums = [x for x in val if num(x)]
        if agg in ("sum", "max", "min", "mean") and not nums:
            return "noaggdata", None
        val = {"sum": lambda: sum(nums), "max": lambda: max(nums), "min": lambda: min(nums),
               "mean": lambda: sum(nums) / len(nums), "count": lambda: len(val),
               "len": lambda: len(val)}[agg]()
    return "ok", val


def compute(c, cdir):
    op = c.get("op")

    def ev_of(src):
        ev = dict(src or {})
        for k in ("where", "select"):
            if k in c and k not in ev:
                ev[k] = c[k]
        return ev

    if op == "count_where":
        ev = ev_of(c.get("evidence"))
        ev["aggregate"] = "count"
        return load_val(cdir, ev)
    if op == "select":
        return load_val(cdir, ev_of(c.get("evidence")))
    if op == "pct_of":
        st1, part = load_val(cdir, ev_of(c.get("evidence")))
        if st1 != "ok":
            return st1, None
        if isinstance(part, list):      # 分子是"筛选后的行集"时按行数计，而不是把列表当数
            part = len(part)
        ev2 = dict(c.get("of") or {})
        ev2["aggregate"] = ev2.get("aggregate", "sum")
        st2, total = load_val(cdir, ev2)
        if st2 != "ok":
            return "denominator-" + st2, None
        if not num(part) or not num(total) or total == 0:
            return "denominator-zero", None
        return "ok", part / total * 100
    if op == "delta_pct":
        st1, before = load_val(cdir, c.get("before") or {})
        st2, after = load_val(cdir, c.get("after") or {})
        if st1 != "ok":
            return "before-" + st1, None
        if st2 != "ok":
            return "after-" + st2, None
        if not num(before) or not num(after):
            return "delta-not-numeric", None
        if before == 0:
            return "before-zero", None
        return "ok", (after - before) / before * 100
    return load_val(cdir, ev_of(c.get("evidence")))


def judge(c, cdir):
    cid, op = c.get("id", "<no-id>"), c.get("op")
    if op not in OPS:
        return cid, "FAIL", "unknown-op", None
    if op == "delta_pct":
        if not (isinstance(c.get("before"), dict) and c.get("before", {}).get("file")) or \
           not (isinstance(c.get("after"), dict) and c.get("after", {}).get("file")):
            return cid, "FAIL", "no-evidence", None
    elif op == "pct_of":
        if not (isinstance(c.get("evidence"), dict) and c["evidence"].get("file")) or \
           not (isinstance(c.get("of"), dict) and c.get("of", {}).get("file")):
            return cid, "FAIL", "no-evidence", None
    elif not (isinstance(c.get("evidence"), dict) and c["evidence"].get("file")):
        return cid, "FAIL", "no-evidence", None

    st, val = compute(c, cdir)
    if st != "ok":
        return cid, "SKIP", st, None
    exp, tol = c.get("expect"), c.get("tol")

    if op == "exists":
        return cid, "PASS", "resolved", val
    if op == "eq":
        ok = strict_eq(val, exp)
        return cid, ("PASS" if ok else "FAIL"), ("eq-match" if ok else "eq-mismatch"), val
    if op in ("gte", "lte"):
        if not num(val):
            return cid, "FAIL", "not-numeric", val
        ok = val >= exp if op == "gte" else val <= exp
        return cid, ("PASS" if ok else "FAIL"), f"{op}-{'ok' if ok else 'violated'}", val
    if op == "approx_rel":
        if not num(val) or not num(exp) or not tol:
            return cid, "FAIL", "not-numeric-or-no-tol", val
        ok = abs(val - exp) <= abs(exp) * tol
        return cid, ("PASS" if ok else "FAIL"), ("within-tol" if ok else "beyond-tol"), val
    if op in ("sum_eq", "count_eq", "count_where"):
        if not num(val):
            return cid, "FAIL", "agg-not-numeric", val
        ok = val == exp
        return cid, ("PASS" if ok else "FAIL"), f"{op}-{'ok' if ok else 'mismatch'}", val
    if op == "select":
        if isinstance(exp, str):
            ok = strict_eq(val, exp)
            return cid, ("PASS" if ok else "FAIL"), ("eq-match" if ok else "eq-mismatch"), val
        if not num(val) or not num(exp):
            return cid, "FAIL", "compare-not-numeric", val
        tol = tol or 0.001
        ok = abs(val - exp) <= abs(exp) * tol if exp else abs(val) <= tol
        return cid, ("PASS" if ok else "FAIL"), ("within-tol" if ok else "beyond-tol"), val
    if op in ("pct_of", "delta_pct"):
        if not num(val) or not num(exp):
            return cid, "FAIL", "compare-not-numeric", val
        tol = tol or 0.002
        ok = abs(val - exp) <= abs(exp) * tol if exp else abs(val) <= tol
        return cid, ("PASS" if ok else "FAIL"), ("within-tol" if ok else "beyond-tol"), val
    return cid, "FAIL", "unreachable", val


def cmd_check(a):
    p = a.claims
    if not os.path.isfile(p):
        print(f"[输入错误] claims 文件不存在：{p}"); return 2
    try:
        doc = json.load(open(p, encoding="utf-8"))
    except Exception as e:
        print(f"[输入错误] claims JSON 解析失败：{e}"); return 2
    claims = doc.get("claims") if isinstance(doc, dict) else None
    if not isinstance(claims, list) or not claims:
        print("[输入错误] claims 为空或结构不对"); return 2
    ids = [c.get("id") for c in claims]
    if any(not i for i in ids) or len(set(ids)) != len(ids):
        print("[输入错误] id 缺失或重复"); return 2

    cdir = os.path.dirname(os.path.abspath(p))
    verdicts, digest = [], {}
    for c in claims:
        cid, v, reason, val = judge(c, cdir)
        verdicts.append({"id": cid, "statement": c.get("statement", ""), "verdict": v,
                         "reason": reason, "recomputed": val, "expect": c.get("expect")})
        for key in ("evidence", "of", "before", "after"):
            ev = c.get(key)
            if isinstance(ev, dict) and ev.get("file"):
                fp = safe_path(cdir, ev["file"])
                if fp and os.path.isfile(fp):
                    digest[ev["file"]] = sha256_file(fp)

    order = {"FAIL": 0, "SKIP": 1, "PASS": 2}
    overall = "FAIL" if any(v["verdict"] == "FAIL" for v in verdicts) else \
              ("SKIP" if any(v["verdict"] == "SKIP" for v in verdicts) else "PASS")
    counts = {k: sum(1 for v in verdicts if v["verdict"] == k) for k in ("PASS", "FAIL", "SKIP")}

    print(f"{VERSION}  {doc.get('subject','')}")
    print(f"主张 {len(claims)} 条   总判定 {overall}")
    print("-" * 96)
    for v in sorted(verdicts, key=lambda z: order[z["verdict"]]):
        rv = round(v["recomputed"], 2) if isinstance(v["recomputed"], float) else v["recomputed"]
        print(f"  {v['verdict']:4s} {v['id']:5s} {v['reason']:20s} 复算={rv!r:<20} 声称={v['expect']!r}")
        if a.verbose and v["statement"]:
            print(f"       └ {v['statement']}")
    print("-" * 96)
    print(f"  PASS {counts['PASS']} / FAIL {counts['FAIL']} / SKIP {counts['SKIP']}")

    if a.md:
        lines = [f"# 判定回执：{doc.get('subject','')}", "",
                 f"- 工具：{VERSION}", f"- 主张 {len(claims)} 条，总判定 **{overall}**", "",
                 "| # | 结论 | 主张 | 复算 | 原因 |", "|---|---|---|---|---|"]
        for v in verdicts:
            rv = round(v["recomputed"], 2) if isinstance(v["recomputed"], float) else v["recomputed"]
            lines.append(f"| {v['id']} | {v['verdict']} | {v['statement']} | {rv} | {v['reason']} |")
        open(a.md, "w", encoding="utf-8").write("\n".join(lines) + "\n")
        print(f"  已写 Markdown：{a.md}")

    if a.seal:
        receipt = {"tool": VERSION, "claims_file": os.path.basename(p),
                   "claims_sha256": sha256_file(p), "evidence_sha256": digest,
                   "verdict": overall, "counts": counts, "verdicts": verdicts}
        receipt["receipt_sha256"] = "sha256:" + hashlib.sha256(
            json.dumps(receipt, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        json.dump(receipt, open(a.seal, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print(f"  已封条：{a.seal}")
    return 0 if overall == "PASS" else (1 if overall == "FAIL" else 3)


def cmd_verify(a):
    p = a.receipt
    if not os.path.isfile(p):
        print(f"[输入错误] receipt 不存在：{p}"); return 2
    r = json.load(open(p, encoding="utf-8"))
    cdir = os.path.dirname(os.path.abspath(p))
    bad = []
    for f, want in r.get("evidence_sha256", {}).items():
        fp = safe_path(cdir, f)
        if not fp or not os.path.isfile(fp):
            bad.append((f, "证据文件已不存在")); continue
        if sha256_file(fp) != want:
            bad.append((f, "证据文件已被改动"))
    if bad:
        print(f"{VERSION}  证据复核：受质疑（{len(bad)} 项）")
        for f, why in bad:
            print(f"  - {f}: {why}")
        return 1
    print(f"{VERSION}  证据复核：全部未被改动（{len(r.get('evidence_sha256', {}))} 个文件）；封条判定={r.get('verdict')}")
    return 0


def main():
    ap = argparse.ArgumentParser(prog="claimgate")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check")
    c.add_argument("claims"); c.add_argument("--seal"); c.add_argument("--md"); c.add_argument("--verbose", action="store_true")
    v = sub.add_parser("verify"); v.add_argument("receipt")
    a = ap.parse_args()
    return cmd_check(a) if a.cmd == "check" else cmd_verify(a)


if __name__ == "__main__":
    sys.exit(main())
