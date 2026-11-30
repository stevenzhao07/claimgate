# -*- coding: utf-8 -*-
"""一键复跑器：陌生人拿到整包后只跑这一条命令，就该看到与清单完全一致的读数。

用法（在 claimgate 目录内）：python verify_all.py
任何一步偏离 expected 清单 → 该步 FAIL，整体退出码 1。
"""
import os, sys, json, subprocess, shutil

HERE = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable

STEPS = [
    # (步骤名, 命令参数, 期望片段(全部命中才算过), 期望退出码)
    ("01 语法与自测夹具", ["selftest.py"], ["30/30"], 0),
    ("02 三层一致（人工期望/Python/Node）", ["parity_gate.py"], ["82/82"], 0),
    ("03 语料摘要逐文件复算", ["verify_corpus.py"], ["digest 一致：True", "逐文件哈希一致：True"], 0),
    ("04 语料 4 主张自封条", ["claimgate.py", "check", "claims_corpus_20261130.json",
                       "--seal", "receipt_corpus_20261130.json"], ["PASS 4"], 0),
    ("05 覆盖矩阵（算子/理由码）", ["coverage.py"], ["11/11", "41/41"], 0),
    ("06 规范覆盖（理由码无缺）", ["spec_cover.py"], ["规范缺 0"], 0),
    ("07 规范示例与实现一致", ["spec_examples.py"], ["11/11"], 0),
    ("08 差分模糊（Python vs Node）", ["fuzz_diff.py"], ["分歧 0"], 0),
    ("09 攻击面（路径/编码/并发）", ["limits_test.py"], ["严重 0 / 两实现分歧 0"], 0),
    ("10 变异测试（语料抓错强度）", ["mutate.py"], ["27/28"], 1),
]

EXPECT_ENV = {
    "python": "3.1",
    "node": "v22",
    "corpus_digest": "9183ff3a306056b68bb99302811c6f6008a9bbdbeca929189248582f49f08a1f",
}


def run(args):
    p = subprocess.run([PY] + args, cwd=HERE, capture_output=True, text=True, encoding="utf-8")
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def main():
    print("=" * 74)
    print("claimgate 一键复跑（预期读数见 SETUP.md）")
    print("=" * 74)

    # 环境
    from platform import python_version
    ok_env = True
    pv = python_version()
    print(f"  python {pv}", end="")
    if not pv.startswith(EXPECT_ENV["python"]):
        print(f"  ← 期望 {EXPECT_ENV['python']}x"); ok_env = False
    print()
    node = shutil.which("node")
    if node:
        _, out = run(["--version"]) if False else (0, "")
        v = subprocess.run([node, "-v"], capture_output=True, text=True).stdout.strip()
        print(f"  node   {v}", end="")
        if not v.startswith(EXPECT_ENV["node"]):
            print(f"  ← 期望 {EXPECT_ENV['node']}x"); ok_env = False
        print()
    else:
        print("  node   未安装 ← 02/08 会失败（Node 是第二实现，必需）"); ok_env = False

    # 摘要自检：不跑门禁也先确认语料没被动过
    try:
        d = json.load(open(os.path.join(HERE, "corpus", "index.json"), encoding="utf-8"))
        digest = d["corpus_digest"].split(":")[-1]
        good = digest == EXPECT_ENV["corpus_digest"]
        print(f"  语料摘要 {digest[:16]}… {'√' if good else '← 与清单不符'}")
        ok_env &= good
    except Exception as e:
        print(f"  语料索引读取失败：{e}"); ok_env = False

    print("-" * 74)
    rows, all_ok = [], True
    for name, args, subs, code in STEPS:
        rc, out = run(args)
        hit = all(s in out for s in subs)
        good = hit and rc == code
        rows.append({"step": name, "ok": good, "exit": rc,
                     "missing": [s for s in subs if s not in out]})
        all_ok &= good
        print(f"  [{'PASS' if good else 'FAIL'}] {name}")
        if not good:
            print(f"         退出码 {rc}（期望 {code}）；未命中片段：{[s for s in subs if s not in out]}")
            tail = [l for l in out.strip().splitlines() if l.strip()][-3:]
            for l in tail:
                print("         │ " + l[:110])

    print("-" * 74)
    n_ok = sum(1 for r in rows if r["ok"])
    print(f"  门禁 {n_ok}/{len(rows)} 通过；环境自检 {'通过' if ok_env else '有问题'}")
    json.dump({"when": __import__("datetime").datetime.now().isoformat(timespec="seconds"),
               "env_ok": ok_env, "steps": rows, "passed": n_ok, "total": len(rows)},
              open(os.path.join(HERE, "verify_all.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    print("=" * 74)
    return 0 if (all_ok and ok_env) else 1


if __name__ == "__main__":
    sys.exit(main())

