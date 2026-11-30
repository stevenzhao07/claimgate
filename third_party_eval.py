# -*- coding: utf-8 -*-
"""外部盲写实现评测：只看它在 45 条语料上的命中率，以及与参考实现的分歧明细。
重点不是它得几分，而是"分差出现在哪" —— 那正是规范没写清的地方。
输出 third_party_eval.json
"""
import os, sys, json, subprocess, tempfile, shutil

HERE = os.path.dirname(os.path.abspath(__file__))
COR = os.path.join(HERE, "corpus")
IMPL = os.path.join(HERE, "third_party", "impl_deepseek.py")
REF = os.path.join(HERE, "claimgate.py")


def run(cmd, cdir):
    seal = os.path.join(cdir, "s.json")
    p = subprocess.run(cmd + ["check", "claims.json", "--seal", "s.json"], cwd=cdir,
                       capture_output=True, text=True, encoding="utf-8")
    if not os.path.isfile(seal):
        return {"exit": p.returncode, "v": None, "err": (p.stdout + p.stderr)[-300:]}
    try:
        r = json.load(open(seal, encoding="utf-8"))
        return {"exit": p.returncode,
                "v": {x["id"]: [x["verdict"], x["reason"]] for x in r["verdicts"]}, "err": ""}
    except Exception as e:
        return {"exit": p.returncode, "v": None, "err": "seal 无法解析：" + str(e)[:120]}


def main():
    idx = json.load(open(os.path.join(COR, "index.json"), encoding="utf-8"))
    rows, fails = [], []
    for case in idx["cases"]:
        name = case["name"]
        d = tempfile.mkdtemp()
        src = os.path.join(COR, "cases", name)
        for f in os.listdir(src):
            shutil.copy(os.path.join(src, f), os.path.join(d, f))
        cj = json.load(open(os.path.join(d, "case.json"), encoding="utf-8"))
        json.dump({"subject": name, "claims": cj["claims"]},
                  open(os.path.join(d, "claims.json"), "w", encoding="utf-8"), ensure_ascii=False)
        exp = {k: list(v.split(":", 1)) for k, v in cj["expect"].items()}
        ext = run([sys.executable, IMPL], d)
        ref = run([sys.executable, REF], d)
        ref_exp = {k: list(v) for k, v in (ref["v"] or {}).items()}

        ok = ext["v"] == exp
        agree = ext["v"] == ref["v"]
        same_exit = ext["exit"] == ref["exit"]
        rows.append({"case": name, "hit": "PASS" if ok else "MISS", "agree_ref": agree,
                     "exit_ext": ext["exit"], "exit_ref": ref["exit"],
                     "expect": cj["expect"],
                     "ext": {k: list(v) for k, v in (ext["v"] or {}).items()} if ext["v"] else None,
                     "ref": {k: list(v) for k, v in (ref["v"] or {}).items()} if ref["v"] else None,
                     "err": ext["err"]})
        if not ok:
            fails.append(name)
        print(f"  {'OK ' if ok else 'XX '}{name:26s} 期望={exp} 外部={ext['v'] if ext['v'] else 'NONE'}"
              + ("" if agree else "  ≠参考"))

    hit = len(rows) - len(fails)
    rep = {"impl": "DeepSeek-V3 依 SPEC.md 盲写", "cases": len(rows), "hit": hit,
           "score_pct": round(hit / len(rows) * 100, 1), "misses": fails,
           "agree_ref_pct": round(sum(1 for r in rows if r["agree_ref"]) / len(rows) * 100, 1),
           "rows": rows}
    json.dump(rep, open(os.path.join(HERE, "third_party_eval.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    print("-" * 72)
    print(f"外部盲写命中 {hit}/{len(rows)}  = {rep['score_pct']}%；与参考实现一致率 {rep['agree_ref_pct']}%")
    if fails:
        print("未命中：" + ", ".join(fails))
    return 0 if hit == len(rows) else 1


if __name__ == "__main__":
    sys.exit(main())
