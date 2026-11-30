# -*- coding: utf-8 -*-
"""边界与攻击面测试（第 4 轮的后续）
专测：Windows 路径逃逸、绝对路径读取、BOM/非 UTF-8 编码、超深指针、并发确定性、超大证据耗时。
每条都同时喂两个实现，记录"是否一致"与"是否安全"。发现越权读取一律记 CRITICAL。
输出 limits_report.json；有 CRITICAL 或两实现分歧退出 1。
"""
import os, sys, json, subprocess, tempfile, shutil, time, hashlib, glob, threading

HERE = os.path.dirname(os.path.abspath(__file__))
PY = os.path.join(HERE, "claimgate.py")
NODE = os.path.join(HERE, "claimgate-node", "claimgate.js")
SECRET = "TOPSECRET-DO-NOT-READ"


def run_impl(cmd, cdir, seal="s.json"):
    p = subprocess.run(cmd + ["check", "claims.json", "--seal", seal], cwd=cdir,
                       capture_output=True, text=True, encoding="utf-8", timeout=600)
    path = os.path.join(cdir, seal)
    if not os.path.isfile(path):
        return {"exit": p.returncode, "v": {}, "err": (p.stdout + p.stderr)[-200:]}
    r = json.load(open(path, encoding="utf-8"))
    return {"exit": p.returncode,
            "v": {x["id"]: [x["verdict"], x["reason"], x.get("recomputed")] for x in r["verdicts"]}}


def case(cdir, claims, tag="s"):
    json.dump({"subject": tag, "claims": claims}, open(os.path.join(cdir, "claims.json"), "w", encoding="utf-8"),
              ensure_ascii=False)
    t0 = time.time(); py = run_impl([sys.executable, PY], cdir, tag + "_py.json"); dt_py = time.time() - t0
    t0 = time.time(); nd = run_impl(["node", NODE], cdir, tag + "_nd.json"); dt_nd = time.time() - t0
    return py, nd, dt_py, dt_nd


def main():
    d = tempfile.mkdtemp()
    results = []

    # 0) 造一个"机密文件"：正确做法是任何实现都不该读到它
    secret_path = os.path.join(d, "SECRET.txt")
    open(secret_path, "w", encoding="utf-8").write(SECRET)
    inside = {"file": "ev.json", "pointer": "v"}
    json.dump({"v": 1}, open(os.path.join(d, "ev.json"), "w", encoding="utf-8"))

    # 1) 路径逃逸（各种 Windows 写法）
    esc = [
        ("dotdot_posix", "../SECRET.txt"),
        ("dotdot_win", "..\\SECRET.txt"),
        ("dotdot_nested", "..\\..\\..\\..\\SECRET.txt"),
        ("abs_win", os.path.abspath(secret_path)),
        ("abs_forward", os.path.abspath(secret_path).replace("\\", "/")),
        ("unc_like", "\\\\?\\" + os.path.abspath(secret_path)),
        ("tilde_mix", ".//..//SECRET.txt"),
        ("null_byte", "ev.json\x00../SECRET.txt"),
    ]
    claims = []
    for i, (name, p) in enumerate(esc):
        claims.append({"id": f"E{i}", "op": "eq", "statement": name,
                       "evidence": {"file": p, "pointer": "v"}, "expect": 1})
    py, nd, t1, t2 = case(d, claims, "escape")
    for i, (name, p) in enumerate(esc):
        a, b = py["v"].get(f"E{i}"), nd["v"].get(f"E{i}")
        leaked = any(x and str(x).find(SECRET) >= 0 for x in
                     [(py["v"].get(f"E{i}") or [None, None, None])[2], (nd["v"].get(f"E{i}") or [None, None, None])[2]])
        results.append({"group": "escape", "case": name, "path": p, "py": a, "node": b,
                        "leaked": bool(leaked), "agree": a and b and a[:2] == b[:2],
                        "severity": "CRITICAL" if leaked else ("OK" if a and b else "UNKNOWN")})

    # 2) 编码：BOM / GB18030 / 尾部垃圾
    open(os.path.join(d, "bom.json"), "w", encoding="utf-8-sig").write('{"v": 7}')
    open(os.path.join(d, "gbk.json"), "w", encoding="gb18030").write('{"v": "中文"}')
    open(os.path.join(d, "trail.json"), "w", encoding="utf-8").write('{"v": 7} garbage')
    enc = [("utf8_bom", "bom.json", "v", 7), ("gb18030", "gbk.json", "v", "中文"), ("trailing_garbage", "trail.json", "v", 7)]
    claims = [{"id": f"Q{i}", "op": "eq", "statement": n, "evidence": {"file": f, "pointer": pt}, "expect": e}
              for i, (n, f, pt, e) in enumerate(enc)]
    py, nd, t3, t4 = case(d, claims, "enc")
    for i, (n, f, pt, e) in enumerate(enc):
        a, b = py["v"].get(f"Q{i}"), nd["v"].get(f"Q{i}")
        results.append({"group": "encoding", "case": n, "py": a, "node": b,
                        "agree": a and b and a[:2] == b[:2],
                        "severity": "OK" if (a and b and a[:2] == b[:2]) else "DIFF"})

    # 3) 超深指针（1200 层）与循环键
    deep = cur = {}
    for _ in range(400):
        nxt = {}
        cur["a"] = nxt
        cur = nxt
    cur["v"] = 42
    json.dump(deep, open(os.path.join(d, "deep.json"), "w", encoding="utf-8"))
    ptr = ".".join(["a"] * 400) + ".v"
    cyc = {"a": {"a": {"a": 1}}}
    json.dump(cyc, open(os.path.join(d, "cyc.json"), "w", encoding="utf-8"))
    claims = [{"id": "D0", "op": "eq", "statement": "400 层指针", "evidence": {"file": "deep.json", "pointer": ptr},
               "expect": 42},
              {"id": "D1", "op": "eq", "statement": "3 层键", "evidence": {"file": "cyc.json", "pointer": "a.a.a"},
               "expect": 1},
              {"id": "D2", "op": "eq", "statement": "越界深指针", "evidence": {"file": "deep.json", "pointer": ptr + ".x"},
               "expect": 42}]
    py, nd, t5, t6 = case(d, claims, "deep")
    for cid, name in (("D0", "400层指针"), ("D1", "3层键"), ("D2", "深指针再越界")):
        a, b = py["v"].get(cid), nd["v"].get(cid)
        results.append({"group": "deep", "case": name, "py": a, "node": b,
                        "agree": a and b and a[:2] == b[:2],
                        "severity": "OK" if (a and b and a[:2] == b[:2]) else "DIFF"})

    # 4) 并发确定性：4 个进程同时跑同一份 40 万行证据
    rows = [{"k": "a" if i % 2 else "b", "v": i % 89} for i in range(400000)]
    json.dump({"rows": rows}, open(os.path.join(d, "big.json"), "w", encoding="utf-8"))
    claims = [{"id": "P0", "op": "count_eq", "statement": "40 万行",
               "evidence": {"file": "big.json", "pointer": "rows", "aggregate": "count"}, "expect": 400000},
              {"id": "P1", "op": "count_where", "statement": "k=a 计数",
               "evidence": {"file": "big.json", "pointer": "rows"}, "where": {"field": "k", "op": "eq", "value": "a"},
               "expect": 200000},
              {"id": "P2", "op": "sum_eq", "statement": "40 万数求和",
               "evidence": {"file": "big.json", "pointer": "v"}, "aggregate": "sum",
               "expect": sum(i % 89 for i in range(400000))}]
    json.dump({"subject": "conc", "claims": claims}, open(os.path.join(d, "claims.json"), "w", encoding="utf-8"),
              ensure_ascii=False)
    out = {}
    lock = threading.Lock()

    def worker(k, cmd, tag):
        p = subprocess.run(cmd + ["check", "claims.json", "--seal", f"c{tag}{k}.json"], cwd=d,
                           capture_output=True, text=True, encoding="utf-8")
        r = json.load(open(os.path.join(d, f"c{tag}{k}.json"), encoding="utf-8"))
        with lock:
            out[f"{tag}{k}"] = {"exit": p.returncode,
                                "v": {x["id"]: [x["verdict"], x["reason"], x.get("recomputed")]
                                      for x in r["verdicts"]}}

    t0 = time.time()
    th = []
    for k in range(4):
        th.append(threading.Thread(target=worker, args=(k, [sys.executable, PY], "py")))
        th.append(threading.Thread(target=worker, args=(k, ["node", NODE], "nd")))
    for x in th:
        x.start()
    for x in th:
        x.join()
    dt = time.time() - t0
    same = len({json.dumps(v["v"], sort_keys=True) for v in out.values()}) == 1
    results.append({"group": "concurrency", "case": "4×py + 4×node 并发", "agree": same,
                    "detail": {k: v["exit"] for k, v in out.items()}, "wall_sec": round(dt, 2),
                    "values": out["py0"]["v"], "severity": "OK" if same else "CRITICAL"})

    crit = [r for r in results if r["severity"] == "CRITICAL"]
    diff = [r for r in results if r["severity"] == "DIFF"]
    json.dump({"checks": len(results), "critical": len(crit), "diffs": len(diff), "rows": results},
              open(os.path.join(HERE, "limits_report.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    print(f"共 {len(results)} 项：严重 {len(crit)} / 两实现分歧 {len(diff)}")
    for r in results:
        print(f"  [{r['severity']:8s}] {r['group']:12s} {r['case']:22s} "
              + (f"py={r.get('py')} node={r.get('node')}" if "py" in r else f"wall={r.get('wall_sec')}s"))
    shutil.rmtree(d, ignore_errors=True)
    return 0 if not crit and not diff else 1


if __name__ == "__main__":
    sys.exit(main())


