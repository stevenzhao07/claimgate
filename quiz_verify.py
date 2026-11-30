# -*- coding: utf-8 -*-
"""用参考实现校准测验答案，并按校准后的答案重新给五个模型计分。"""
import os, sys, json, subprocess, tempfile
import quiz as Q

HERE = os.path.dirname(os.path.abspath(__file__))
REF = os.path.join(HERE, "claimgate.py")


def ref_answers():
    d = tempfile.mkdtemp()
    json.dump(Q.EV, open(os.path.join(d, "ev.json"), "w", encoding="utf-8"))
    claims = [{"id": n, **c} for n, c, _, _ in Q.CASES]
    json.dump({"subject": "quiz", "claims": claims}, open(os.path.join(d, "claims.json"), "w", encoding="utf-8"),
              ensure_ascii=False)
    subprocess.run([sys.executable, REF, "check", "claims.json", "--seal", "s.json"], cwd=d,
                   capture_output=True, text=True, encoding="utf-8")
    r = json.load(open(os.path.join(d, "s.json"), encoding="utf-8"))
    return {x["id"]: [x["verdict"], x["reason"]] for x in r["verdicts"]}


def main():
    ref = ref_answers()
    print("校准后答案（参考实现）：")
    diff = []
    for n, _, v, rs in Q.CASES:
        if ref[n] != [v, rs]:
            diff.append((n, [v, rs], ref[n]))
    for n, mine, real in diff:
        print(f"  我原写 {n}: {mine} → 实际 {real}")
    print(f"我原写错 {len(diff)}/{len(Q.CASES)} 条")

    res = json.load(open(os.path.join(HERE, "quiz.json"), encoding="utf-8"))
    print("\n按校准答案重算：")
    for x in res:
        got = x.get("got", {})
        hit = sum(1 for n in ref if got.get(n) == ref[n])
        print(f"  {x['model']:32s} {hit}/{len(ref)} = {round(hit/len(ref)*100,1)}%")
        x["hit_calibrated"] = hit
    json.dump({"ref": ref, "my_errors": diff, "models": res},
              open(os.path.join(HERE, "quiz_calibrated.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
