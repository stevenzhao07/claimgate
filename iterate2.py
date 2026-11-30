# -*- coding: utf-8 -*-
"""在 v0.3 规范 + 当前实现基础上，再跑 2 轮"回传失败清单"式收敛。"""
import os, sys, json
import iterate_ext as I

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "third_party")


def main():
    key = open(I.KEY_FILE, encoding="utf-8").read().strip()
    spec = open(I.SPEC, encoding="utf-8").read()
    cur = os.path.join(OUT, "impl_deepseek.py")
    prev = open(cur, encoding="utf-8").read()
    hist = []
    for rnd in (5, 6):
        prompt = (I.BASE.replace("{spec}", spec)
                  + "\n这是你上一轮的实现：\n```python\n" + prev + "\n```\n\n"
                  + "以下是你上一轮实现与公开语料判定表不一致的地方：\n" + hist[-1]["feedback"] + "\n\n"
                  + "请修正后输出**完整**代码（不要片段、不要解释）。") if hist else None
        if rnd == 5:
            rows = I.evaluate(cur)
            fb = I.feedback(rows)
            hit = sum(1 for r in rows if r["hit"])
            hist.append({"round": 5, "hit": hit, "feedback": fb, "score_pct": round(hit / 45 * 100, 1)})
            print(f"第 5 轮（起点）：{hit}/45 = {hist[-1]['score_pct']}%")
            if hit == 45:
                return 0
            prompt = (I.BASE.replace("{spec}", spec)
                      + "\n这是你上一轮的实现：\n```python\n" + prev + "\n```\n\n"
                      + "以下是你上一轮实现与公开语料判定表不一致的地方：\n" + fb + "\n\n"
                      + "请修正后输出**完整**代码（不要片段、不要解释）。")
            continue
        code = I.api(key, prompt)
        p = os.path.join(OUT, "impl_deepseek_r6.py")
        open(p, "w", encoding="utf-8").write(code)
        rows = I.evaluate(p)
        hit = sum(1 for r in rows if r["hit"])
        hist.append({"round": rnd, "hit": hit, "score_pct": round(hit / 45 * 100, 1),
                     "misses": [r["case"] for r in rows if not r["hit"]], "feedback": I.feedback(rows)})
        print(f"第 {rnd} 轮：{hit}/45 = {hist[-1]['score_pct']}%")
        json.dump({"rounds": hist, "rows_last": rows},
                  open(os.path.join(HERE, "third_party_iter2.json"), "w", encoding="utf-8"),
                  ensure_ascii=False, indent=1)
    print("未命中：" + ", ".join(hist[-1].get("misses", [])))
    return 0 if hist[-1]["hit"] == 45 else 1


if __name__ == "__main__":
    sys.exit(main())
