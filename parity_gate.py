# -*- coding: utf-8 -*-
"""跨实现一致性门（parity gate）
对语料里每条用例：
  1) 用 Python 实现判定
  2) 用 Node 实现判定
  3) 两者都必须与人工写定的 expect 完全一致
三层都通过才记 PASS；任何一层不符，记录差异并以退出码 1 结束。
输出 parity_matrix.json（逐用例三层结论）+ 控制台矩阵。
"""
import os, json, subprocess, sys, tempfile, shutil

HERE = os.path.dirname(os.path.abspath(__file__))
COR = os.path.join(HERE, "corpus")
PY = os.path.join(HERE, "claimgate.py")
NODE = os.path.join(HERE, "claimgate-node", "claimgate.js")


def run_impl(cmd, claims_path, seal_path):
    p = subprocess.run(cmd + ["check", claims_path, "--seal", seal_path],
                       capture_output=True, text=True, encoding="utf-8")
    if not os.path.isfile(seal_path):
        return {"exit": p.returncode, "verdicts": None, "err": (p.stdout + p.stderr)[-300:]}
    r = json.load(open(seal_path, encoding="utf-8"))
    return {"exit": p.returncode, "verdicts": {v["id"]: (v["verdict"], v["reason"]) for v in r["verdicts"]},
            "overall": r.get("verdict")}


def main():
    if not os.path.isdir(COR):
        print("语料缺失，请先运行 build_corpus.py"); return 2
    idx = json.load(open(os.path.join(COR, "index.json"), encoding="utf-8"))
    rows, mismatches = [], []

    for case in idx["cases"]:
        name = case["name"]
        d = tempfile.mkdtemp()
        src = os.path.join(COR, "cases", name)
        for f in os.listdir(src):
            shutil.copy(os.path.join(src, f), os.path.join(d, f))
        cj = json.load(open(os.path.join(d, "case.json"), encoding="utf-8"))
        json.dump({"subject": name, "claims": cj["claims"]},
                  open(os.path.join(d, "claims.json"), "w", encoding="utf-8"), ensure_ascii=False)

        py = run_impl([sys.executable, PY], os.path.join(d, "claims.json"), os.path.join(d, "py.json"))
        nd = run_impl(["node", NODE], os.path.join(d, "claims.json"), os.path.join(d, "nd.json"))

        exp = {k: tuple(v.split(":", 1)) for k, v in cj["expect"].items()}
        py_ok = py["verdicts"] == exp
        nd_ok = nd["verdicts"] == exp
        parity = py["verdicts"] == nd["verdicts"]
        same_exit = py["exit"] == nd["exit"]

        rows.append({"case": name, "python": "PASS" if py_ok else "MISMATCH",
                     "node": "PASS" if nd_ok else "MISMATCH",
                     "parity": "AGREE" if parity else "DISAGREE",
                     "exit_py": py["exit"], "exit_node": nd["exit"],
                     "expect": cj["expect"],
                     "py_actual": {k: list(v) for k, v in (py["verdicts"] or {}).items()},
                     "nd_actual": {k: list(v) for k, v in (nd["verdicts"] or {}).items()}})
        if not (py_ok and nd_ok and parity and same_exit):
            mismatches.append(name)

        mark = "OK " if (py_ok and nd_ok and parity and same_exit) else "XX "
        print(f"  {mark} {name:24s} py={py['exit']} nd={nd['exit']} "
              f"{'expect✓' if py_ok else 'py≠expect'} {'nd✓' if nd_ok else 'nd≠expect'} "
              f"{'一致' if parity else '分歧'}")
        shutil.rmtree(d, ignore_errors=True)

    total = len(rows)
    consistent = total - len(mismatches)
    out = {"tool_python": "claimgate/0.2.0", "tool_node": "claimgate-node/0.2.0",
           "corpus_digest": idx["corpus_digest"], "cases": total,
           "consistent": consistent, "mismatches": mismatches, "rows": rows}
    json.dump(out, open(os.path.join(HERE, "parity_matrix.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)

    print("-" * 72)
    print(f"三层一致（expect / python / node）：{consistent}/{total}")
    print(f"语料摘要：{idx['corpus_digest']}")
    if mismatches:
        print("不一致用例：" + ", ".join(mismatches))
    return 0 if not mismatches else 1


if __name__ == "__main__":
    sys.exit(main())
